package dev.pjdfa.game

import android.app.ActivityManager
import android.content.Context
import android.os.FileObserver
import android.os.Handler
import android.os.Looper
import android.os.Process
import android.system.Os
import java.io.File
import java.io.IOException
import java.nio.file.Files

// GameActivity 在装载原生库之前启动记录，在运行层的 on_destroy 之前结束记录。
internal class GameRun(private val files: SessionFiles) {
    private val journal = SessionJournal(files, Process.myPid(), System.currentTimeMillis())
    private val main = Handler(Looper.getMainLooper())
    private val observer = object : FileObserver(files.root, MOVED_TO or CLOSE_WRITE) {
        override fun onEvent(event: Int, path: String?) {
            // 监听父目录。save.new 和 save 原子交换后，原来那个 save 的 inode 已移走。
            if (path == files.save.name) main.post { journal.saveCommitted() }
            if (path == files.playSignal.name) main.post {
                if (files.playSignal.readText() == "1") journal.playing() else journal.menu()
            }
        }
    }

    fun start() {
        journal.start()
        Files.createDirectories(files.save.toPath())
        val play = files.playEnvironment(
            BuildConfig.DEBUG, Os.getenv("PJD_AUTOPLAY"), Os.getenv("PJD_DELAY_MS"),
        )
        for ((name, value) in files.environment + play) Os.setenv(name, value, true)
        observer.startWatching()
    }

    fun foreground() = journal.foreground()
    fun background() = journal.background()

    fun destroy(finishing: Boolean) {
        observer.stopWatching()
        journal.destroy(finishing)
    }
}

// 主进程在启动新游戏之前恢复未完成的换档、读取上次会话，绝不改写会话文件。
internal class GameHistory(private val context: Context, private val trial: SessionFiles? = null) {
    private val manager = context.getSystemService(Context.ACTIVITY_SERVICE) as ActivityManager
    private val process = "${context.packageName}:game"
    val archive = SaveArchive(trial?.root ?: context.filesDir, ::running)

    fun running(): Boolean {
        val processes = manager.runningAppProcesses ?: throw IOException("无法确认游戏进程是否已结束。")
        return processes.any { it.processName == process }
    }

    fun lastFailure(mode: GameMode = GameMode.NORMAL): GameFailure? {
        val log = context.getExternalFilesDir(null)?.resolve("log.txt")
        return previousFailure(trial?.filesDir ?: context.filesDir, log, process, trial?.mode ?: mode) { pid ->
            manager.getHistoricalProcessExitReasons(context.packageName, pid, 0).map {
                GameExit(it.processName, it.pid, it.timestamp, it.reason, it.status)
            }
        }
    }
}
