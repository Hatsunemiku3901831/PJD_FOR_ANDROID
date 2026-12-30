package dev.pjdfa.game

import android.app.NativeActivity
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.hardware.input.InputManager
import android.media.AudioDeviceCallback
import android.media.AudioDeviceInfo
import android.media.AudioManager
import android.os.Build
import android.os.Bundle
import android.system.Os
import android.util.Log
import android.view.WindowInsets
import android.view.WindowInsetsController
import kotlin.system.exitProcess

class GameActivity : NativeActivity(), InputManager.InputDeviceListener {
    private external fun releaseInput(deviceId: Int)
    private external fun registerManager()
    private external fun outputAdded()

    // 运行层在输入线程调用。管理页只在主进程显示。
    fun openManager() = runOnUiThread {
        startActivity(Intent(this, MainActivity::class.java).setAction(MainActivity.GAME_MENU)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }

    // 外放走通话输出时，音量键也要调通话音量。运行层在切换输出时调用。
    fun useVoiceVolume() = runOnUiThread { volumeControlStream = AudioManager.STREAM_VOICE_CALL }
    fun useMusicVolume() = runOnUiThread { volumeControlStream = AudioManager.STREAM_MUSIC }

    private val outputs = object : AudioDeviceCallback() {
        override fun onAudioDevicesAdded(added: Array<AudioDeviceInfo>) {
            if (added.any { it.isSink && it.type !in BUILTIN }) outputAdded()
        }
    }

    // 仅调试包允许有 DUMP 权限的测试工具模拟拔掉设备。使用与系统通知相同的回调。
    private val testRemoval = if (BuildConfig.DEBUG) object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            if (intent.hasExtra("device")) onInputDeviceRemoved(intent.getIntExtra("device", -1))
        }
    } else null

    private lateinit var gameRun: GameRun

    override fun onCreate(savedInstanceState: Bundle?) {
        // 从最近任务重建的 Intent 属于上一局。在读旧环境、写会话和加载原生库之前离开。
        if (savedInstanceState != null || intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY != 0 ||
            !intent.hasExtra(ENVIRONMENT)
        ) {
            startActivity(Intent(this, MainActivity::class.java).setAction(MainActivity.RECENTS)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            finishAndRemoveTask()
            exitProcess(0)
        }
        // NativeActivity 在 super.onCreate 内装载 libdmhost。
        val environment = intent.getBundleExtra(ENVIRONMENT)!!
        for (name in environment.keySet()) Os.setenv(name, environment.getString(name)!!, true)
        if (!BuildConfig.DEBUG) Os.unsetenv("DM_CTL")
        val files = if (BuildConfig.DEBUG && intent.getBooleanExtra("entry-test", false)) {
            // 仅 MainActivity 内部构造这个启动项。标记已撤时不能回落到玩家区。
            checkNotNull(entryTrial(filesDir))
        } else SessionFiles(filesDir, GameMode.valueOf(intent.getStringExtra(MODE)!!))
        gameRun = GameRun(files)
        gameRun.start()
        super.onCreate(savedInstanceState)
        // 这里运行层已经处理完调试环境文件，只记录验收需要的开关。
        Log.i("GameLaunch", "env DM_VK_ZEROCOPY_LAZY=${Os.getenv("DM_VK_ZEROCOPY_LAZY") ?: "unset"} " +
            "DM_PRESENT_HZ=${Os.getenv("DM_PRESENT_HZ")} DM_VK_WINDOW_GAME_RATE=${Os.getenv("DM_VK_WINDOW_GAME_RATE")} " +
            "DM_CTL=${if (Os.getenv("DM_CTL") == null) "off" else "on"}")
        System.loadLibrary("dmhost")
        registerManager()
        getSystemService(InputManager::class.java)!!.registerInputDeviceListener(this, null)
        getSystemService(AudioManager::class.java)!!.registerAudioDeviceCallback(outputs, null)
        if (testRemoval != null) {
            val filter = IntentFilter("$packageName.TEST_INPUT_REMOVAL")
            val flags = if (Build.VERSION.SDK_INT >= 33) Context.RECEIVER_EXPORTED else 0
            registerReceiver(testRemoval, filter, "android.permission.DUMP", null, flags)
        }
        window.insetsController?.apply {
            systemBarsBehavior = WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
            hide(WindowInsets.Type.systemBars())
        }
    }

    override fun onInputDeviceAdded(deviceId: Int) {}
    override fun onInputDeviceChanged(deviceId: Int) {}
    override fun onInputDeviceRemoved(deviceId: Int) = releaseInput(deviceId)

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        if (!hasFocus) releaseInput(-1)
        super.onWindowFocusChanged(hasFocus)
    }

    override fun onStart() {
        super.onStart()
        gameRun.foreground()
    }

    override fun onStop() {
        gameRun.background()
        super.onStop()
    }

    override fun onPause() {
        releaseInput(-1)
        super.onPause()
    }

    override fun onDestroy() {
        if (testRemoval != null) unregisterReceiver(testRemoval)
        getSystemService(InputManager::class.java)!!.unregisterInputDeviceListener(this)
        getSystemService(AudioManager::class.java)!!.unregisterAudioDeviceCallback(outputs)
        gameRun.destroy(isFinishing)
        super.onDestroy()
    }

    companion object {
        private const val MODE = "mode"
        private val BUILTIN = setOf(
            AudioDeviceInfo.TYPE_BUILTIN_SPEAKER, AudioDeviceInfo.TYPE_BUILTIN_EARPIECE, AudioDeviceInfo.TYPE_TELEPHONY,
        )
        internal const val ENVIRONMENT = "environment"

        internal fun launch(
            context: Context, game: Ready, mode: GameMode = GameMode.NORMAL, withoutMods: Boolean = mode == GameMode.NO_MODS,
            probe: Boolean = false, highRate: Boolean = false,
        ): Intent {
            val environment = Bundle()
            environment.putString("DM_PRESENT_HZ", context.startRefresh(probe, highRate).toString())
            context.getSystemService(AudioManager::class.java)!!.getDevices(AudioManager.GET_DEVICES_OUTPUTS)
                .firstOrNull { it.type == AudioDeviceInfo.TYPE_BUILTIN_SPEAKER }
                ?.let { environment.putString("EXT_SPEAKER_ID", it.id.toString()) }
            game.environment(BuildConfig.DEBUG, withoutMods).forEach { (key, value) -> environment.putString(key, value) }
            if (mode == GameMode.TEST) environment.putString("EXT_APP_ENV_ONLY", "1")
            return Intent(context, GameActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK)
                .putExtra(MODE, mode.name)
                .putExtra(ENVIRONMENT, environment)
        }
    }
}
