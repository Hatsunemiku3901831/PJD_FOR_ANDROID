package dev.pjdfa.game.manager

import android.app.Activity
import android.content.Intent
import android.content.res.ColorStateList
import android.widget.LinearLayout
import android.widget.ProgressBar
import dev.pjdfa.game.R
import dev.pjdfa.game.work.WorkProgress
import kotlinx.serialization.json.*

// 选取和应答只在主进程内存里。转屏时换掉页面回调，不重新提交正在做的事。
internal class SetupSession(
    private val api: LibraryApi, val fromManager: Boolean = false, val upgrade: Boolean = false,
) {
    var render: (() -> Unit)? = null
    var report: ((WorkProgress) -> Unit)? = null
    var sources = emptyList<ImportSource>()
        private set
    var list: JsonObject? = null
        private set
    var result: JsonObject? = null
        private set
    var error: String? = null
        private set
    var progress: WorkProgress? = null
        private set
    var operation: String? = null
        private set
    private var stop: (() -> Unit)? = null

    val busy get() = operation != null
    val images get() = list?.array("images").orEmpty().map { it.jsonObject }
    private val installed get() = images.any { it.string("id") == "romfs" && it.string("state") == "installed" }
    val canImport get() = images.any { it.string("state") == "ready" } || installed
    val canPlay get() = result != null && (upgrade || installed ||
        result!!.array("written").any { it.jsonPrimitive.content == "romfs" })

    init {
        if (upgrade) start()
    }

    fun detach() {
        render = null
        report = null
    }

    fun selected(code: Int, files: List<ImportSource>, saved: Boolean) {
        if (files.isEmpty()) {
            error = "没有读到所选文件，请重新选择。"
            render?.invoke()
            return
        }
        result = null
        list = null
        error = null
        if (code == SetupPage.KEYS) {
            submit("game-keys", buildJsonObject { put("uri", files.first().uri) })
        } else {
            sources = files
            if (saved) scan() else render?.invoke()
        }
    }

    fun scan() = submit("game-scan", request())
    fun start() = submit("game-import", request())
    fun cancel() { stop?.invoke() }

    private fun request() = buildJsonObject {
        putJsonArray("sources") {
            for (source in sources) addJsonObject {
                put("name", source.name)
                put("uri", source.uri)
            }
        }
    }

    private fun submit(name: String, request: JsonObject) {
        operation = name
        progress = null
        error = null
        render?.invoke()
        stop = api.call(name, request, {
            progress = it
            report?.invoke(it)
        }) { response ->
            stop = null
            operation = null
            error = response["error"]?.jsonObject?.string("message")
            if (error == null) {
                val ok = response.getValue("ok").jsonObject
                when (name) {
                    "game-keys" -> return@call scan()
                    "game-scan" -> list = ok
                    "game-import" -> result = ok
                }
            }
            render?.invoke()
        }
    }
}

internal class SetupPage(
    private val context: Activity, private val session: SetupSession, private val play: () -> Unit,
) {
    companion object {
        const val GAMES = 6
        const val KEYS = 7
    }

    @Suppress("DEPRECATION")
    private fun pick(code: Int) {
        val picker = Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
            .setType("*/*").putExtra(Intent.EXTRA_ALLOW_MULTIPLE, code == GAMES)
        context.startActivityForResult(picker, code)
    }

    fun show(): Unit = with(context) {
        session.render = ::show
        session.report = null
        val page = column().apply { pad(20, 16); keepScreenOn = session.busy }
        page.place(words(getString(R.string.setup_title), 24, PAPER, true))
        val body = column()
        page.place(scroller(body), height = 0, weight = 1f, top = 12)
        session.error?.let { body.place(words(it, 16, PINK), top = 8) }
        val result = session.result
        val list = session.list
        when {
            session.busy -> running(body, page)
            result != null -> {
                val title = if (session.canPlay) "游戏已准备好" else "本体还没装好，请补选本体和更新。"
                body.place(words(title, 18, MINT, true), top = 8)
                for (item in result.array("failed")) {
                    val failed = item.jsonObject
                    body.place(words(failed.string("id"), 16, PAPER, true), top = 14)
                    note(body, failed)
                }
                if (session.canPlay) page.place(action(R.string.manager_start, MINT, INK, click = play), top = 12)
                if (!session.upgrade) page.place(action(R.string.setup_add) { pick(GAMES) }, top = 8)
            }
            session.upgrade -> page.place(action(R.string.manager_retry, MINT, INK) { session.start() }, top = 8)
            list != null -> {
                checklist(body, list)
                page.place(action(R.string.setup_begin, MINT, INK, session.canImport) { session.start() }, top = 12)
                page.place(row().apply {
                    place(action(R.string.setup_files) { pick(GAMES) }, 0, weight = 1f)
                    place(action(R.string.setup_keys) { pick(KEYS) }, 0, weight = 1f, left = 8)
                }, top = 8)
            }
            session.sources.isNotEmpty() -> {
                body.place(words(getString(R.string.setup_key_hint), 16, SOFT))
                for (source in session.sources) body.place(words(source.name, 16, PAPER, true), top = 12)
                page.place(action(R.string.setup_keys, MINT, INK) { pick(KEYS) }, top = 12)
                if (session.error != null) page.place(action(R.string.setup_check) { session.scan() }, top = 8)
                page.place(action(R.string.setup_files) { pick(GAMES) }, top = 8)
            }
            else -> {
                body.place(words(getString(R.string.setup_sources, getString(R.string.game_version)), 16), top = 8)
                body.place(words(getString(R.string.setup_requirements), 15, SOFT), top = 16)
                page.place(action(R.string.setup_files, MINT, INK) { pick(GAMES) }, top = 12)
            }
        }
        present(page)
    }

    private fun running(body: LinearLayout, page: LinearLayout) = with(context) {
        val title = when (session.operation) {
            "game-keys" -> "正在读取密钥"
            "game-scan" -> "正在核对文件"
            else -> if (session.upgrade) "正在更新启动文件" else "正在导入游戏"
        }
        body.place(words(title, 18, MINT, true), top = 8)
        val status = words("请停在这一页、插上电。", 15, SOFT)
        val bar = ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal).apply {
            progressTintList = ColorStateList.valueOf(MINT)
            isIndeterminate = true
        }
        body.place(bar, top = 16)
        body.place(status, top = 8)
        session.report = { event ->
            bar.isIndeterminate = event.total <= 0
            if (event.total > 0) bar.progress = (bar.max * event.done.toDouble() / event.total).toInt()
            val amount = if (event.total > 0) "  ${bar.progress}%" else ""
            status.text = "${event.stage}$amount　已写入 ${sizeOf(event.written)}"
        }
        session.progress?.let { session.report?.invoke(it) }
        page.place(action(R.string.manager_cancel) { session.cancel() }, top = 12)
    }

    private fun checklist(body: LinearLayout, list: JsonObject) = with(context) {
        val keys = when (list.string("keys")) {
            "fine" -> "密钥已就绪"
            "missing" -> "缺少密钥 " + list.array("missingKeys").joinToString("、") { it.jsonPrimitive.content }
            "none" -> "未选择密钥"
            else -> "密钥无法打开所选文件，请重新选择。"
        }
        body.place(words(keys, 15, SOFT))
        for (item in list.array("refused")) {
            val refused = item.jsonObject
            body.place(words(refused.string("source"), 16, PINK, true), top = 14)
            note(body, refused)
        }
        for (image in session.images) {
            val (state, color) = when (image.string("state")) {
                "ready" -> "可导入" to MINT
                "installed" -> "已装" to LILAC
                "missing" -> "没找到" to SOFT
                else -> "不能用" to PINK
            }
            val id = image.string("id")
            val prefix = if (id == "romfs") "" else "DLC $id　"
            body.place(words(prefix + image.string("title"), 16, PAPER, true), top = 14)
            body.place(words("$state　${sizeOf(image.getValue("bytes").jsonPrimitive.long)}", 14, color), top = 4)
            note(body, image)
        }
    }

    private fun note(body: LinearLayout, row: JsonObject) {
        val sentences = row["note"] as? JsonArray ?: return
        body.place(context.words(sentences.joinToString("\n") { it.jsonPrimitive.content }, 14, GOLD), top = 4)
    }
}
