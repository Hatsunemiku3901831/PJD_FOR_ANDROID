package dev.pjdfa.game.manager

import android.content.Context
import android.net.Uri
import android.os.ParcelFileDescriptor
import dev.pjdfa.game.*
import dev.pjdfa.game.work.*
import java.io.File
import java.io.IOException
import java.util.concurrent.TimeUnit
import kotlinx.serialization.json.*

// 只有工作进程持有描述符。交给内核的是借用的整数，不暂存大文件，也不保留授权。
internal fun Context.setupGame(
    task: WorkTask, files: GameFiles, profile: File, base: (WorkCallbacks) -> ByteArray,
): ByteArray {
    if (BuildConfig.DEBUG && task.operation == "game-import")
        return workError("invalid", "调试包不含生成工具，请使用电脑部署或安装含生成工具的版本。")
    val handles = mutableListOf<ParcelFileDescriptor>()
    fun open(source: JsonObject): Int {
        val uri = Uri.parse(source.string("uri"))
        val handle = contentResolver.openFileDescriptor(uri, "r") ?: throw IOException("无法打开所选文件。")
        handles.add(handle)
        return handle.fd
    }
    return try {
        val input = Json.parseToJsonElement(task.request.decodeToString()).jsonObject
        val keys = filesDir.resolve("keys/prod.keys")
        val request = buildJsonObject {
            if (task.operation == "game-keys") {
                put("fd", open(input))
                put("out", keys.path)
            } else {
                put("game", files.game.path)
                put("profile", profile.path)
                put("keys", keys.path)
                putJsonArray("sources") {
                    for (item in input.array("sources")) addJsonObject {
                        put("name", item.jsonObject.string("name"))
                        put("fd", open(item.jsonObject))
                    }
                }
                if (task.operation == "game-import") put("available", files.root.usableSpace)
            }
        }
        runSetup(task, files, request,
            { work -> Kit.call(task.operation, request.toString().encodeToByteArray(), work) },
            { name -> assets.open("setup/$name").use { it.readBytes() } },
            { output -> translateShaders(files.romfs, output, task) }, base)
    } catch (_: SecurityException) {
        workError("io", "无法访问所选文件，请重新选择。")
    } catch (error: IOException) {
        workError("io", error.message ?: "无法读写游戏文件。")
    } finally {
        handles.forEach { it.close() }
    }
}

internal fun runSetup(
    task: WorkTask, files: GameFiles, request: JsonObject, kernel: (WorkCallbacks) -> ByteArray,
    asset: (String) -> ByteArray, translate: (File) -> Unit, base: (WorkCallbacks) -> ByteArray,
): ByteArray {
    if (task.operation != "game-import") return kernel(task)
    val progress = SetupProgress(task)
    val response = if (request.array("sources").isEmpty()) {
        // 升级不重导镜像。选包导入时由内核按待写镜像加相同的预留量统一检查。
        val short = (2L shl 30) - request.getValue("available").jsonPrimitive.long
        if (short > 0) return workError("space", "更新启动文件还差 ${(short + 1048575) / 1048576} MiB。")
        """{"ok":{"written":[],"failed":[]}}""".encodeToByteArray()
    } else {
        val result = kernel(progress)
        val doc = Json.parseToJsonElement(result.decodeToString()).jsonObject
        if ("error" in doc || !files.romfs.isFile ||
            doc.getValue("ok").jsonObject.array("failed").any { it.jsonObject.string("id") == "romfs" }) return result
        result
    }
    if (task.cancelled()) return task.cancellation()
    val manifest = asset("manifest.json")
    if (!files.current(manifest)) {
        progress.advance("准备游戏模块", 90, 95)
        val ready = generateGame(files, progress, manifest, asset) { output ->
            progress.advance("准备着色器", 95, 98)
            translate(output)
        }
        if (!ready) return task.cancellation()
    }
    if (task.cancelled()) return task.cancellation()
    progress.advance("准备原版底", 98, 99)
    val built = base(progress)
    if ("error" in Json.parseToJsonElement(built.decodeToString()).jsonObject) return built
    progress.advance("准备完成", 100, 100)
    return response
}

private class SetupProgress(private val task: WorkTask) : WorkCallbacks {
    private var start = 0L
    private var end = 90L
    private var previous = 0L
    private var bytes = 0L
    private var percent = 0L

    override fun cancelled() = task.cancelled()

    fun advance(stage: String, from: Long, to: Long) {
        start = from
        end = to
        previous = bytes
        progress(stage, 0, 1, 0)
    }

    override fun progress(stage: String, done: Long, total: Long, written: Long) {
        val part = if (total > 0) done.coerceIn(0, total) * (end - start) / total else 0
        percent = maxOf(percent, start + part)
        bytes = maxOf(bytes, previous + written)
        task.progress(stage, percent, 100, bytes)
    }
}

private fun Context.translateShaders(romfs: File, output: File, work: WorkCallbacks) {
    val table = cacheDir.resolve("shader_tasks.tsv")
    assets.open("setup/${table.name}").use { input -> table.outputStream().use { input.copyTo(it) } }
    val tool = File(applicationInfo.nativeLibraryDir, "libpjdf_shaders.so")
    val process = ProcessBuilder(tool.path, romfs.path, table.path, output.path)
        .redirectErrorStream(true).start()
    while (!process.waitFor(200, TimeUnit.MILLISECONDS)) {
        if (work.cancelled()) {
            process.destroyForcibly().waitFor()
            return
        }
    }
    if (process.exitValue() != 0) {
        val reason = process.inputStream.bufferedReader().use { it.readLine() } ?: "着色器转换失败（${process.exitValue()}）"
        throw IOException("$reason。已保留原来的启动文件。")
    }
}
