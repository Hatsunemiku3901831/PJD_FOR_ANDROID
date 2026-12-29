package dev.pjdfa.game.work

import java.io.File
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

internal const val INTERRUPTED_MESSAGE = "上次的操作没有做完，请再试一次"
internal const val TIMEOUT_MESSAGE = "系统不让继续了，打开应用再导入一次"

internal data class WorkProgress(val stage: String, val done: Long, val total: Long, val written: Long)

internal data class WorkResult(val response: ByteArray, val viaFile: Boolean, val pid: Int, val version: String)

internal fun workError(code: String, message: String): ByteArray = buildJsonObject {
    put("error", buildJsonObject {
        put("code", code)
        put("message", message)
    })
}.toString().encodeToByteArray()

internal enum class WorkStop { USER, TIMEOUT, REMOVED }

internal class WorkTask(
    val id: String, val operation: String, val request: ByteArray,
    private val report: (WorkProgress) -> Unit, val reply: (ByteArray) -> Unit,
    val fromManager: Boolean = false,
) : WorkCallbacks {
    val short = operation in listOf("device-list", "device-enable", "device-disable", "device-order", "device-plan-switch")
    @Volatile var stop: WorkStop? = null
        private set

    override fun progress(stage: String, done: Long, total: Long, written: Long) {
        if (!cancelled()) report(WorkProgress(stage, done, total, written))
    }

    override fun cancelled() = stop != null

    fun cancel(reason: WorkStop) { stop = reason }

    fun cancellation() = when (stop) {
        WorkStop.TIMEOUT -> workError("timeout", TIMEOUT_MESSAGE)
        WorkStop.REMOVED -> workError("interrupted", INTERRUPTED_MESSAGE)
        else -> workError("cancelled", "已取消")
    }
}

// 队列和服务生命周期只在主线程上操作。内核所在的线程只读取消标志。
internal class WorkQueue(private val launch: (WorkTask) -> Unit, private val idle: (Boolean) -> Unit) {
    private val waiting = ArrayDeque<WorkTask>()
    private val short = mutableSetOf<WorkTask>()
    private var ending: WorkStop? = null
    val removed get() = ending == WorkStop.REMOVED
    var active: WorkTask? = null
        private set

    fun submit(task: WorkTask) {
        val reason = ending
        if (reason != null) {
            task.cancel(reason)
            task.reply(task.cancellation())
        } else if (task.short) {
            short.add(task)
            launch(task)
        } else if (active == null) {
            active = task
            launch(task)
        } else {
            waiting.addLast(task)
        }
    }

    fun cancel(id: String) {
        val queued = waiting.firstOrNull { it.id == id }
        if (queued != null) {
            waiting.remove(queued)
            queued.reply(queued.cancellation())
            return
        }
        (active?.takeIf { it.id == id } ?: short.firstOrNull { it.id == id })?.cancel(ending ?: WorkStop.USER)
    }

    fun onTimeout() = stop(WorkStop.TIMEOUT)

    fun onTaskRemoved(gameTask: Boolean) {
        if (!gameTask && (active != null || short.isNotEmpty())) stop(WorkStop.REMOVED)
    }

    private fun stop(reason: WorkStop) {
        ending = reason
        active?.cancel(reason)
        short.forEach { it.cancel(reason) }
        for (task in waiting) {
            task.cancel(reason)
            task.reply(task.cancellation())
        }
        waiting.clear()
        if (active == null && short.isEmpty()) idle(reason == WorkStop.TIMEOUT)
    }

    fun finished(task: WorkTask) {
        if (task.short) short.remove(task) else {
            active = waiting.removeFirstOrNull()
            active?.let(launch)
        }
        if (active == null && short.isEmpty()) idle(ending == WorkStop.TIMEOUT)
    }
}

internal class WorkPayload(val bytes: ByteArray?, val file: File?) {
    fun consume(): ByteArray {
        if (bytes != null) return bytes
        val source = requireNotNull(file)
        return try { source.readBytes() } finally { source.delete() }
    }

    companion object {
        fun write(directory: File, id: String, bytes: ByteArray): WorkPayload {
            if (bytes.size <= 256 * 1024) return WorkPayload(bytes, null)
            directory.mkdirs()
            val path = directory.resolve("reply-$id.json")
            path.writeBytes(bytes)
            return WorkPayload(null, path)
        }
    }
}
