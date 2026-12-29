package dev.pjdfa.game.manager

import dev.pjdfa.game.work.*
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.net.HttpURLConnection
import java.security.MessageDigest
import java.time.Instant
import kotlinx.serialization.json.*

private const val BAD_SIZE = "下载文件大小不符，已删除，请重新下载"
private const val PLACEHOLDER = "网站上这份是占位文件，请到帖子里的外链手动下载"

// 一个工作进程，沿用导入的长任务队列。记录只在确认以后写，重开应用不再取帖子。
internal class DownloadStore(root: File, private val web: InstallHttp = InstallHttp()) {
    private val directory = root.resolve("one-click")
    private val selection = directory.resolve("selected.json")
    private val validator = directory.resolve("validator")
    private val payload = directory.resolve("payload")

    fun hasPending() = selection.isFile
    fun pending() = if (hasPending()) InstallFile(Json.parseToJsonElement(selection.readText()).jsonObject) else null
    fun discard() = directory.deleteRecursively()

    fun run(task: WorkTask, request: JsonObject, call: (ByteArray) -> ByteArray): ByteArray {
        val file = InstallFile(request.getValue("download").jsonObject)
        val target = payload.resolve(file.name)
        val previous = pending()
        if (previous != null && previous.record != file.record) return workError("busy", "请先继续或取消上次的下载")
        val missing = file.bytes * 2 + (512L shl 20) - target.length() - request.getValue("available").jsonPrimitive.long
        if (missing > 0) return workError("download-space", "下载空间不足，还差 $missing 字节")
        try {
            if (previous == null) {
                payload.mkdirs()
                val next = directory.resolve("selected.part")
                next.writeText(file.record.toString())
                if (!next.renameTo(selection)) throw IOException()
            }
            if (target.length() < file.bytes) transfer(file, target, task)
            checkDownload(file, target, task)
        } catch (error: IOException) {
            if (task.stop == WorkStop.USER || error is DownloadError) discard()
            if (task.cancelled()) return task.cancellation()
            return if (error is DownloadError) workError("download", error.message!!)
                else workError("paused", "下载中断，请检查网络和剩余空间后继续下载")
        }
        val time = Instant.now()
        val input = JsonObject((request - "download") + mapOf(
            "source" to JsonPrimitive(target.path),
            "available" to JsonPrimitive(directory.usableSpace),
            "imported" to JsonPrimitive(time.toString()),
            "origin" to JsonObject(file.origin + ("downloaded" to JsonPrimitive(time.epochSecond))),
        ))
        return try {
            val response = call(input.toString().encodeToByteArray())
            if ((file.bytes <= 128 || file.name.startsWith("do_not_download_", true)) && !task.cancelled()) {
                val result = Json.parseToJsonElement(response.decodeToString()).jsonObject
                val rejected = result["ok"]?.jsonObject?.get("rejected")?.jsonPrimitive?.contentOrNull
                if (rejected != null || result["error"]?.jsonObject?.string("code") == "invalid") {
                    return workError("placeholder", PLACEHOLDER)
                }
            }
            response
        } finally {
            discard()
        }
    }

    private fun transfer(file: InstallFile, target: File, task: WorkTask) {
        val tag = validator.takeIf { it.isFile }?.readText()
        val offset = if (tag != null || file.md5 != null) target.length() else 0L
        val received = web.get(file.url, offset, tag) { response ->
            when (response.responseCode) {
                200 -> save(response, file, target, 0, task)
                206 -> {
                    val range = "bytes $offset-${file.bytes - 1}/${file.bytes}"
                    if (offset == 0L || response.getHeaderField("Content-Range") != range ||
                        (tag != null && response.version() != tag)) return@get false
                    save(response, file, target, offset, task)
                }
                416 -> return@get false
                else -> throw DownloadError(NOT_AVAILABLE)
            }
            true
        }
        // 服务器拒绝范围或给了另一版本的片段，不能拼接。完整的 200 应答可直接覆盖。
        if (!received) web.get(file.url) {
            if (it.responseCode != 200) throw DownloadError(NOT_AVAILABLE)
            save(it, file, target, 0, task)
        }
    }

    private fun HttpURLConnection.version() = getHeaderField("ETag")?.takeIf { it.startsWith('"') }
        ?: getHeaderField("Last-Modified")

    private fun save(
        response: HttpURLConnection, file: InstallFile, target: File, offset: Long, task: WorkTask,
    ) {
        val length = response.contentLengthLong
        if (length >= 0 && length != file.bytes - offset) throw DownloadError(BAD_SIZE)
        val buffer = ByteArray(128 * 1024)
        var written = offset
        var next = 0L
        FileOutputStream(target, offset > 0).use { output ->
            if (offset == 0L) {
                validator.delete()
                response.version()?.let { validator.writeText(it) }
            }
            response.inputStream.use { input ->
                while (!task.cancelled()) {
                    val count = input.read(buffer)
                    if (count < 0) break
                    written += count
                    if (written > file.bytes) throw DownloadError(BAD_SIZE)
                    output.write(buffer, 0, count)
                    val now = System.nanoTime()
                    if (now >= next || written == file.bytes) {
                        task.progress(if (offset == 0L) "正在下载" else "继续下载", written, file.bytes, written)
                        next = now + 100_000_000L
                    }
                }
            }
        }
        // 已声明完整长度却提前断开，保留能续传的片段。完整响应长度和接口不符则拒收。
        if (task.cancelled() || (length >= 0 && written < file.bytes)) throw IOException()
    }

    private fun checkDownload(file: InstallFile, target: File, task: WorkTask) {
        if (task.cancelled()) throw IOException()
        if (target.length() != file.bytes) throw DownloadError(BAD_SIZE)
        if (file.md5 == null) return
        task.progress("正在核对 MD5", 0, file.bytes, file.bytes)
        val digest = MessageDigest.getInstance("MD5")
        val buffer = ByteArray(128 * 1024)
        target.inputStream().use { input ->
            while (true) {
                if (task.cancelled()) throw IOException()
                val count = input.read(buffer)
                if (count < 0) break
                digest.update(buffer, 0, count)
            }
        }
        if (digest.digest().toHexString() != file.md5) throw DownloadError("下载文件 MD5 不符，已删除，请重新下载")
    }
}
