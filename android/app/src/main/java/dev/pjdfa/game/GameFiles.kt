package dev.pjdfa.game

import java.io.File
import java.io.IOException
import java.security.MessageDigest
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.longOrNull

internal sealed interface GameStatus
internal data class Unavailable(val reason: String) : GameStatus
internal data class Ready(val files: GameFiles, val framerate: Int) : GameStatus {
    fun environment(debug: Boolean) = buildMap {
        put("EXT_APP_MODULES", files.modules.path)
        put("DM_VK_SHADERS", files.shaders.path)
        put("DM_ROMFS", files.romfs.path)
        put("DM_AOC_DIR", files.aoc.path)
        put("DM_LANG", BuildConfig.GAME_LANGUAGE)
        put("DM_OPMODE", "1")
        put("DM_OPMODE_LOCK", "1")
        put("DM_YIELD_WATCH", "58300")
        put("DM_YIELD_BACKOFF", "100:250")
        put("DM_VK_WINDOW_GAME_RATE", "1")
        put("DM_PRESENT_HZ", framerate.toString())
        put("DM_ADAPTIVE_FPS", "0")
        if (debug) put("DM_CTL", files.control.path)
    }
}

internal data class GameFiles(val root: File) {
    val generated = root.resolve("generated")
    val manifest = generated.resolve("manifest.json")
    val modules = generated.resolve("mods")
    val shaders = generated.resolve("shaders.dmsv")
    val romfs = root.resolve("game/RomFS")
    val aoc = root.resolve("game/aoc")
    val control = root.resolve("ctl.txt")
}

private const val FORMAT = 1L
private val sha256 = Regex("[a-f0-9]{64}")
private val modules = BuildConfig.MODULES.split(' ')
private val required = buildSet {
    add("shaders.dmsv")
    for (module in modules) {
        for (suffix in listOf("patched.bin", "fixups.tsv", "gates.tsv")) add("mods/$module.$suffix")
    }
}

internal fun inspectGame(root: File?): GameStatus {
    if (root == null) return Unavailable("无法访问应用的外部文件目录。")
    val files = GameFiles(root)
    if (!files.manifest.isFile) return Unavailable("缺少启动清单 generated/manifest.json，请先传入生成物。")
    return try {
        val manifest = Json.parseToJsonElement(files.manifest.readText()) as? JsonObject
            ?: return Unavailable("启动清单不是 JSON 对象。")
        inspectManifest(files, manifest)
    } catch (_: SerializationException) {
        Unavailable("启动清单不是有效的 JSON，请重新生成。")
    } catch (error: IOException) {
        Unavailable("读取启动文件失败，${error.message.orEmpty()}")
    }
}

private fun inspectManifest(files: GameFiles, manifest: JsonObject): GameStatus {
    val version = manifest["format"].number() ?: return Unavailable("启动清单缺少有效的格式版本。")
    if (version != FORMAT) return Unavailable("不支持启动清单格式 $version，当前仅支持 $FORMAT。")
    if (!manifest["generator"].digest()) return Unavailable("启动清单的生成器摘要格式有误。")
    val fps = manifest["framerate"].number()
    if (manifest["display"].text() !in BuildConfig.DISPLAYS.split(' ') || fps != 60L) {
        return Unavailable("暂不支持启动清单中的画面档或帧率。")
    }
    val inputs = manifest["inputs"] as? JsonObject ?: return Unavailable("启动清单缺少输入记录。")
    for (name in modules + listOf("rtld", "main.npdm")) {
        if ("exefs/$name" !in inputs) return Unavailable("启动清单缺少 exefs/$name 的输入记录。")
    }
    if (inputs.keys.none { it.endsWith(".bnsh") }) return Unavailable("启动清单缺少着色器输入记录。")
    for ((name, digest) in inputs) {
        if (!digest.digest()) return Unavailable("输入文件 $name 的摘要格式有误。")
    }
    val entries = manifest["files"] as? JsonObject ?: return Unavailable("启动清单缺少产物记录。")
    (required - entries.keys).firstOrNull()?.let { return Unavailable("启动清单漏列了 $it。") }
    (entries.keys - required).firstOrNull()?.let { return Unavailable("启动清单多列了 $it。") }
    return checkOutputs(files, entries) ?: Ready(files, fps.toInt())
}

private fun checkOutputs(files: GameFiles, entries: JsonObject): Unavailable? {
    val names = files.generated.walkTopDown().onFail { _, error -> throw error }
        .filter { it.isFile }.map { it.relativeTo(files.generated).invariantSeparatorsPath }
    val extra = names.firstOrNull { it != "manifest.json" && it !in required }
    if (extra != null) return Unavailable("生成目录多出未登记的文件 $extra。")
    for (name in required) {
        val entry = entries[name] as? JsonObject ?: return Unavailable("启动清单中 $name 的记录格式有误。")
        val bytes = entry["bytes"].number()
        if (bytes == null || bytes < 0 || !entry["sha256"].digest()) {
            return Unavailable("启动清单中 $name 的大小或摘要格式有误。")
        }
        val file = files.generated.resolve(name)
        if (!file.isFile) return Unavailable("缺少启动文件 $name，请重新传入。")
        if (file.length() != bytes) return Unavailable("启动文件 $name 的大小与清单不符。")
        if (fingerprint(file) != entry["sha256"].text()) return Unavailable("启动文件 $name 的 SHA-256 与清单不符。")
    }
    return null
}

private fun JsonElement?.text() = (this as? JsonPrimitive)?.takeIf { it.isString }?.content
private fun JsonElement?.number() = (this as? JsonPrimitive)?.takeUnless { it.isString }?.longOrNull
private fun JsonElement?.digest() = sha256.matches(text().orEmpty())

private fun fingerprint(file: File): String {
    val digest = MessageDigest.getInstance("SHA-256")
    val block = ByteArray(128 * 1024)
    file.inputStream().use { input ->
        while (true) {
            val count = input.read(block)
            if (count < 0) break
            digest.update(block, 0, count)
        }
    }
    return digest.digest().toHexString()
}
