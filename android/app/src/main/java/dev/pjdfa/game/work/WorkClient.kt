package dev.pjdfa.game.work

import android.app.ActivityManager
import android.app.ApplicationExitInfo
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.ServiceConnection
import android.os.*
import dev.pjdfa.game.WorkService
import dev.pjdfa.game.entryTrial
import java.io.File
import java.util.UUID
import java.util.concurrent.Executors

internal const val SUBMIT = 1
internal const val CANCEL = 2
internal const val PROGRESS = 3
internal const val REPLY = 4

internal fun workMessage(type: Int, id: String, fill: Bundle.() -> Unit = {}) =
    Message.obtain(null, type).apply {
        data = Bundle().apply { putString("id", id); fill() }
    }

internal class WorkClient(context: Context, private val fromManager: Boolean = false) : ServiceConnection {
    private class Pending(
        val operation: String, val request: ByteArray, val progress: (WorkProgress) -> Unit,
        val complete: (WorkResult) -> Unit,
    )

    private val app = context.applicationContext
    private val journal = WorkJournal(entryTrial(app.filesDir)?.root ?: app.filesDir)
    private val main = Handler(Looper.getMainLooper())
    private val responses = Messenger(Handler(Looper.getMainLooper()) { receive(it); true })
    private val pending = linkedMapOf<String, Pending>()
    private var worker: Messenger? = null
    private var bound = false
    private var recovering = false

    fun submit(
        operation: String, request: ByteArray, automatic: Boolean = false,
        progress: (WorkProgress) -> Unit = {}, complete: (WorkResult) -> Unit,
    ): String {
        val id = UUID.randomUUID().toString()
        if (automatic && journal.blocked(operation, request)) {
            main.post { complete(failure("blocked", "连续两次处理此文件时出错，请点按重试")) }
            return id
        }
        val task = Pending(operation, request, progress, complete)
        pending[id] = task
        if (!recovering) connect(id, task)
        return id
    }

    private fun connect(id: String, task: Pending) {
        if (!bound) {
            // 只由当前请求启动，绑定本身绝不重启崩溃的进程。
            val intent = Intent(app, WorkService::class.java)
            try {
                app.startForegroundService(intent)
                bound = app.bindService(intent, this, 0)
            } catch (_: IllegalStateException) {
                bound = false
            }
            if (!bound) {
                pending.remove(id)
                main.post { task.complete(failure("io", "无法启动工作进程，请打开应用后重试")) }
            }
        } else if (worker != null) {
            send(id, task)
        }
    }

    fun cancel(id: String) {
        if (worker == null) {
            val task = pending.remove(id) ?: return
            if (pending.isEmpty()) detach()
            main.post { task.complete(failure("cancelled", "已取消")) }
        } else {
            transmit(workMessage(CANCEL, id))
        }
    }

    fun previous(): WorkResult? = recovery(liveCheck = true)?.second

    fun recover(complete: (WorkResult?) -> Unit) {
        disk.execute {
            val answer = previous()
            main.post { complete(answer) }
        }
    }

    override fun onServiceConnected(name: ComponentName, service: IBinder) {
        if (!bound) return
        worker = Messenger(service)
        for ((id, task) in pending.toMap()) send(id, task)
    }

    override fun onServiceDisconnected(name: ComponentName) = lost()
    override fun onBindingDied(name: ComponentName) = lost()
    override fun onNullBinding(name: ComponentName) = lost()

    private fun send(id: String, task: Pending) {
        val message = workMessage(SUBMIT, id) {
            putString("operation", task.operation)
            putBoolean("manager", fromManager)
            putByteArray("request", task.request)
        }
        message.replyTo = responses
        transmit(message)
    }

    private fun transmit(message: Message) {
        try { worker?.send(message) } catch (_: RemoteException) { lost() }
    }

    private fun receive(message: Message) {
        val data = message.data
        val id = data.getString("id") ?: return
        val task = pending[id] ?: return
        if (message.what == PROGRESS) {
            task.progress(WorkProgress(data.getString("stage")!!, data.getLong("done"),
                data.getLong("total"), data.getLong("written")))
            return
        }
        pending.remove(id)
        if (pending.isEmpty()) detach()
        val file = data.getString("file")?.let(::File)
        val payload = WorkPayload(data.getByteArray("response"), file)
        val pid = data.getInt("pid")
        val version = data.getString("version").orEmpty()
        if (file == null) task.complete(WorkResult(payload.consume(), false, pid, version))
        else disk.execute {
            val result = try { WorkResult(payload.consume(), true, pid, version) }
            catch (_: java.io.IOException) { failure("io", "无法读取内核应答") }
            main.post { task.complete(result) }
        }
    }

    private fun detach() {
        if (bound) app.unbindService(this)
        worker = null
        bound = false
    }

    private fun lost() {
        detach()
        if (pending.isEmpty()) return
        val failed = pending.toMap()
        pending.clear()
        // 真正的库可能有十多 GB。先通知管理页中断，再在磁盘队列核对全库。
        if (fromManager) {
            // 库的下一次写入不能覆盖正在核对的 active.json。
            recovering = true
            disk.execute {
                recovery(liveCheck = false)
                main.post {
                    recovering = false
                    for ((id, task) in pending.toMap()) connect(id, task)
                }
            }
            for (task in failed.values) task.complete(failure("interrupted", "刚才的导入没有做完，已收下的还在"))
            return
        }
        disk.execute {
            val answer = recovery(liveCheck = false)
            main.post {
                for ((id, task) in failed) {
                    task.complete(if (answer != null && answer.first == id) answer.second
                        else failure("interrupted", "上次的导入没有做完"))
                }
            }
        }
    }

    private fun recovery(liveCheck: Boolean): Pair<String, WorkResult>? {
        val manager by lazy { app.getSystemService(ActivityManager::class.java) }
        val work = app.packageName + ":work"
        return try {
            val previous = journal.recover({ pid ->
                liveCheck && manager.runningAppProcesses.orEmpty().any { it.pid == pid && it.processName == work }
            }, { pid, started ->
                val exit = manager.getHistoricalProcessExitReasons(app.packageName, pid, 1).firstOrNull()
                exit != null && exit.processName == work && exit.timestamp >= started && exit.crashed()
            }) ?: return null
            previous.id to WorkResult(previous.response, false, previous.pid, "")
        } catch (_: Exception) {
            "" to failure("io", "上次的工作中断，无法核对库的内容")
        }
    }

    private fun ApplicationExitInfo.crashed() = when (reason) {
        ApplicationExitInfo.REASON_CRASH, ApplicationExitInfo.REASON_CRASH_NATIVE -> true
        ApplicationExitInfo.REASON_SIGNALED -> status in crashSignals
        ApplicationExitInfo.REASON_EXIT_SELF -> (status - 128) in crashSignals
        else -> false
    }

    companion object {
        private val disk = Executors.newSingleThreadExecutor()
        private val crashSignals = setOf(4, 5, 6, 7, 8, 11)
        private fun failure(code: String, message: String) = WorkResult(workError(code, message), false, 0, "")
    }
}
