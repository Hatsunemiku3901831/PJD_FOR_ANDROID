package dev.pjdfa.game.manager

import dev.pjdfa.game.Entry
import dev.pjdfa.game.Manage
import kotlinx.serialization.json.*

// 只读 device-list 的显示字段。原因、同号胜者和余量由内核提供。
internal enum class Layer { SONG, SCENE, COSTUME, RESOURCE }

internal data class Part(
    val type: Layer, val title: String, val status: String, val reason: String?,
    val original: String?, val slot: Int?, val winner: String?, val notice: String?,
) {
    val previousNumber: String?
        get() = original?.takeUnless { type == Layer.SONG && it == slot?.toString() }
}

internal data class Pack(
    val id: String, val name: String, val enabled: Boolean, val bytes: Long,
    val author: String, val version: String, val source: String, val description: String,
    val labels: List<Layer>, val summary: String, val notes: List<String>, val contents: List<Part>,
)

internal data class Library(
    val current: String, val plans: List<String>, val packs: List<Pack>, val pending: Boolean,
    val preparing: Boolean, val enabled: Int, val coverSlots: Int, val costumeSlots: Int,
    val freeBytes: Long, val shortage: Int, val warning: String?, val bootError: String?,
) {
    fun search(text: String): List<Pack> {
        val term = text.trim()
        if (term.isEmpty()) return packs
        return packs.filter { pack ->
            pack.name.contains(term, true) || pack.author.contains(term, true) ||
                pack.contents.any { it.title.contains(term, true) }
        }
    }

    // 搜索只改变可见行。拖动仍向内核一次提交完整次序，未拖动的包保持相对次序。
    fun moving(id: String, target: String): List<String> {
        val order = packs.mapTo(mutableListOf()) { it.id }
        val destination = order.indexOf(target)
        order.add(destination, order.removeAt(order.indexOf(id)))
        return order
    }
}

internal fun libraryFrom(reply: JsonObject): Library {
    val remaining = reply.getValue("remaining").jsonObject
    return Library(
        reply.string("current"), reply.array("plans").map { it.jsonObject.string("name") },
        reply.array("packs").map { packFrom(it.jsonObject) }, reply.getValue("pending").jsonPrimitive.boolean,
        reply.getValue("preparing").jsonPrimitive.boolean, reply.getValue("enabledCount").jsonPrimitive.int,
        remaining.getValue("songs").jsonPrimitive.int, remaining.getValue("costumes").jsonPrimitive.int,
        remaining.getValue("bytes").jsonPrimitive.long, reply.getValue("shortage").jsonPrimitive.int,
        reply.text("warning"), reply.text("bootError"),
    )
}

private fun packFrom(doc: JsonObject): Pack {
    val source = doc.getValue("source").jsonObject
    val items = buildList {
        for ((key, layer) in contentLayers) {
            for (part in doc.array(key)) {
                val item = part.jsonObject
                add(Part(
                    layer, item.string("title"), item.string("status"), item.text("reason"),
                    item.text("original"), item.text("slot")?.toInt(), item.text("winner"), item.text("notice"),
                ))
            }
        }
    }
    return Pack(
        doc.string("id"), doc.string("name"), doc.getValue("enabled").jsonPrimitive.boolean,
        doc.getValue("bytes").jsonPrimitive.long, doc.string("author"), doc.string("version"),
        source.text("name") ?: listOfNotNull(source.text("site"), source.text("type"), source.text("id"),
            source.text("file")?.let { "文件号 $it" }, source.text("index")?.let { "序号 $it" },
            source.text("filename"), source.date("updated", "网站更新"), source.date("downloaded", "下载")).joinToString(" / "),
        doc.text("description").orEmpty(), doc.array("labels").map { Layer.valueOf(it.jsonPrimitive.content.uppercase()) },
        doc.text("summary").orEmpty(), doc.array("notes").map { it.jsonPrimitive.content }, items,
    )
}

private val contentLayers = mapOf(
    "songs" to Layer.SONG, "scenes" to Layer.SCENE, "costumes" to Layer.COSTUME,
    "items" to Layer.COSTUME, "resources" to Layer.RESOURCE,
)

internal fun JsonObject.string(key: String) = getValue(key).jsonPrimitive.content
internal fun JsonObject.array(key: String): List<JsonElement> = this[key]?.jsonArray.orEmpty()
private fun JsonObject.text(key: String) = this[key]?.jsonPrimitive?.contentOrNull
private fun JsonObject.date(key: String, label: String) = text(key)?.toLongOrNull()?.let {
    "$label ${java.time.Instant.ofEpochSecond(it).toString().take(10)}"
}

// 沿用 B7 的去向，只决定同一组按钮的先后，不再做启动判断。
internal fun Manage.actions(playing: Boolean) = when {
    playing -> listOf(Entry.ICON)
    !canBypass -> listOf(Entry.RETRY)
    withoutModsFirst -> listOf(Entry.WITHOUT_MODS, Entry.RETRY)
    else -> listOf(Entry.RETRY, Entry.WITHOUT_MODS)
}

// 目标行留给浮起的包，其余可见行只平移一格。松手前不修改方案。
internal fun dragSource(start: Int, target: Int, row: Int) = when {
    row >= start && row < target -> row + 1
    row <= start && row > target -> row - 1
    else -> row
}
