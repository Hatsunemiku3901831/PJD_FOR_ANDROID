package dev.pjdfa.game.manager

import dev.pjdfa.game.work.WorkProgress
import kotlinx.serialization.json.*

// 调试和 JVM 自制用例共用同一个操作入口。生产源集没有样本或测试开关。
internal fun sampleSession(sample: Sample, later: (Long, () -> Unit) -> Unit): LibrarySession {
    val roots = buildJsonObject { put("mods", "sample/mods"); put("base", "sample/base") }
    val mounted = if (sample == Sample.PLAYING) listOf("1") else emptyList()
    val session = LibrarySession(SampleLibrary(sample, later), roots) { mounted }
    when (sample) {
        Sample.PARTIAL -> session.cursor.open("garden")
        Sample.LONG -> session.cursor.open("summer")
        Sample.APPLYING, Sample.FAILED, Sample.PLAYING -> session.apply()
        else -> Unit
    }
    return session
}

internal class SampleLibrary(
    private val sample: Sample,
    private val later: (Long, () -> Unit) -> Unit,
) : LibraryApi {
    private var packs = sample.packs()
    private val enabled get() = packs.filter { it.enabled }.map { it.id }
    private var applied = when (sample) {
        Sample.PENDING, Sample.APPLYING, Sample.FAILED, Sample.PLAYING, Sample.MOUNT -> enabled.dropLast(1)
        else -> enabled
    }
    private var result = 1

    override fun call(
        operation: String, request: JsonObject, progress: (WorkProgress) -> Unit, reply: (JsonObject) -> Unit,
    ): () -> Unit {
        val ok = when (operation) {
            "device-list" -> preview()
            "device-enable", "device-disable" -> {
                val id = request.string("id")
                packs = packs.map { if (it.id == id) it.copy(enabled = operation == "device-enable") else it }
                buildJsonObject {}
            }
            "device-order" -> {
                val order = request.array("order").map { it.jsonPrimitive.content }
                val current = packs.associateBy { it.id }
                if (order.size != current.size || order.toSet() != current.keys) {
                    reply(error("invalid", "排序要正好包含全部包"))
                    return {}
                }
                packs = order.map(current::getValue)
                buildJsonObject {}
            }
            "device-delete" -> {
                packs = packs.filterNot { it.id == request.string("id") }
                buildJsonObject {}
            }
            "device-apply" -> return apply(request, progress, reply)
            else -> {
                reply(error("invalid", "不支持这项操作"))
                return {}
            }
        }
        reply(buildJsonObject { put("ok", ok) })
        return {}
    }

    private fun apply(request: JsonObject, progress: (WorkProgress) -> Unit, reply: (JsonObject) -> Unit): () -> Unit {
        val selected = enabled
        val mounted = request.array("mounted").map { it.jsonPrimitive.content }
        var cancelled = false
        progress(WorkProgress("正在合并歌曲", 1, 2, 0))
        later(when (sample) {
            Sample.APPLYING -> 30_000L
            Sample.PLAYING, Sample.FAILED -> 150L
            else -> 1_200L
        }) {
            if (!cancelled) {
                if (sample == Sample.FAILED) {
                    reply(error("io", "歌曲表写入失败，已保留上次应用的结果。"))
                } else {
                    applied = selected
                    do { result++ } while (result.toString() in mounted)
                    reply(buildJsonObject {
                        putJsonObject("ok") { put("result", "applied/$result/result.json") }
                    })
                }
            }
        }
        return {
            cancelled = true
            reply(error("cancelled", "已取消应用，保留上次的结果。"))
        }
    }

    private fun preview(): JsonObject {
        val capacity = if (sample == Sample.LIMIT) 3 else 585
        val songs = mutableMapOf<Int, SamplePack>()
        val deferred = mutableMapOf<String, String>()
        var costumes = 0
        val listed = packs.map { pack ->
            var covered = 0
            var waiting = 0
            var rejected = 0
            var winner: String? = null
            val rows = pack.contents.map { part ->
                val first = songs[part.number]
                val id = "${pack.id}-${part.number}"
                buildJsonObject {
                    put("title", part.title)
                    if (part.kind == Layer.SONG) { put("id", id); put("original", part.number) }
                    part.notice?.let { put("notice", it) }
                    when {
                        part.rejected != null -> {
                            put("status", "rejected")
                            put("reason", part.rejected)
                            rejected++
                        }
                        !pack.enabled -> put("status", "off")
                        first != null -> {
                            put("status", "covered")
                            put("winner", first.id)
                            put("reason", "被《${first.name}》盖住，拖到它上面才生效")
                            winner = first.name
                            covered++
                        }
                        part.kind == Layer.SONG && songs.size >= capacity -> {
                            put("status", "deferred")
                            put("reason", "曲号用完了，停用别的包就能放进来")
                            deferred[id] = part.title
                            waiting++
                        }
                        else -> {
                            put("status", "ok")
                            if (part.kind == Layer.SONG) {
                                songs[part.number] = pack
                                put("slot", songs.size)
                            }
                            if (part.kind == Layer.COSTUME) costumes++
                        }
                    }
                }
            }
            val summary = when {
                waiting > 0 -> "$waiting 首等待曲号"
                covered > 0 -> "$covered 首被《$winner》盖住"
                rejected > 0 -> "$rejected 项未收下"
                else -> ""
            }
            pack.report(rows, summary)
        }
        return buildJsonObject {
            put("current", "默认")
            putJsonArray("plans") {
                addJsonObject {
                    put("name", "默认")
                    putJsonArray("order") { packs.forEach { add(it.id) } }
                    putJsonArray("disabled") { packs.filterNot { it.enabled }.forEach { add(it.id) } }
                }
            }
            put("packs", JsonArray(listed))
            put("preparing", sample == Sample.PREPARING)
            put("enabledCount", enabled.size)
            put("pending", enabled != applied)
            put("shortage", deferred.size)
            putJsonArray("deferred") { deferred.keys.forEach { add(it) } }
            if (deferred.isNotEmpty()) {
                put("warning", "还差 ${deferred.size} 个曲号，${deferred.values.joinToString("、") { "《$it》" }} 暂未加入。")
            }
            putJsonObject("remaining") {
                put("songs", capacity - songs.size)
                put("costumes", 393 - costumes)
                put("bytes", 26_199_300_000L)
            }
            put("bootError", if (sample == Sample.MOUNT && result == 1) sample.launch.reason else null)
        }
    }

    private fun SamplePack.report(rows: List<JsonObject>, summary: String) = buildJsonObject {
        put("id", id)
        put("enabled", enabled)
        put("name", name)
        put("author", author)
        put("version", version)
        put("bytes", bytes)
        put("description", description)
        putJsonObject("source") { put("name", if (sample == Sample.LONG) "车站合辑.zip" else "$name.zip") }
        val byType = contents.indices.groupBy { contents[it].kind }
        putJsonArray("labels") { byType.keys.forEach { add(it.name.lowercase()) } }
        for ((type, indices) in byType) {
            val key = when (type) {
                Layer.SONG -> "songs"
                Layer.SCENE -> "scenes"
                Layer.COSTUME -> "costumes"
                Layer.RESOURCE -> "resources"
            }
            put(key, JsonArray(indices.map(rows::get)))
        }
        put("summary", summary)
    }

    private fun error(code: String, message: String) = buildJsonObject {
        putJsonObject("error") { put("code", code); put("message", message) }
    }
}
