package dev.pjdfa.game.work

import java.io.File
import java.io.IOException
import java.io.InputStream
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.security.MessageDigest
import java.util.UUID
import kotlinx.serialization.json.*

internal data class WorkRecovery(
    val id: String, val operation: String, val source: String, val pid: Int, val response: ByteArray,
)

internal class WorkJournal(files: File, private val open: (File) -> InputStream = File::inputStream) {
    val directory = files.resolve("work-state")
    private val active = directory.resolve("active.json")
    private val interrupted = directory.resolve("interrupted.json")
    private val crashes = directory.resolve("crashes.json")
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

        val before = prepare(task, pid, request)
        if (before == null) {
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
        val problem = Json.parseToJsonElement(response.decodeToString()).jsonObject["error"]?.jsonObject
        // 正常返回时内核已清自己的暂存，不能动同时进行的短任务。
        val cancelled = problem?.text("code") == "cancelled"
        finish(cancelled && task.stop == WorkStop.REMOVED)
        crashes.delete()
        return when {
            problem == null -> response
            // 已确认的主动取消须及时回复。内核异常或进程死亡时才重新读全库。
            cancelled && task.cancelled() -> task.cancellation()
            digest() != before -> workError("changed", "库的内容与开始时不同，请重新打开应用核对")
            else -> response
        }
    }

    private fun prepare(task: WorkTask, pid: Int, request: JsonObject): String? {
        // 核对大库也可能耗时。先登记任务，读完后才有可比较的摘要和本次暂存的边界。
        val header = buildJsonObject {
            put("id", task.id)
            put("pid", pid)
            put("started", System.currentTimeMillis())
            put("operation", task.operation)
            put("source", source(request))
        }
        directory.mkdirs()
        register(header)
        try {
            if (task.cancelled()) return null
            val before = digest { task.cancelled() } ?: return null
            if (task.cancelled()) return null
            register(JsonObject(header + mapOf(
                "before" to JsonPrimitive(before),
                "temp" to JsonArray(staging().map(::JsonPrimitive)),
            )))
            return before
        } catch (error: IOException) {
            active.delete()
            throw error
        }
    }

    private fun register(record: JsonObject) {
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
        val record = file.record()
        val pid = record.text("pid").toInt()
        if (file == active && alive(pid)) return null
        val operation = record.text("operation")
        val source = record.text("source")
        val name = File(source).name.ifEmpty { operation }
        val before = record["before"]?.jsonPrimitive?.content
        val inKernel = before != null && file == active
        val crash = inKernel && crashed(pid, record.text("started").toLong())
        if (inKernel) clean(record.getValue("temp").jsonArray.map { it.jsonPrimitive.content }.toSet())
        val changed = before != null && digest() != before
        if (crash) {
            val count = crashCount(operation, source) + 1
            crashes.writeText(buildJsonObject {
                put("operation", operation)
                put("source", source)
                put("count", count)
            }.toString())
        } else if (before != null) {
            crashes.delete()
        }
        file.delete()
        val message = when {
            changed -> "处理《$name》时中断，库的内容与开始时不同，请核对后再试"
            crash -> "处理《$name》时出错，已停下，原来的内容没有变"
            else -> "上次的导入没有做完"
        }
        return WorkRecovery(record.text("id"), operation, source, pid,
            workError(if (crash) "crash" else "interrupted", message))
    }

    fun blocked(operation: String, request: ByteArray): Boolean {
        if (!crashes.exists()) return false
        val input = Json.parseToJsonElement(request.decodeToString()).jsonObject
        return crashCount(operation, source(input)) >= 2
    }

    private fun crashCount(operation: String, source: String): Int {
        if (!crashes.isFile) return 0
        val previous = crashes.record()
        return if (previous.text("operation") == operation && previous.text("source") == source)
            previous.text("count").toInt() else 0
    }

    private fun source(request: JsonObject): String =
        (request["source"] as? JsonPrimitive)?.content?.let {
            if (it.startsWith("content://")) it else File(it).canonicalPath
        } ?: ""

    private fun File.record(): JsonObject = Json.parseToJsonElement(readText()).jsonObject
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

    // 独立核对相对路径和内容。每项是 UTF-8 路径、零字节和固定 32 字节的内容摘要。
    private fun digest(cancelled: () -> Boolean = { false }): String? {
        val all = MessageDigest.getInstance("SHA-256")
        val content = MessageDigest.getInstance("SHA-256")
        val buffer = ByteArray(128 * 1024)
        val files = mods.walkTopDown().onEnter { it != tmp }.onFail { _, error -> throw error }
            .filter { it.isFile }.sortedBy { it.path }
        for (file in files) {
            all.update(file.relativeTo(mods).invariantSeparatorsPath.encodeToByteArray())
            all.update(0)
            open(file).use { stream ->
                while (true) {
                    if (cancelled()) return null
                    val count = stream.read(buffer)
                    if (count < 0) break
                    content.update(buffer, 0, count)
                }
            }
            all.update(content.digest())
        }
        return all.digest().toHexString()
    }
}
