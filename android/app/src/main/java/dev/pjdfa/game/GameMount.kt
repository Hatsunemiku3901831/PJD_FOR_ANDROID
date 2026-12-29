package dev.pjdfa.game

import java.io.File
import java.io.IOException
import java.nio.file.Files
import java.nio.file.StandardCopyOption.ATOMIC_MOVE
import java.security.MessageDigest
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.longOrNull

// 对齐 AndroidImages 和 androidBaseKey。清单行包括说明文字，保留原来的引号。
internal fun selectedImages(aoc: File) = BuildConfig.GAME_IMAGES.lines().drop(1).filter {
    val name = it.substringBefore('\t')
    name == "romfs" || aoc.resolve("$name.img").isFile
}.sortedBy { it.substringBefore('\t').toIntOrNull() ?: 0 }

private fun digest(text: String) = MessageDigest.getInstance("SHA-256").digest(text.toByteArray()).toHexString()

internal fun imageKey(aoc: File) = digest(
    (listOf(BuildConfig.GAME_IMAGES.substringBefore('\n')) + selectedImages(aoc)).joinToString("\n", postfix = "\n")
)

internal fun thumbnailMember(aoc: File) = aoc.resolveSibling("spr_sel_pvtmb.bin")

internal fun baseKey(aoc: File, kernel: String = BuildConfig.KERNEL, hasAtlas: Boolean = thumbnailMember(aoc).isFile): String {
    val atlas = if (hasAtlas) "\"atlas\":true," else ""
    return digest("""{$atlas"images":"${imageKey(aoc)}","kit":"$kernel"}""")
}

// 只在新底失败后检查同一组镜像的旧底，旧版的 MOD 结果不参与这次启动。
internal fun compatibleBase(parent: File, aoc: File): File? {
    val images = JsonPrimitive(imageKey(aoc))
    return parent.listFiles().orEmpty().firstOrNull { base ->
        if (!readyBase(base)) return@firstOrNull false
        val doc = try { base.resolve("base.json").document() } catch (_: IOException) { return@firstOrNull false }
        val kit = (doc["kit"] as? JsonPrimitive)?.content ?: return@firstOrNull false
        val hasAtlas = (doc["files"] as? JsonObject)?.containsKey("jp/spr_sel_pvtmb.bin") == true
        images == doc["images"] && base.name == baseKey(aoc, kit, hasAtlas)
    }
}

// 发布时已核整份底的摘要。启动只查挂载表和它用的文件。
internal fun readyBase(base: File): Boolean {
    val mount = base.resolve("mount")
    val map = mount.resolve("files.map")
    if (!base.resolve("base.json").isFile || !map.isFile) return false
    val rows = map.readLines().map { it.split('\t') }
    return rows.any { it.getOrNull(1) == "spr_db.bin" } && rows.all {
        if (it.size != 3) return@all false
        val target = mount.resolve(it[1])
        target.isFile && target.length() > 0 && target.length() == it[2].toLongOrNull()
    }
}

// 内核会校验并复用同键目录。已有残底时先在同一文件系统重做，成功才换名。
internal inline fun installBase(base: File, build: (File) -> Unit) {
    val parent = base.parentFile!!
    if (!base.exists() || readyBase(base)) return build(parent)
    val stage = Files.createDirectory(parent.resolve(".building-pjdfa-${java.util.UUID.randomUUID()}").toPath()).toFile()
    try {
        build(stage)
        val replacement = stage.resolve(base.name)
        val damaged = stage.resolve("damaged")
        Files.move(base.toPath(), damaged.toPath(), ATOMIC_MOVE)
        try {
            Files.move(replacement.toPath(), base.toPath(), ATOMIC_MOVE)
        } catch (error: IOException) {
            Files.move(damaged.toPath(), base.toPath(), ATOMIC_MOVE)
            throw error
        }
    } finally {
        stage.deleteRecursively()
    }
}

private val resultPath = Regex("""applied/[0-9]+/result\.json""")
private val tables = listOf("tables/roster.tsv", "tables/names.tsv", "tables/font.tsv")

internal fun Ready.recordMount(area: File) {
    val mounted = area.resolve("mounted")
    if (layer == null) mounted.delete() else mounted.writeText(layer.name)
}

internal fun Ready.withResult(mods: File?, key: String): Ready {
    if (mods == null) return this
    if (mods.resolve("publishing").exists()) return copy(modError = "MOD 结果还在发布。")
    val current = mods.resolve("current")
    if (!current.exists()) return this
    return try {
        val relative = (current.document()["result"] as? JsonPrimitive)?.content.orEmpty()
        if (!resultPath.matches(relative)) return copy(modError = "MOD 结果路径无效。")
        val file = mods.resolve(relative)
        val result = file.document()
        val folder = file.parentFile!!
        val cleanup = folder.parentFile!!.list().orEmpty().any { it != folder.name && it.toLongOrNull() != null }
        val packs = result["packs"] as? JsonArray
        val from = (result["base"] as? JsonPrimitive)?.content.orEmpty()
        if (result["format"] != JsonPrimitive("pjdfa-result/1") || !from.matches(Regex("[a-f0-9]{64}")) ||
            packs == null || result["tables"] != JsonArray(tables.map { JsonPrimitive(it) })
        ) return copy(modError = "$relative 格式或底不符。")
        if (packs.isEmpty() && result["map"] == JsonNull) return copy(cleanup = cleanup)
        if (from != key) return copy(reapply = true, modError = "$relative 需要按新底重新应用。")
        val sizes = result["files"] as? JsonObject
        if (packs.isEmpty() || result["map"] != JsonPrimitive("files.map") || sizes == null ||
            !sizes.keys.containsAll(tables + "files.map")
        ) return copy(modError = "$relative 缺少路径表或三张表的记录。")
        for ((name, size) in sizes) {
            val target = folder.resolve(name)
            if (!target.isFile || target.length() != (size as? JsonPrimitive)?.longOrNull) {
                return copy(modError = "MOD 结果缺少 $name 或大小不符。")
            }
        }
        copy(layer = folder, cleanup = cleanup)
    } catch (error: IOException) {
        copy(modError = "读取 MOD 结果失败，${error.message.orEmpty()}")
    }
}

private fun File.document(): JsonObject {
    try {
        return Json.parseToJsonElement(readText()) as? JsonObject ?: throw IOException("$name 不是对象。")
    } catch (_: SerializationException) {
        throw IOException("$name 不是有效的 JSON。")
    }
}
