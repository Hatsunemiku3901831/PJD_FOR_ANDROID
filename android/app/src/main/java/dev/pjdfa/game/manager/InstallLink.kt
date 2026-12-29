package dev.pjdfa.game.manager

import java.time.OffsetDateTime
import kotlinx.serialization.json.*

internal const val BANANA = "gamebanana.com"
internal const val ARCHIVE = "divamodarchive.com"
internal const val NOT_AVAILABLE = "暂时用不了，请手动下载后导入"
internal const val NOT_A_LINK = "不认识这个链接"

private val gameLink = Regex("divamodmanager:https://${Regex.escape(BANANA)}/mmdl/([0-9]+),(Mod|Sound|Wip),([0-9]+)")
private val archiveLink = Regex("divamodmanager:dma/([0-9]+)")

// 不能先解码再拆段。协议名以外的内容全部是未验证的原始文本。
internal fun parseInstallLink(raw: String): InstallLink? {
    if (raw.length > 2048 || raw.toByteArray().size > 2048) return null
    fun id(text: String) = text.toIntOrNull()?.takeIf { it > 0 }
    archiveLink.matchEntire(raw)?.let { return InstallLink("posts", id(it.groupValues[1]) ?: return null, null) }
    val (_, file, type, post) = gameLink.matchEntire(raw)?.groupValues ?: return null
    return InstallLink(type, id(post) ?: return null, id(file) ?: return null)
}

internal data class InstallPost(
    val site: String, val name: String, val author: String, val dependencies: List<String>,
    val files: List<InstallFile>, var selected: InstallFile? = files.singleOrNull(),
)

internal data class InstallLink(val type: String, val id: Int, val file: Int?) {
    val site = if (file == null) "DivaModArchive" else "GameBanana"
    val api = if (file == null) "https://$ARCHIVE/api/v1/posts/$id"
        else "https://$BANANA/apiv11/$type/$id/ProfilePage"

    fun post(text: String): InstallPost {
        val data = Json.parseToJsonElement(text).jsonObject
        return if (file == null) archive(data) else banana(data, file)
    }

    private fun banana(data: JsonObject, number: Int): InstallPost {
        require(data.getValue("_idRow").jsonPrimitive.int == id)
        require(listOf("_bIsPrivate", "_bIsTrashed", "_bIsWithheld").none { data[it]?.jsonPrimitive?.boolean == true })
        val row = data.array("_aFiles").map { it.jsonObject }.singleOrNull {
            it.getValue("_idRow").jsonPrimitive.int == number
        } ?: throw IllegalArgumentException("找不到这个文件")
        require(row["_bIsArchived"]?.jsonPrimitive?.boolean != true)
        val md5 = row.string("_sMd5Checksum").lowercase()
        require(md5.matches(Regex("[0-9a-f]{32}")))
        val updated = data["_tsDateUpdated"]?.jsonPrimitive?.longOrNull?.takeIf { it > 0 }
            ?: data.getValue("_tsDateModified").jsonPrimitive.long
        val file = selection(type, number, row.string("_sFile"), row.getValue("_nFilesize").jsonPrimitive.long, updated, md5)
        val needs = data["_aRequirements"]?.takeUnless { it is JsonNull }?.jsonArray.orEmpty()
            .map { it.jsonArray.first().jsonPrimitive.content }
        val authors = data.array("_aCredits").firstOrNull { it.jsonObject.string("_sGroupName") == "Key Authors" }
            ?.jsonObject?.array("_aAuthors").orEmpty().joinToString("、") { it.jsonObject.string("_sName") }
            .ifBlank { data.getValue("_aSubmitter").jsonObject.string("_sName") }
        return InstallPost(site, data.string("_sName"), authors, needs, listOf(file))
    }

    private fun archive(data: JsonObject): InstallPost {
        require(data.getValue("id").jsonPrimitive.int == id && !data.getValue("private").jsonPrimitive.boolean)
        val names = data.array("file_names")
        val sizes = data.array("file_sizes")
        require(names.isNotEmpty() && names.size == sizes.size && names.size == data.array("files").size)
        val updated = OffsetDateTime.parse(data.string("time")).toEpochSecond()
        val choices = names.mapIndexed { index, name ->
            selection(data.string("post_type"), index, name.jsonPrimitive.content, sizes[index].jsonPrimitive.long, updated)
        }
        val authors = data.array("authors").joinToString("、") {
            it.jsonObject.string("display_name").ifBlank { it.jsonObject.string("name") }
        }
        val needs = data["dependencies"]?.takeUnless { it is JsonNull }?.jsonArray.orEmpty()
            .map { it.jsonObject.string("name") }
        return InstallPost(site, data.string("name"), authors, needs, choices)
    }

    private fun selection(
        kind: String, number: Int, name: String, size: Long, updated: Long, md5: String? = null,
    ): InstallFile {
        require(name.isNotBlank() && name != "." && name != ".." && name.none { it == '/' || it == '\\' || it.isISOControl() })
        require(size in 1..(Long.MAX_VALUE - (512L shl 20)) / 2)
        val origin = buildJsonObject {
            put("site", if (file == null) "divamodarchive" else "gamebanana")
            put("type", kind)
            put("id", id)
            put(if (file == null) "index" else "file", number)
            put("filename", name)
            put("updated", updated)
        }
        return InstallFile(buildJsonObject {
            put("origin", origin)
            put("bytes", size)
            md5?.let { put("md5", it) }
        })
    }
}

// 只保存接口确认过的条目。下载地址由文件号或序号重建，网页上的外链不进入任务。
internal class InstallFile(val record: JsonObject) {
    val origin = record.getValue("origin").jsonObject
    val name = origin.string("filename")
    val bytes = record.getValue("bytes").jsonPrimitive.long
    val md5 = record["md5"]?.jsonPrimitive?.content
    val url = if (md5 != null) "https://$BANANA/dl/${origin.string("file")}"
        else "https://$ARCHIVE/api/v1/posts/${origin.string("id")}/download/${origin.string("index")}"

    fun source() = ImportSource(url, name, bytes = bytes, download = record)
}
