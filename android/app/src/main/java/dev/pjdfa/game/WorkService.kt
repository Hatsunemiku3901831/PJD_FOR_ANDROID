package dev.pjdfa.game

import android.app.*
import android.content.Intent
import android.content.pm.ServiceInfo
import android.graphics.drawable.Icon
import android.os.*
import dev.pjdfa.game.work.*
import dev.pjdfa.game.manager.runLibraryOperation
import java.io.IOException
import java.util.concurrent.Executors

class WorkService : Service() {
    private val main = Handler(Looper.getMainLooper())
    private val inbox = Messenger(Handler(Looper.getMainLooper()) { receive(it); true })
    private val queue = WorkQueue(::launch, ::idle)
    private val longJobs = Executors.newSingleThreadExecutor()
    private val shortJobs = Executors.newSingleThreadExecutor()
    private val journal by lazy { WorkJournal(entryTrial(filesDir)?.root ?: filesDir) }
    private val notices by lazy { getSystemService(NotificationManager::class.java) }
    private val stopIdle = Runnable { finishService(false) }
    private var stopping = false
    @Volatile private var version = ""

    override fun onCreate() {
        super.onCreate()
        notices.createNotificationChannel(NotificationChannel(CHANNEL, getString(R.string.work_channel),
            NotificationManager.IMPORTANCE_LOW))
        startForeground(NOTICE, notice(getString(R.string.work_start)), ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
        main.postDelayed(stopIdle, IDLE_MS)
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_CANCEL) intent.getStringExtra("id")?.let(queue::cancel)
        return START_NOT_STICKY
    }

    override fun onBind(intent: Intent): IBinder = inbox.binder

    override fun onTimeout(startId: Int, fgsType: Int) = queue.onTimeout()

    override fun onTaskRemoved(rootIntent: Intent?) {
        val root = rootIntent?.component ?: return
        if (root.packageName == packageName) queue.onTaskRemoved(root.className == GameActivity::class.java.name)
    }

    private fun receive(message: Message) {
        val data = message.data
        val id = data.getString("id") ?: return
        if (message.what == CANCEL) {
            queue.cancel(id)
            return
        }
        val peer = message.replyTo
        val operation = data.getString("operation")!!
        val request = data.getByteArray("request")!!
        main.removeCallbacks(stopIdle)
        queue.submit(WorkTask(id, operation, request, { event ->
            main.post {
                peer.deliver(workMessage(PROGRESS, id) {
                    putString("stage", event.stage)
                    putLong("done", event.done)
                    putLong("total", event.total)
                    putLong("written", event.written)
                })
                if (queue.active?.id == id) {
                    val status = getString(R.string.work_progress, event.stage, event.done, event.total, event.written)
                    notices.notify(NOTICE, notice(status, id, event))
                }
            }
        }, { bytes -> answer(peer, id, bytes) }, fromManager = data.getBoolean("manager")))
    }

    private fun launch(task: WorkTask) {
        if (!task.short) notices.notify(NOTICE, notice(getString(R.string.work_start), task.id))
        val worker = if (task.short) shortJobs else longJobs
        worker.execute {
            val result = try {
                journal.execute(task, Process.myPid()) {
                    version = Kit.version()
                    if (task.fromManager) runLibraryOperation(task, version)
                    else Kit.call(task.operation, task.request, task)
                }
            } catch (_: Exception) {
                workError("io", "无法核对库或完成操作，请重新打开应用检查")
            } catch (_: LinkageError) {
                workError("io", "无法装载内核，请重新安装应用")
            }
            task.reply(result)
            main.post { queue.finished(task) }
        }
    }

    private fun answer(peer: Messenger, id: String, bytes: ByteArray) {
        val payload = try { WorkPayload.write(journal.directory, id, bytes) }
        catch (_: IOException) { WorkPayload(workError("io", "无法保存内核应答"), null) }
        main.post {
            val sent = peer.deliver(workMessage(REPLY, id) {
                putInt("pid", Process.myPid())
                putString("version", version)
                if (payload.file == null) putByteArray("response", payload.bytes)
                else putString("file", payload.file.path)
            })
            if (!sent) payload.file?.delete()
        }
    }

    private fun Messenger.deliver(message: Message): Boolean = try {
        send(message)
        true
    } catch (_: RemoteException) {
        false
    }

    private fun notice(text: String, id: String? = null, progress: WorkProgress? = null): Notification {
        val builder = Notification.Builder(this, CHANNEL)
            .setSmallIcon(android.R.drawable.stat_sys_download)
            .setContentTitle(getString(R.string.work_channel))
            .setContentText(text)
            .setOnlyAlertOnce(true)
            .setOngoing(id != null)
            .setForegroundServiceBehavior(Notification.FOREGROUND_SERVICE_IMMEDIATE)
        if (id != null) {
            builder.setSubText(getString(R.string.work_advice))
            val intent = Intent(this, WorkService::class.java).setAction(ACTION_CANCEL).putExtra("id", id)
            val cancel = PendingIntent.getService(this, id.hashCode(), intent, PendingIntent.FLAG_IMMUTABLE)
            val icon = Icon.createWithResource(this, android.R.drawable.ic_menu_close_clear_cancel)
            builder.addAction(Notification.Action.Builder(icon, getString(R.string.work_cancel), cancel).build())
            if (progress != null && progress.total > 0) {
                val fraction = (progress.done.toDouble() / progress.total).coerceIn(0.0, 1.0)
                builder.setProgress(1000, (1000 * fraction).toInt(), false)
            } else builder.setProgress(0, 0, true)
        }
        return builder.build()
    }

    private fun idle(timeout: Boolean) {
        if (timeout || queue.removed) finishService(timeout) else {
            notices.notify(NOTICE, notice(getString(R.string.work_idle)))
            main.postDelayed(stopIdle, IDLE_MS)
        }
    }

    private fun finishService(timeout: Boolean) {
        stopping = true
        main.removeCallbacks(stopIdle)
        if (timeout) notices.notify(NOTICE, notice(TIMEOUT_MESSAGE))
        stopForeground(if (timeout) STOP_FOREGROUND_DETACH else STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    override fun onDestroy() {
        main.removeCallbacks(stopIdle)
        longJobs.shutdown()
        shortJobs.shutdown()
        super.onDestroy()
        // 此进程只运行工作服务。正常停服且客户端解绑后归还 Swift 占用的内存。
        if (stopping) Process.killProcess(Process.myPid())
    }

    private companion object {
        const val CHANNEL = "mod_work"
        const val NOTICE = 2001
        const val IDLE_MS = 30_000L
        const val ACTION_CANCEL = "dev.pjdfa.game.work.CANCEL"
    }
}
