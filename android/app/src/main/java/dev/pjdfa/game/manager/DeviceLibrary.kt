package dev.pjdfa.game.manager

import android.content.Context
import android.widget.Toast
import dev.pjdfa.game.*
import dev.pjdfa.game.work.*
import java.io.File
import java.io.IOException
import java.time.Instant
import kotlinx.serialization.json.*

// 主进程只持有 Binder 客户端。目录、剩余空间及编解码器能力由 :work 补齐。
internal fun deviceLibrary(context: Context): LibraryApi {
    val client = WorkClient(context, fromManager = true)
    return LibraryApi { operation, request, progress, reply ->
        val id = client.submit(operation, request.toString().encodeToByteArray(), progress = progress) {
            val response = Json.parseToJsonElement(it.response.decodeToString()).jsonObject
            if ("ok" in response && (operation == "device-apply" || operation == "device-reapply")) {
                val scope = if (entryTrial(context.filesDir) == null) "launch" else "launch-test"
                val settings = context.getSharedPreferences(scope, Context.MODE_PRIVATE)
                if (!settings.getBoolean("original-song-numbers", false)) {
                    Toast.makeText(context, R.string.manager_playlist_notice, Toast.LENGTH_LONG).show()
                    settings.edit().putBoolean("original-song-numbers", true).apply()
                }
            }
            reply(response)
        }
        val cancel: () -> Unit = { client.cancel(id) }
        cancel
    }
}

internal fun Context.runLibraryOperation(task: WorkTask, version: String): ByteArray {
    val trial = entryTrial(filesDir)
    val area = trial?.root ?: filesDir
    val baseRoot = trial.baseRoot(filesDir)
    val files = GameFiles(getExternalFilesDir(null) ?: return workError("io", "无法访问镜像目录。"))
    if (task.operation.startsWith("game-")) {
        if (trial != null) return workError("invalid", "入口验收的游戏文件只读。")
        if (GameHistory(this).running()) return workError("busy", "请先退出游戏，再准备游戏文件。")
        val rules = catalog()
        return setupGame(task, files, rules) { work ->
            buildBase(work, version, files, baseRoot.resolve("base"), rules)
        }
    }
    if (task.operation == "device-base") {
        if (trial != null && baseRoot == filesDir) return workError("invalid", "入口验收的原版底只读。")
        if (BuildConfig.DEBUG && trial?.filesDir?.resolve("fail-base")?.isFile == true)
            return workError("space", "剩余空间不足，无法制作原版底。")
        return buildBase(task, version, files, baseRoot.resolve("base"), catalog())
    }
    fun invoke(input: ByteArray): ByteArray {
        val request = Json.parseToJsonElement(input.decodeToString()).jsonObject
        val enriched = buildJsonObject {
            request.forEach { (name, value) -> put(name, value) }
            put("base", baseRoot.resolve("base/${baseKey(files.aoc)}").path)
            put("mods", area.resolve("mods").path)
            put("available", request["available"] ?: JsonPrimitive(area.usableSpace))
            when (task.operation) {
                "device-import" -> {
                    put("media", area.resolve("media").path)
                    if ("imported" !in request) put("imported", Instant.now().toString())
                }
                "device-open", "device-apply", "device-reapply" -> {
                    val running = GameHistory(this@runLibraryOperation, trial).running()
                    put("busy", running)
                    putJsonArray("mounted") {
                        val marker = area.resolve("mounted")
                        if (running && marker.isFile) add(marker.readText())
                    }
                }
            }
            put("limits", deviceLimits())
        }
        return Kit.call(task.operation, enriched.toString().encodeToByteArray(), task)
    }
    return if (task.operation == "device-import") withImportSource(this, task, ::invoke)
        else invoke(task.request)
}

private fun Context.catalog(): File {
    val rules = cacheDir.resolve("catalog").apply { mkdirs() }
    for (name in listOf("images.tsv", "game.tsv", "modkit.json")) {
        assets.open("catalog/$name").use { input ->
            rules.resolve(name).outputStream().use { input.copyTo(it) }
        }
    }
    return rules
}

private fun Context.buildBase(
    work: WorkCallbacks, version: String, files: GameFiles, directory: File, rules: File,
): ByteArray {
    if (version != BuildConfig.KERNEL) return workError("invalid", "内核版本与应用不符，请重新安装。")
    val key = baseKey(files.aoc)
    val input = buildJsonObject {
        put("images", files.game.path)
        if (thumbnailMember(files.aoc).isFile) put("jp", files.game.path)
        put("kit", version)
        put("profile", rules.path)
        putJsonArray("selected") {
            selectedImages(files.aoc).forEach { add(it.substringBefore('\t')) }
        }
    }
    lateinit var response: ByteArray
    installBase(directory.resolve(key)) { output ->
        val request = JsonObject(input + ("out" to JsonPrimitive(output.path)))
        response = Kit.call("device-base", request.toString().encodeToByteArray(), work)
        val doc = Json.parseToJsonElement(response.decodeToString()).jsonObject
        if ("error" in doc) return response
        if (doc.getValue("ok").jsonObject.string("key") != key || !readyBase(output.resolve(key))) {
            return workError("io", "新底与本次镜像不符，已保留旧底。")
        }
    }
    // 内核已原子发布。只有游戏已退出才可回收上一版的生成目录。
    if (!GameHistory(this).running()) {
        for (base in directory.listFiles().orEmpty()) {
            if (base.name != key && base.name.matches(Regex("[0-9a-f]{64}")) && base.resolve("base.json").isFile) {
                if (!base.deleteRecursively()) throw IOException("清理旧底失败，${base.name}")
            }
        }
    }
    return response
}
