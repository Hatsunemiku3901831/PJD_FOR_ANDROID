package dev.pjdfa.game.manager

import android.content.Context
import android.net.Uri
import android.provider.DocumentsContract
import android.provider.DocumentsContract.Document
import dev.pjdfa.game.entryTrial
import dev.pjdfa.game.work.WorkTask
import dev.pjdfa.game.work.workError
import java.io.File
import java.io.IOException
import java.io.InputStream
import kotlinx.serialization.json.*

internal interface ImportDocuments {
    fun children(uri: String): List<ImportSource>
    fun open(uri: String): InputStream
}

// 只在工作服务的长任务线程读取授权的内容地址。目录沿用选择器授予的树权限。
internal fun withImportSource(context: Context, task: WorkTask, call: (ByteArray) -> ByteArray): ByteArray {
    val request = Json.parseToJsonElement(task.request.decodeToString()).jsonObject
    if ("download" in request) {
        val area = entryTrial(context.filesDir)?.root ?: context.filesDir
        val input = JsonObject(request + ("available" to JsonPrimitive(area.usableSpace)))
        return DownloadStore(area).run(task, input, call)
    }
    val resolver = context.contentResolver
    val documents = object : ImportDocuments {
        override fun open(uri: String) = resolver.openInputStream(Uri.parse(uri)) ?: throw IOException()

        override fun children(uri: String): List<ImportSource> {
            val parent = Uri.parse(uri)
            val children = DocumentsContract.buildChildDocumentsUriUsingTree(parent, DocumentsContract.getDocumentId(parent))
            val fields = arrayOf(Document.COLUMN_DOCUMENT_ID, Document.COLUMN_DISPLAY_NAME,
                Document.COLUMN_MIME_TYPE, Document.COLUMN_SIZE)
            val result = mutableListOf<ImportSource>()
            resolver.query(children, fields, null, null, null)?.use { rows ->
                while (!task.cancelled() && rows.moveToNext()) {
                    val child = DocumentsContract.buildDocumentUriUsingTree(parent, rows.getString(0))
                    val folder = rows.getString(2) == Document.MIME_TYPE_DIR
                    val bytes = if (folder || rows.isNull(3)) null else rows.getLong(3).takeIf { it >= 0 }
                    result.add(ImportSource(child.toString(), rows.getString(1) ?: throw IOException(), folder, bytes))
                }
            } ?: throw IOException()
            return result
        }
    }
    return stageImport(context.cacheDir.resolve("import"), task, documents, call, request)
}

internal fun stageImport(
    cache: File, task: WorkTask, documents: ImportDocuments, call: (ByteArray) -> ByteArray,
    request: JsonObject = Json.parseToJsonElement(task.request.decodeToString()).jsonObject,
): ByteArray {
    val uri = request.string("source")
    if (!uri.startsWith("content://")) return call(task.request)
    val source = ImportSource(uri, request.string("name"), request.getValue("folder").jsonPrimitive.boolean,
        request["sourceBytes"]?.jsonPrimitive?.long)
    if (!source.folder && source.name.contains(Regex("""(?i)\.7z\.[0-9]{3,}$"""))) {
        return workError("invalid", "《${source.name}》是 7z 分卷，请先解压全部分卷，再导入完整文件夹")
    }
    val copy = ImportCopy(documents, task, request.getValue("available").jsonPrimitive.long, source.bytes)
    // 上一次工作进程被终止时可能还没执行 finally。长任务串行，这里只有上次暂存的内容。
    try {
        val local = try {
            if (cache.exists()) cache.deleteRecursively()
            if (!cache.mkdir()) throw IOException()
            copy.save(source, cache)
        } catch (error: SpaceRequired) {
            return workError("space", error.message!!)
        } catch (_: SecurityException) {
            return workError("io", "无法访问《${source.name}》，请重新选择")
        } catch (_: IOException) {
            if (task.cancelled()) return task.cancellation()
            return workError("io", "无法完整读取或暂存《${source.name}》，请检查文件和剩余空间")
        }
        if (task.cancelled()) return task.cancellation()
        val input = JsonObject(request + mapOf(
            "source" to JsonPrimitive(local.path),
            "available" to JsonPrimitive(minOf(copy.remaining, cache.usableSpace)),
        ))
        return call(input.toString().encodeToByteArray())
    } finally {
        cache.deleteRecursively()
    }
}

private class SpaceRequired(need: Long, free: Long) : IOException("暂存空间不足，需要 $need 字节，可用 $free 字节")

private class ImportCopy(
    val documents: ImportDocuments, val task: WorkTask, val available: Long, val total: Long?,
) {
    private val buffer = ByteArray(128 * 1024)
    private var written = 0L
    private var nextReport = 0L
    val remaining get() = available - written

    fun save(source: ImportSource, parent: File): File {
        if (task.cancelled()) throw IOException()
        val name = source.name
        if (name.isEmpty() || name == "." || name == ".." || '/' in name || '\\' in name || '\u0000' in name)
            throw IOException()
        val target = parent.resolve(name)
        if (source.folder) {
            if (!target.mkdir()) throw IOException()
            for (child in documents.children(source.uri)) save(child, target)
        } else {
            if (source.bytes != null && source.bytes > remaining) throw SpaceRequired(source.bytes, remaining)
            if (!target.createNewFile()) throw IOException()
            documents.open(source.uri).use { input -> copyFile(input, target, source.bytes) }
        }
        return target
    }

    private fun copyFile(input: InputStream, target: File, size: Long?) {
        val start = written
        target.outputStream().use { output ->
            while (true) {
                if (task.cancelled()) throw IOException()
                val count = input.read(buffer)
                if (count < 0) break
                if (count > remaining) throw SpaceRequired(count.toLong(), remaining)
                output.write(buffer, 0, count)
                written += count
                val now = System.nanoTime()
                if (now >= nextReport) {
                    task.progress("正在读取导入文件", written, total ?: 0L, written)
                    nextReport = now + 100_000_000L
                }
            }
        }
        if (size != null && written - start != size) throw IOException()
    }
}
