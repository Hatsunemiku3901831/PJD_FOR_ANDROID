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
internal data class ImportSource(
    val uri: String, val name: String, val folder: Boolean = false, val bytes: Long? = null, val download: JsonObject? = null,
)
internal data class ImportItem(val name: String, val result: String, val reason: String?)

internal fun importReason(message: String): String = when {
    message.startsWith("unsafe relative path ") ->
        "包内路径无效：" + message.removePrefix("unsafe relative path ")
    "加密包" in message && "解压" !in message -> "$message，请先解压，再导入完整文件夹"
    else -> message
}

internal fun spaceMessage(message: String): String {
    val counts = Regex("""需要 (\d+) 字节，可用 (\d+) 字节""").find(message) ?: return message
    val (required, free) = counts.destructured
    val missing = required.toLong() - free.toLong()
    return if (missing > 0) "$message，还差 $missing 字节" else message
}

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
    var install: InstallPrompt? = null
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
    initiallyPreparing: Boolean = false,
    private val mounted: () -> List<String> = { emptyList() },
) {
    val cursor = LibraryCursor()
    var library: Library? = null
        private set
    var status: ActivityStatus? = null
        private set
    var changed: (() -> Unit)? = null
    var preparing = initiallyPreparing
        set(value) {
            field = value
            if (value) {
                listId = 0
                library = null
            }
            changed?.invoke()
        }
    var transferring = false
        set(value) { field = value; changed?.invoke() }
    val applying get() = status is ActivityStatus.Applying
    val busy get() = preparing || transferring || jobId != 0L || editId != 0L
    val canEdit get() = !preparing && !transferring && !editingStructure && library != null
    val canImport get() = !busy && library?.preparing == false
    val canApply get() = canImport && listId == 0L && library?.pending == true
    // 三种应答共用递增序号。换方案使旧列表失效，不能同时让导入完成通知失效。
    private var nextId = 0L
    private var listId = 0L
    private var editId = 0L
    private var editingStructure = false
    private var jobId = 0L
    private var cancelling = false
    private var repair = false
    private var deferredOpen = false
    private var cancel: (() -> Unit)? = null
    var editError: String? = null
        private set

    init { refresh() }

    fun enable(id: String, enabled: Boolean) {
        edit(if (enabled) "device-enable" else "device-disable") { put("id", id) }
    }

    fun move(id: String, target: String) {
        if (id == target || !canEdit) return
        val order = library!!.moving(id, target)
        edit("device-order") { putJsonArray("order") { order.forEach { add(it) } } }
    }

    fun delete(id: String) {
        edit("device-delete", structure = true) { put("id", id) }
    }

    fun copyPlan(name: String) {
        edit("device-plan-copy", structure = true) { put("name", name) }
    }

    fun renamePlan(name: String, to: String) {
        edit("device-plan-rename", structure = true) { put("name", name); put("to", to) }
    }

    fun deletePlan(name: String) {
        edit("device-plan-delete", structure = true) { put("name", name) }
    }

    fun switchPlan(name: String) = edit("device-plan-switch") { put("name", name) }

    // 每个来源一次调用，一个来源里的多份配置交给内核一起处理。
    fun startImport(sources: List<ImportSource>) {
        if (!canImport || sources.isEmpty()) return
        val items = mutableListOf<ImportItem>()
        fun submit(index: Int) {
            val source = sources[index]
            val task = ActivityStatus.Importing(index + 1, sources.size, source.name)
            val request = buildJsonObject {
                roots.forEach { (name, value) -> put(name, value) }
                put("source", source.uri)
                put("name", source.name)
                put("folder", source.folder)
                source.bytes?.let { put("sourceBytes", it) }
                source.download?.let { put("download", it) }
                put("available", library!!.freeBytes)
                put("imported", java.time.Instant.now().toString())
            }
            process("device-import", request, { task.copy(progress = it) }) { result ->
                items += importItems(source, result)
                val last = cancelling || index == sources.lastIndex
                if (last) status = ActivityStatus.Imported(items)
                refresh()
                if (!last) submit(index + 1)
            }
        }
        submit(0)
    }

    private fun importItems(source: ImportSource, result: JsonObject) = buildList {
        result["rejected"]?.jsonPrimitive?.contentOrNull?.let {
            add(ImportItem(source.name, "rejected", importReason(it)))
        }
        for (entry in result.array("packs")) {
            val pack = entry.jsonObject
            add(ImportItem(pack.string("name"), pack.string("result"), pack["reason"]?.jsonPrimitive?.contentOrNull))
        }
    }

    fun apply() {
        if (!canApply) return
        val request = buildJsonObject {
            roots.forEach { (name, value) -> put(name, value) }
            putJsonArray("mounted") { mounted().forEach { add(it) } }
        }
        process("device-apply", request, { ActivityStatus.Applying(it) }) {
            repair = false
            status = ActivityStatus.Applied(it.string("result"))
            refresh()
        }
    }

    private fun process(
        operation: String, request: JsonObject, state: (WorkProgress?) -> ActivityStatus,
        done: (JsonObject) -> Unit,
    ) {
        val id = ++nextId
        jobId = id
        cancelling = false
        editError = null
        update(state(null))
        val stop = api!!.call(operation, request, { progress ->
            if (id == jobId && !cancelling) update(state(progress))
        }) { response ->
            if (id != jobId) return@call
            jobId = 0
            cancel = null
            val error = response.failure()
            when {
                error == null -> done(response.getValue("ok").jsonObject)
                error.code == "crash" || error.code == "interrupted" -> {
                    editId = 0
                    editError = null
                    update(if (operation == "device-import")
                        error.copy(message = "刚才的导入没有做完，已收下的还在") else error)
                    open()
                }
                else -> update(error)
            }
        }
        if (jobId == id) cancel = stop
    }

    // 等待内核确认收尾，拒收后续进度。若当前来源已落盘，保留结果但不再提交下一个。
    fun cancelTask() {
        cancelling = true
        cancel?.invoke()
        cancel = null
    }
    fun dismiss() {
        if (!busy) {
            editError = null
            update(null)
        }
    }
    fun saved(message: String) = update(ActivityStatus.Save(message))

    private fun edit(operation: String, structure: Boolean = false, fill: JsonObjectBuilder.() -> Unit) {
        if (!canEdit || (structure && busy)) return
        val request = buildJsonObject {
            roots.forEach { (name, value) -> put(name, value) }
            fill()
        }
        val id = ++nextId
        editId = id
        listId = 0
        editError = null
        // 删除和方案增删改名走长队列，完成前不能让短队列先改掉同一份方案。
        editingStructure = structure
        if (structure) changed?.invoke()
        api!!.call(operation, request, {}) { response ->
            if (id != editId) return@call
            editId = 0
            editingStructure = false
            val error = response.failure()
            if (error != null) reportFailure(error)
            if (error?.code in listOf("interrupted", "crash")) open() else refresh()
        }
    }

    fun reopenIfIdle(playing: Boolean) {
        if (deferredOpen && !playing && !busy) open()
    }

    // 先让内核收完 publishing，再读列表。保留中断提示，不能自动重做导入。
    fun open() {
        preparing = true
        api!!.call("device-open", roots, {}) { response ->
            preparing = false
            val error = response.failure()
            if (error != null) return@call reportFailure(error)
            val data = response.getValue("ok").jsonObject
            deferredOpen = data.string("state") == "busy"
            repair = data.string("state") == "base"
            if ((status as? ActivityStatus.Failure)?.code == "busy") status = null
            if (status !is ActivityStatus.Failure) {
                val messages = data.array("messages").map { it.jsonPrimitive.content }
                if (messages.isNotEmpty()) reportFailure(ActivityStatus.Failure("open", messages.joinToString("\n")))
            }
            refresh()
        }
    }

    fun refresh() {
        if (preparing || api == null) return
        val id = ++nextId
        listId = id
        api.call("device-list", roots, {}) { response ->
            if (listId != id) return@call
            listId = 0
            val error = response.failure()
            if (error == null) {
                val snapshot = libraryFrom(response.getValue("ok").jsonObject)
                library = if (repair) snapshot.copy(pending = true) else snapshot
                changed?.invoke()
            } else reportFailure(error)
        }
    }

    private fun JsonObject.failure() = this["error"]?.jsonObject?.let {
        val code = it.string("code")
        val message = it.string("message")
        ActivityStatus.Failure(code, if (code == "space") spaceMessage(message) else message)
    }

    private fun reportFailure(error: ActivityStatus.Failure) {
        if (jobId == 0L) update(error)
        else {
            editError = error.message
            changed?.invoke()
        }
    }

    private fun update(value: ActivityStatus?) {
        status = value
        changed?.invoke()
    }
}
