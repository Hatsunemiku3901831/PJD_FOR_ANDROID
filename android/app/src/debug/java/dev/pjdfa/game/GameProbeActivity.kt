package dev.pjdfa.game

import android.app.Activity
import android.app.ActivityManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.Build
import android.os.Bundle
import android.os.Process
import android.system.Os
import android.system.OsConstants
import java.io.File
import java.io.IOException
import java.nio.file.Files
import java.nio.file.StandardCopyOption.ATOMIC_MOVE
import kotlin.concurrent.thread

// 只借管理器的隔离库和独立底，演奏的存档、会话、控制文件仍由原测试入口持有。
internal fun managerRoot(files: File): File {
    val trial = entryTrial(files)
    if (trial == null || trial.baseRoot(files) != trial.root) throw IOException("请启用隔离库和独立底。")
    return trial.root
}

// 只对测试区做启动、返回和诊断，不接受目录、进程号或任意环境变量。
class GameProbeActivity : Activity() {
    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        val files = SessionFiles(filesDir, GameMode.TEST)
        val id = intent.getLongExtra("id", 0)
        val operation = intent.getStringExtra("op")
        if (operation == "prepare") {
            // 首次只部署。由应用创建自己的外部目录，不经主页或游戏进程。
            getExternalFilesDir(null)
            finishAndRemoveTask()
            return
        }
        thread(name = "test-game-session") {
            val result = try {
                runProbe(operation, files)
            } catch (error: IOException) {
                "失败，${error.message}"
            }
            Files.createDirectories(files.root.toPath())
            val next = files.root.resolve("probe.new")
            next.writeText("$id\n$result")
            Files.move(next.toPath(), files.root.resolve("probe").toPath(), ATOMIC_MOVE)
            runOnUiThread { finishAndRemoveTask() }
        }
    }

    private fun runProbe(operation: String?, files: SessionFiles): String {
        if (operation == "resume" || operation == "exit") return controlTest(files, operation == "exit")
        val history = GameHistory(this)
        if (history.running()) throw IOException("游戏没有退出。")
        if (operation == "report") return history.lastFailure(GameMode.TEST)?.message ?: "正常"
        if (operation !in listOf("launch", "play", "write:1")) throw IOException("未知操作。")
        val body = intent.getBooleanExtra("body", false)
        val withLayer = intent.getBooleanExtra("layer", false)
        val without = intent.getBooleanExtra("withoutMods", false)
        val manager = if (intent.getBooleanExtra("managerLibrary", false)) {
            if (body || withLayer || intent.getBooleanExtra("testBase", false))
                throw IOException("管理器隔离库不能与单层试验混用。")
            managerRoot(filesDir)
        } else null
        val mods = when {
            without -> null
            manager != null -> manager.resolve("mods")
            withLayer -> files.root.resolve(if (body) "mods-body" else "mods")
            else -> null
        }
        // 宽表反例只读测试区的底，不能改动正常启动使用的那份。
        val baseRoot = manager ?: if (intent.getBooleanExtra("testBase", false)) files.root else filesDir
        val checked = inspectGame(getExternalFilesDir(null), filesDir = baseRoot, bodyOnly = body, mods = mods)
        if (checked is Unavailable) throw IOException(checked.reason)
        checked as Ready
        if (manager != null && checked.baseMap == null) throw IOException("缺少宽精灵表。")
        // 仅调试入口可用尚未开启宽表的模块做单层对照，仍按实装镜像核对试验层。
        val ready = if (mods != null && checked.baseMap == null) {
            checked.withResult(mods, baseKey(checked.files.aoc))
        } else checked
        ready.modError?.let { throw IOException(it) }
        if (withLayer && !without && ready.layer == null) throw IOException("没有挂载测试层。")
        TestSessionSignal.register(applicationContext)
        val highRate = operation == "play" && intent.getBooleanExtra("compare120", false)
        if (highRate && intent.getBooleanExtra("cap60", false)) throw IOException("帧率对照只能选一档。")
        val launch = GameActivity.launch(this, ready, GameMode.TEST, without, probe = true, highRate = highRate)
        val environment = launch.getBundleExtra(GameActivity.ENVIRONMENT)!!
        if (intent.getBooleanExtra("fs", false)) environment.putString("DM_FS", "1")
        if (intent.getBooleanExtra("scores", false)) environment.putString("PJD_SCORE_PROBE", "1")
        val autoplay = if (operation == "play") intent.getStringExtra("autoplay") else "off"
        val delay = if (operation == "play") intent.getIntExtra("delay_ms", 0) else 0
        if (autoplay !in listOf("off", "judge", "input") || (delay != 0 && !(delay == 60 && autoplay == "input")))
            throw IOException("测试只接受 off、judge、input，输入模式可延迟 60 毫秒。")
        environment.putString("PJD_AUTOPLAY", autoplay)
        environment.putString("PJD_DELAY_MS", delay.toString())
        if (operation == "play") {
            environment.putString("PJD_SCRIPTED_PLAY", "1")
            if (intent.hasExtra("stage")) {
                val stage = intent.getIntExtra("stage", 0)
                if (stage != (if (highRate) 60 else 30)) throw IOException("3D 帧率须为音游帧率的一半。")
                environment.putString("PJD_STAGE_HZ", stage.toString())
            }
            if (intent.getBooleanExtra("async", false)) environment.putString("DM_NVN_ASYNC", "1")
            if (intent.getBooleanExtra("timing", false)) {
                val shots = files.root.resolve("frames-${intent.getLongExtra("id", 0)}")
                Files.createDirectory(shots.toPath())
                environment.putString("PJD_NOTE_TIMING", "1")
                environment.putString("DM_VK_SHOT_DIR", shots.path)
                if (intent.getBooleanExtra("negativeMotion", false)) {
                    environment.putString("EXT_APP_MODULES", files.root.resolve("negative-motion").path)
                    environment.putString("DM_CUTS_OFF", "motion-step")
                }
            }
            environment.putString("DM_CTL", files.root.resolve("play.ctl").path)
        }
        if (operation == "write:1") environment.putString("DM_TEST_KILL_AT", operation)
        if (manager != null) {
            ready.recordMount(manager)
            if (intent.getBooleanExtra("scores", false)) environment.putString("PJD_SCORE_SLOTS", "1")
        }
        startActivity(launch)
        return "启动测试"
    }

    private fun controlTest(files: SessionFiles, exit: Boolean): String {
        val session = files.currentTestSession() ?: throw IOException("测试进程不在。")
        val manager = getSystemService(ActivityManager::class.java)!!
        val running = manager.runningAppProcesses.orEmpty().any {
            it.uid == Process.myUid() && it.pid == session.pid && it.processName == "$packageName:game"
        }
        if (!running) throw IOException("测试进程不在。")
        val task = manager.appTasks.singleOrNull {
            it.taskInfo.baseIntent.component?.className == GameActivity::class.java.name
        } ?: throw IOException("测试任务不在。")
        if (exit) {
            if (session.started != intent.getLongExtra("started", 0)) throw IOException("测试启动时间不符。")
            task.finishAndRemoveTask()
            return "退出测试"
        }
        task.moveToFront()
        return "返回测试"
    }
}

// 设备不允许 run-as 发 SIGKILL。由同一应用的主进程操作指定启动时间的测试会话，保持游戏前台。
private object TestSessionSignal : BroadcastReceiver() {
    private var registered = false

    fun register(app: Context) {
        if (registered) return
        val filter = IntentFilter("${app.packageName}.TEST_SESSION_SIGNAL")
        val flags = if (Build.VERSION.SDK_INT >= 33) Context.RECEIVER_EXPORTED else 0
        app.registerReceiver(this, filter, "android.permission.DUMP", null, flags)
        registered = true
    }

    override fun onReceive(context: Context, intent: Intent) {
        val signal = when (intent.getStringExtra("op")) {
            "kill" -> OsConstants.SIGKILL
            "stop" -> OsConstants.SIGSTOP
            else -> return
        }
        val files = SessionFiles(context.filesDir, GameMode.TEST)
        val session = try { files.currentTestSession() } catch (_: IOException) { null } ?: return
        if (session.started != intent.getLongExtra("started", 0)) return
        if (session.state != GameState.MENU) return
        val manager = context.getSystemService(ActivityManager::class.java)!!
        val game = manager.runningAppProcesses.orEmpty().singleOrNull {
            it.uid == Process.myUid() && it.processName == "${context.packageName}:game" && it.pid == session.pid
        } ?: return
        Os.kill(game.pid, signal)
        resultCode = Activity.RESULT_OK
    }
}
