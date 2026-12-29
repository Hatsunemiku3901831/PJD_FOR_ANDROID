package dev.pjdfa.game.work

import java.io.File
import java.io.IOException
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.util.UUID
import kotlinx.serialization.json.*

internal data class WorkRecovery(val id: String, val pid: Int, val response: ByteArray)

internal class WorkJournal(files: File) {
    val directory = files.resolve("work-state")
    private val active = directory.resolve("active.json")
    private val interrupted = directory.resolve("interrupted.json")
    private val mods = files.resolve("mods")
    private val tmp = mods.resolve("tmp")

    fun execute(task: WorkTask, pid: Int, call: () -> ByteArray): ByteArray {
        if (task.cancelled() && (task.short || task.stop != WorkStop.REMOVED)) return task.cancellation()
        val request = try {
            Json.parseToJsonElement(task.request.decodeToString()).jsonObject
        } catch (_: IllegalArgumentException) {
            return workError("invalid", "请求必须是有效的 JSON 对象")
        }
        val root = (request["mods"] as? JsonPrimitive)?.content
        if (root != null && File(root).canonicalFile != mods.canonicalFile) {
            return workError("invalid", "只能处理应用自己的 MOD 库")
        }
        if (task.short) return call()

        register(task, pid)
        if (task.cancelled()) {
            finish(task.stop == WorkStop.REMOVED)
            return task.cancellation()
        }
        val response = try {
            call()
        } catch (_: Exception) {
            workError("io", "内核调用失败，请检查输入文件")
        } catch (_: LinkageError) {
            workError("io", "无法装载内核，请重新安装应用")
        }
        // 只有内核确认取消才改写应答，已经成功的提交保留结果。
        val code = Json.parseToJsonElement(response.decodeToString()).jsonObject["error"]?.jsonObject?.text("code")
        val cancelled = code == "cancelled" || code == "interrupted"
        finish(cancelled && task.stop == WorkStop.REMOVED)
        return if (cancelled && task.cancelled()) task.cancellation() else response
    }

    private fun register(task: WorkTask, pid: Int) {
        val record = buildJsonObject {
            put("id", task.id)
            put("pid", pid)
            put("started", System.currentTimeMillis())
            put("operation", task.operation)
            put("temp", JsonArray(staging().map(::JsonPrimitive)))
        }
        directory.mkdirs()
        val next = directory.resolve("active.part")
        next.writeText(record.toString())
        Files.move(next.toPath(), active.toPath(), StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING)
    }

    private fun finish(removed: Boolean) {
        if (removed) {
            if (!active.renameTo(interrupted)) throw IOException("无法登记中断")
        } else active.delete()
    }

    fun recover(alive: (Int) -> Boolean, crashed: (Int, Long) -> Boolean): WorkRecovery? {
        val file = if (active.isFile) active else interrupted
        if (!file.isFile) return null
        val record = Json.parseToJsonElement(file.readText()).jsonObject
        val pid = record.text("pid").toInt()
        if (file == active && alive(pid)) return null
        val crash = file == active && crashed(pid, record.text("started").toLong())
        if (file == active) {
            record["temp"]?.jsonArray?.let { clean(it.map { name -> name.jsonPrimitive.content }.toSet()) }
        }
        file.delete()
        return WorkRecovery(record.text("id"), pid,
            workError(if (crash) "crash" else "interrupted", INTERRUPTED_MESSAGE))
    }

    private fun JsonObject.text(key: String) = getValue(key).jsonPrimitive.content

    // 只清本次内核新建的暂存目录，保留已有项和管理器的文件。
    private fun staging() = tmp.listFiles().orEmpty().filter {
        it.isDirectory && runCatching { UUID.fromString(it.name) }.isSuccess
    }.map { it.name }.toSet()

    private fun clean(previous: Set<String>) {
        for (name in staging() - previous) {
            if (!tmp.resolve(name).deleteRecursively()) throw IOException("无法清理暂存目录")
        }
    }
}
