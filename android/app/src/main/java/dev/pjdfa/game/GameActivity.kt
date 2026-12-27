package dev.pjdfa.game

import android.app.NativeActivity
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.hardware.input.InputManager
import android.os.Build
import android.os.Bundle
import android.system.Os
import android.view.WindowInsets
import android.view.WindowInsetsController

class GameActivity : NativeActivity(), InputManager.InputDeviceListener {
    private external fun releaseInput(deviceId: Int)

    // 仅调试包允许有 DUMP 权限的测试工具模拟拔掉设备。使用与系统通知相同的回调。
    private val testRemoval = if (BuildConfig.DEBUG) object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            if (intent.hasExtra("device")) onInputDeviceRemoved(intent.getIntExtra("device", -1))
        }
    } else null

    private lateinit var gameRun: GameRun

    override fun onCreate(savedInstanceState: Bundle?) {
        // NativeActivity 在 super.onCreate 内装载 libdmhost。
        val environment = intent.getBundleExtra(ENVIRONMENT)!!
        for (name in environment.keySet()) Os.setenv(name, environment.getString(name)!!, true)
        if (!BuildConfig.DEBUG) Os.unsetenv("DM_CTL")
        gameRun = GameRun(filesDir, GameMode.valueOf(intent.getStringExtra(MODE)!!))
        gameRun.start()
        super.onCreate(savedInstanceState)
        System.loadLibrary("dmhost")
        getSystemService(InputManager::class.java)!!.registerInputDeviceListener(this, null)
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
        gameRun.destroy(isFinishing)
        super.onDestroy()
    }

    companion object {
        private const val MODE = "mode"
        internal const val ENVIRONMENT = "environment"

        internal fun launch(context: Context, game: Ready, mode: GameMode = GameMode.NORMAL): Intent {
            val environment = Bundle()
            game.environment(BuildConfig.DEBUG).forEach { (key, value) -> environment.putString(key, value) }
            return Intent(context, GameActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                .putExtra(MODE, mode.name)
                .putExtra(ENVIRONMENT, environment)
        }
    }
}
