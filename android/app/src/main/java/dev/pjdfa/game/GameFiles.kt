package dev.pjdfa.game

import java.io.File
import java.io.IOException
import java.io.RandomAccessFile
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.security.MessageDigest
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.longOrNull

internal sealed interface GameStatus
internal enum class Missing { BODY, GENERATED, UPGRADE }
internal data class Unavailable(val reason: String, val missing: Missing? = null) : GameStatus
internal val missingBase = Unavailable("底还没准备好。")
internal data class Ready(
    val files: GameFiles, val memory: String = "111",
    val baseMap: File? = null, val layer: File? = null, val modError: String? = null,
    val reapply: Boolean = false, val oldBase: Boolean = false, val cleanup: Boolean = false,
) : GameStatus {
    fun environment(debug: Boolean, withoutMods: Boolean = false) = buildMap {
        put("EXT_APP_MODULES", files.modules.path)
        put("DM_VK_SHADERS", files.shaders.path)
        put("DM_ROMFS", files.romfs.path)
        put("DM_AOC_DIR", files.aoc.path)
        val applied = layer.takeUnless { withoutMods }
        if (baseMap != null || applied != null || withoutMods) {
            put("DM_ROMFS_OVERLAY", listOfNotNull(applied?.resolve("files.map"), baseMap).joinToString(":"))
        }
        if (applied != null) put("PJD_LAYER", applied.path)
        put("DM_LANG", BuildConfig.GAME_LANGUAGE)
        put("DM_OPMODE", "1")
        put("DM_OPMODE_LOCK", "1")
        put("DM_YIELD_WATCH", "58300")
        put("DM_YIELD_BACKOFF", "100:250")
        put("DM_VK_WINDOW_GAME_RATE", "1")
        put("DM_PRESENT_INTERVAL", "display")
        put("DM_FPS_TARGET", "0")
        put("DM_ADAPTIVE_FPS", "0")
        val stage = if (debug) memory else "111"
        if (stage[0] == '1') put("DM_VK_ZEROCOPY_LAZY", "2")
        if (stage[1] == '1') put("DM_VK_IMG_BLOCKS", "0")
        if (stage[2] == '1') put("PJD_VK_COMPACT_DESCRIPTORS", "1")
        if (debug) put("DM_CTL", files.control.path)
    }
}

internal data class GameFiles(val root: File, val bodyOnly: Boolean = false) {
    val generated = root.resolve("generated")
    val manifest = generated.resolve("manifest.json")
    val modules = generated.resolve("mods")
    val shaders = generated.resolve("shaders.dmsv")
    val game = root.resolve("game")
    val romfs = game.resolve("romfs.img")
    val aoc = game.resolve(if (bodyOnly) "empty-aoc" else "aoc")
    val control = root.resolve("ctl.txt")
    val memoryControl = root.resolve("ctl-memory.txt")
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

internal fun GameFiles.current(setup: ByteArray): Boolean =
    manifest.isFile && fingerprint(manifest) == MessageDigest.getInstance("SHA-256").digest(setup).toHexString() &&
        required.all { generated.resolve(it).isFile }

internal data class ImageRecord(val bytes: Long, val index: String)
private val knownImages = BuildConfig.GAME_IMAGES.lines().drop(1).associate {
    val fields = it.split('\t')
    fields[0] to ImageRecord(fields[3].toLong(), fields[5])
}

internal fun inspectGame(
    root: File?, images: Map<String, ImageRecord> = knownImages,
    full: Boolean = true, debug: Boolean = BuildConfig.DEBUG,
    filesDir: File? = null, bodyOnly: Boolean = false, mods: File? = filesDir?.resolve("mods"),
    allowOld: Boolean = false, setupManifest: ByteArray? = null,
): GameStatus {
    if (root == null) return Unavailable("无法访问应用的外部文件目录。")
    val files = GameFiles(root, bodyOnly)
    if (setupManifest != null && files.romfs.isFile && !files.current(setupManifest)) {
        val hasModules = modules.all { files.game.resolve("exefs/$it").isFile }
        return if (hasModules) Unavailable("需要更新启动文件。", Missing.UPGRADE)
        else Unavailable("请重新选择游戏文件，补齐启动模块。", Missing.GENERATED)
    }
    if (!files.manifest.isFile) return Unavailable("缺少启动清单 generated/manifest.json。", Missing.GENERATED)
    return try {
        val manifest = Json.parseToJsonElement(files.manifest.readText()) as? JsonObject
            ?: return Unavailable("启动清单不是 JSON 对象。")
        val game = inspectManifest(files, manifest, full)
        if (game !is Ready) return game
        checkImages(files, images)?.let { return it }
        val features = manifest["features"] as? JsonArray ?: return Unavailable("启动清单缺少插件名单。")
        val wide = JsonPrimitive("wide-sprites") in features
        val status = if (wide) {
            val key = baseKey(files.aoc)
            val base = filesDir?.resolve("base/$key")
            if (base != null && readyBase(base)) {
                game.copy(baseMap = base.resolve("mount/files.map")).withResult(mods, key)
            } else {
                if (!allowOld || base == null) return missingBase
                val old = compatibleBase(base.parentFile!!, files.aoc) ?: return missingBase
                game.copy(baseMap = old.resolve("mount/files.map"), oldBase = true)
            }
        } else game
        if (!debug || !files.memoryControl.isFile) return status
        val stage = files.memoryControl.readText().removeSuffix("\n").removeSuffix("\r")
        if (stage !in listOf("000", "100", "110", "111")) {
            return Unavailable("ctl-memory.txt 只接受 000、100、110 或 111。")
        }
        status.copy(memory = stage)
    } catch (_: SerializationException) {
        Unavailable("启动清单不是有效的 JSON，请重新生成。")
    } catch (error: IOException) {
        Unavailable("读取启动文件失败，${error.message.orEmpty()}")
    }
}

private fun inspectManifest(files: GameFiles, manifest: JsonObject, full: Boolean): GameStatus {
    val version = manifest["format"].number() ?: return Unavailable("启动清单缺少有效的格式版本。")
    if (version != FORMAT) return Unavailable("不支持启动清单格式 $version，当前仅支持 $FORMAT。")
    if (!manifest["generator"].digest()) return Unavailable("启动清单的生成器摘要格式有误。")
    if (manifest["display"].text() !in BuildConfig.DISPLAYS.split(' ') || manifest["framerate"].text() != "auto") {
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
    return checkOutputs(files, entries, full) ?: Ready(files)
}

private fun checkOutputs(files: GameFiles, entries: JsonObject, full: Boolean): Unavailable? {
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
        if (!file.isFile) return Unavailable("缺少启动文件 $name，请重新传入。", Missing.GENERATED)
        if (file.length() != bytes) return Unavailable("启动文件 $name 的大小与清单不符。")
        if (full && fingerprint(file) != entry["sha256"].text()) {
            return Unavailable("启动文件 $name 的 SHA-256 与清单不符。")
        }
    }
    return null
}

private fun JsonElement?.text() = (this as? JsonPrimitive)?.takeIf { it.isString }?.content
private fun JsonElement?.number() = (this as? JsonPrimitive)?.takeUnless { it.isString }?.longOrNull
private fun JsonElement?.digest() = sha256.matches(text().orEmpty())

private fun checkImages(files: GameFiles, images: Map<String, ImageRecord>): Unavailable? {
    if (!files.romfs.isFile) return Unavailable("缺少本体镜像 game/romfs.img。", Missing.BODY)
    val expected = images.mapKeys { (name, _) ->
        if (name == "romfs") files.romfs else files.aoc.resolve("$name.img")
    }
    val addons = files.aoc.listFiles().orEmpty()
    for (item in addons) {
        if (item.isDirectory && item.name.toIntOrNull() != null && !files.aoc.resolve("${item.name}.img").isFile) {
            return Unavailable("缺少对应的 DLC 镜像，请先移出散文件目录 aoc/${item.name}。")
        }
    }
    val game = files.game.listFiles() ?: return Unavailable("无法列出本体镜像目录。")
    for (file in game + addons) {
        if (file.extension != "img") continue
        val entry = expected[file] ?: return Unavailable("不认识镜像 ${file.name}，请移出游戏目录。")
        if (!file.isFile || file.length() != entry.bytes) return Unavailable("${file.name} 大小不符，请重新传入。")
        if (fingerprint(file, indexOnly = true) != entry.index) {
            return Unavailable("${file.name} 的镜像头或索引不符，请重新传入。")
        }
    }
    return null
}

internal fun fingerprint(file: File, indexOnly: Boolean = false): String? {
    val digest = MessageDigest.getInstance("SHA-256")
    val block = ByteArray(128 * 1024)
    RandomAccessFile(file, "r").use { input ->
        if (indexOnly) {
            val header = ByteBuffer.allocate(32).order(ByteOrder.LITTLE_ENDIAN)
            input.readFully(header.array())
            val offset = header.getLong(8)
            if (offset !in 32L..input.length() || header.getLong(16) != input.length() - offset) return null
            digest.update(header.array())
            input.seek(offset)
        }
        while (true) {
            val count = input.read(block)
            if (count < 0) break
            digest.update(block, 0, count)
        }
    }
    return digest.digest().toHexString()
}
