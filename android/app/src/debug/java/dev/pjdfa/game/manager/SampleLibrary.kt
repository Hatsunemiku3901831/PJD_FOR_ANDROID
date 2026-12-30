package dev.pjdfa.game.manager

import dev.pjdfa.game.work.WorkProgress
import kotlinx.serialization.json.*

// 调试和 JVM 自制用例共用同一个操作入口。生产源集没有样本或测试开关。
internal fun sampleSession(sample: Sample, later: (Long, () -> Unit) -> Unit): LibrarySession {
    val roots = buildJsonObject { put("mods", "sample/mods"); put("base", "sample/base"); put("media", "sample/media") }
    val mounted = if (sample == Sample.PLAYING) listOf("1") else emptyList()
    val session = LibrarySession(SampleLibrary(sample, later), roots) { mounted }
    when (sample) {
        Sample.PARTIAL -> session.cursor.open("garden")
        Sample.LONG -> session.cursor.open("summer")
        Sample.APPLYING, Sample.FAILED, Sample.PLAYING -> session.apply()
        Sample.IMPORTING, Sample.CANCELLED, Sample.SPACE -> {
            session.startImport(listOf(sampleArchive))
            if (sample == Sample.CANCELLED) session.cancelTask()
        }
        else -> Unit
    }
    return session
}

internal class SampleLibrary(
    private val sample: Sample,
    private val later: (Long, () -> Unit) -> Unit,
) : LibraryApi {
    private var current = "默认"
    private val plans = linkedMapOf(current to sample.packs()).apply {
        if (sample == Sample.SPACE) put("轻量", getValue(current).map { it.copy(enabled = it.id == "wood") })
    }
    private var packs: List<SamplePack>
        get() = plans.getValue(current)
        set(value) { plans[current] = value }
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
                plans.replaceAll { _, rows -> rows.filterNot { it.id == request.string("id") } }
                buildJsonObject {}
            }
            "device-plan-copy", "device-plan-rename", "device-plan-switch", "device-plan-delete" -> {
                val problem = editPlan(operation, request)
                if (problem != null) {
                    reply(error("invalid", problem))
                    return {}
                }
                buildJsonObject {}
            }
            "device-import" -> return importSource(request, progress, reply)
            "device-apply" -> return apply(request, progress, reply)
            else -> {
                reply(error("invalid", "不支持这项操作"))
                return {}
            }
        }
        reply(buildJsonObject { put("ok", ok) })
        return {}
    }

    private fun editPlan(operation: String, request: JsonObject): String? {
        val name = request.string("name")
        if (operation != "device-plan-copy" && name !in plans) return "找不到方案《$name》"
        when (operation) {
            "device-plan-switch" -> current = name
            "device-plan-delete" -> {
                if (plans.size == 1) return "至少保留一套方案"
                plans.remove(name)
                if (name == current) current = plans.keys.first()
            }
            else -> {
                val copy = operation == "device-plan-copy"
                val to = if (copy) name else request.string("to")
                if (to.isBlank()) return "方案名不能为空"
                if (!copy && to == name) return null
                if (to in plans) return "已有同名方案《$to》"
                if (copy) plans[to] = packs
                else {
                    val renamed = plans.mapKeys { if (it.key == name) to else it.key }
                    plans.clear()
                    plans.putAll(renamed)
                }
                if (copy || current == name) current = to
            }
        }
        return null
    }

    private fun importSource(
        request: JsonObject, progress: (WorkProgress) -> Unit, reply: (JsonObject) -> Unit,
    ): () -> Unit {
        if (sample == Sample.SPACE) {
            reply(error("space", "空间不足。需要 2 GiB，可用 1 GiB，还差 1 GiB。要换个方案吗？"))
            return {}
        }
        val source = ImportSource(request.string("source"), request.string("name"),
            request.getValue("folder").jsonPrimitive.boolean)
        var cancelled = false
        progress(WorkProgress("第 2 步 · 检查包内文件", 2, 4, 1_048_576))
        later(if (sample == Sample.IMPORTING) 120_000L else 2_400L) {
            if (cancelled) return@later
            val added = source.samplePacks()
            val ids = packs.map { it.id }.toSet()
            // 落位时才取当前方案，保留导入过程中改过的开关和次序。
            plans.replaceAll { plan, rows ->
                rows + added.filterNot { it.id in ids }.map { it.copy(enabled = plan == current) }
            }
            reply(buildJsonObject {
                putJsonObject("ok") {
                    put("source", source.name)
                    putJsonArray("packs") {
                        added.forEach { pack -> addJsonObject {
                            put("name", pack.name)
                            put("result", if (pack.id in ids) "updated" else "imported")
                        } }
                    }
                }
            })
        }
        return {
            cancelled = true
            reply(error("cancelled", "已取消导入，当前来源没有入库。"))
        }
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
        val capacity = if (sample == Sample.LIMIT) 3 else 1200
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
                            put("reason", "封面图集满了，停用别的包就能放进来")
                            deferred[id] = part.title
                            waiting++
                        }
                        else -> {
                            put("status", "ok")
                            if (part.kind == Layer.SONG) {
                                songs[part.number] = pack
                                put("slot", part.number)
                            }
                            if (part.kind == Layer.COSTUME) costumes++
                        }
                    }
                }
            }
            val summary = when {
                waiting > 0 -> "$waiting 首等待封面位置"
                covered > 0 -> "$covered 首被《$winner》盖住"
                rejected > 0 -> "$rejected 项未收下"
                else -> ""
            }
            pack.report(rows, summary)
        }
        return buildJsonObject {
            put("current", current)
            putJsonArray("plans") {
                for ((name, entries) in plans) addJsonObject {
                    put("name", name)
                    putJsonArray("order") { entries.forEach { add(it.id) } }
                    putJsonArray("disabled") { entries.filterNot { it.enabled }.forEach { add(it.id) } }
                }
            }
            put("packs", JsonArray(listed))
            put("preparing", sample == Sample.PREPARING)
            put("enabledCount", enabled.size)
            put("pending", enabled != applied)
            put("shortage", deferred.size)
            putJsonArray("deferred") { deferred.keys.forEach { add(it) } }
            if (deferred.isNotEmpty()) {
                put("warning", "封面图集还差 ${deferred.size} 个位置，${deferred.values.joinToString("、") { "《$it》" }} 暂未加入。")
            }
            putJsonObject("remaining") {
                put("songs", capacity - songs.size)
                put("costumes", 393 - costumes)
                put("bytes", if (sample == Sample.SPACE) 1L shl 30 else 26_199_300_000L)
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
        putJsonObject("source") { put("name", if (sample == Sample.LONG) "车站合辑.zip" else source) }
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
