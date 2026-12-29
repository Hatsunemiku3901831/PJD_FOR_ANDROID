package dev.pjdfa.game

import java.io.File
import java.io.IOException
import java.security.MessageDigest
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.longOrNull

// 对齐 AndroidImages 和 androidBaseKey。清单行包括说明文字，保留原来的引号。
internal fun baseKey(aoc: File, kernel: String = BuildConfig.KERNEL): String {
    val rows = BuildConfig.GAME_IMAGES.lines()
    val selected = rows.drop(1).filter {
        val name = it.substringBefore('\t')
        name == "romfs" || aoc.resolve("$name.img").isFile
    }.sortedBy { it.substringBefore('\t').toIntOrNull() ?: 0 }
    fun digest(text: String) = MessageDigest.getInstance("SHA-256").digest(text.toByteArray()).toHexString()
    val images = digest((listOf(rows.first()) + selected).joinToString("\n", postfix = "\n"))
    return digest("""{"images":"$images","kit":"$kernel"}""")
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

private val resultPath = Regex("""applied/[0-9]+/result\.json""")
private val tables = listOf("tables/roster.tsv", "tables/names.tsv", "tables/font.tsv")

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
        val packs = result["packs"] as? JsonArray
        if (result["format"] != JsonPrimitive("pjdfa-result/1") || result["base"] != JsonPrimitive(key) ||
            packs == null || result["tables"] != JsonArray(tables.map { JsonPrimitive(it) })
        ) return copy(modError = "$relative 格式或底不符。")
        if (packs.isEmpty() && result["map"] == JsonNull) return this
        val sizes = result["files"] as? JsonObject
        if (packs.isEmpty() || result["map"] != JsonPrimitive("files.map") || sizes == null ||
            !sizes.keys.containsAll(tables + "files.map")
        ) return copy(modError = "$relative 缺少路径表或三张表的记录。")
        val folder = file.parentFile!!
        for ((name, size) in sizes) {
            val target = folder.resolve(name)
            if (!target.isFile || target.length() != (size as? JsonPrimitive)?.longOrNull) {
                return copy(modError = "MOD 结果缺少 $name 或大小不符。")
            }
        }
        copy(layer = folder)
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
