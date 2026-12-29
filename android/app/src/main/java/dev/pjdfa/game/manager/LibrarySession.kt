package dev.pjdfa.game.manager

import dev.pjdfa.game.work.WorkProgress
import kotlinx.serialization.json.*

// 应答和进度回到主线程，返回值只取消本次请求。库目录和挂载编号由宿主提供。
internal fun interface LibraryApi {
    fun call(
        operation: String, request: JsonObject, progress: (WorkProgress) -> Unit,
        reply: (JsonObject) -> Unit,
    ): () -> Unit
}

internal data class Position(val index: Int = 0, val top: Int = 0)
internal data class ImportSource(val uri: String, val name: String, val folder: Boolean = false)
internal data class ImportItem(val name: String, val result: String, val reason: String?)

internal class LibraryCursor {
    var query = ""
    var searching = false
        private set
    var detail: String? = null
    var list = Position()
    var parts = Position()
    var dashboardScroll = 0
    var summaryScroll = 0
    var expanded = false
    var confirm: List<ImportSource>? = null
    private var beforeSearch = Position()

    fun search(active: Boolean) {
        if (active) beforeSearch = list
        list = if (active) Position() else beforeSearch
        query = ""
        searching = active
    }

    fun launchProblem() {
        open(null)
        search(false)
        list = Position()
        dashboardScroll = 0
    }

    fun open(id: String?) {
        detail = id
        parts = Position()
        summaryScroll = 0
        expanded = false
    }
}

internal sealed interface ActivityStatus {
    data class Applying(val progress: WorkProgress? = null) : ActivityStatus
    data class Importing(
        val number: Int, val total: Int, val name: String, val progress: WorkProgress? = null,
    ) : ActivityStatus
    data class Imported(val items: List<ImportItem>) : ActivityStatus
    data class Failure(val code: String, val message: String) : ActivityStatus
    data class Applied(val result: String) : ActivityStatus
    data class Save(val message: String) : ActivityStatus
}

// 生命周期跟主进程。页面只订阅一份预览和一处任务状态，转屏、重开页面都不提交第二次。
internal class LibrarySession(
    private val api: LibraryApi?,
    private val roots: JsonObject = JsonObject(emptyMap()),
    private val mounted: () -> List<String> = { emptyList() },
) {
    val cursor = LibraryCursor()
    var library: Library? = null
        private set
    var status: ActivityStatus? = null
        private set
    val applying get() = status is ActivityStatus.Applying
    val busy get() = applying || status is ActivityStatus.Importing
    val canImport get() = !busy && library?.preparing == false
    val canApply get() = canImport && library?.pending == true
    var changed: (() -> Unit)? = null
    private var cancel: (() -> Unit)? = null

    init { read() }

    fun enable(id: String, enabled: Boolean) {
        edit(if (enabled) "device-enable" else "device-disable") { put("id", id) }
    }

    fun move(id: String, target: String) {
        if (id == target) return
        val order = library!!.moving(id, target)
        edit("device-order") { putJsonArray("order") { order.forEach { add(it) } } }
    }

    fun delete(id: String) = edit("device-delete") { put("id", id) }

    fun copyPlan(name: String) {
        if (!busy) edit("device-plan-copy") { put("name", name) }
    }

    fun renamePlan(name: String, to: String) {
        if (!busy) edit("device-plan-rename") { put("name", name); put("to", to) }
    }

    fun deletePlan(name: String) {
        if (!busy) edit("device-plan-delete") { put("name", name) }
    }

    fun switchPlan(name: String) = edit("device-plan-switch") { put("name", name) }

    // 每个来源一次调用，一个来源里的多份配置交给内核一起处理。
    fun startImport(sources: List<ImportSource>) {
        if (!canImport || sources.isEmpty()) return
        val items = mutableListOf<ImportItem>()
        fun submit(index: Int) {
            val source = sources[index]
            val task = ActivityStatus.Importing(index + 1, sources.size, source.name)
            update(task)
            val request = buildJsonObject {
                roots.forEach { (name, value) -> put(name, value) }
                put("source", source.uri)
                put("name", source.name)
                put("folder", source.folder)
                put("available", library!!.freeBytes)
                put("imported", java.time.Instant.now().toString())
            }
            cancel = api!!.call("device-import", request, { update(task.copy(progress = it)) }) { response ->
                cancel = null
                answer(response) { result ->
                    items += importItems(source, result)
                    if (index == sources.lastIndex) status = ActivityStatus.Imported(items)
                    read()
                    if (index < sources.lastIndex) submit(index + 1)
                }
            }
        }
        submit(0)
    }

    private fun importItems(source: ImportSource, result: JsonObject) = buildList {
        result["rejected"]?.jsonPrimitive?.contentOrNull?.let {
            add(ImportItem(source.name, "rejected", it))
        }
        for (entry in result.array("packs")) {
            val pack = entry.jsonObject
            add(ImportItem(pack.string("name"), pack.string("result"), pack["reason"]?.jsonPrimitive?.contentOrNull))
        }
    }

    fun apply() {
        if (!canApply) return
        update(ActivityStatus.Applying())
        val request = buildJsonObject {
            roots.forEach { (name, value) -> put(name, value) }
            putJsonArray("mounted") { mounted().forEach { add(it) } }
        }
        cancel = api!!.call("device-apply", request, { update(ActivityStatus.Applying(it)) }) { response ->
            cancel = null
            answer(response) {
                status = ActivityStatus.Applied(it.string("result"))
                read()
            }
        }
    }

    fun cancelTask() = cancel?.invoke()
    fun dismiss() { if (!busy) update(null) }
    fun saved(message: String) = update(ActivityStatus.Save(message))

    private fun edit(operation: String, fill: JsonObjectBuilder.() -> Unit) {
        val request = buildJsonObject {
            roots.forEach { (name, value) -> put(name, value) }
            fill()
        }
        api!!.call(operation, request, {}) { response -> answer(response) { read() } }
    }

    private fun read() {
        api?.call("device-list", roots, {}) { response ->
            answer(response) { data ->
                library = libraryFrom(data)
                changed?.invoke()
            }
        }
    }

    private fun answer(response: JsonObject, done: (JsonObject) -> Unit) {
        val error = response["error"]?.jsonObject
        if (error == null) done(response.getValue("ok").jsonObject)
        else update(ActivityStatus.Failure(error.string("code"), error.string("message")))
    }

    private fun update(value: ActivityStatus?) {
        status = value
        changed?.invoke()
    }
}
