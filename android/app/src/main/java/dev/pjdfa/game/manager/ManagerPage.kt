package dev.pjdfa.game.manager

import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.net.Uri
import android.provider.OpenableColumns
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import dev.pjdfa.game.AutoPlaySetting
import dev.pjdfa.game.Entry
import dev.pjdfa.game.Manage
import dev.pjdfa.game.R
import dev.pjdfa.game.SaveArchive
import java.io.IOException

internal class ManagerPage(
    private val context: Activity,
    private val enter: (Entry) -> Unit,
    private val transfer: ((SaveArchive) -> String) -> Unit,
) {
    private companion object {
        const val EXPORT = 1
        const val IMPORT = 2
    }

    fun show(page: Manage, playing: Boolean, notice: String? = null) = content {
        line(notice ?: page.reason ?: if (playing) "游戏正在运行，返回后继续。" else "游戏尚未启动。")
        if (playing) {
            button("返回游戏") { enter(Entry.ICON) }
        } else {
            val start = if (page.reason == null) "启动游戏" else "再试一次"
            val play = { enter(Entry.RETRY) }
            val without = { enter(Entry.WITHOUT_MODS) }
            if (!page.withoutModsFirst) button(start, action = play)
            button("不带 MOD 启动", action = without)
            if (page.withoutModsFirst) button(start, action = play)
        }
        line("MOD 列表还没做好")
        addView(AutoPlaySetting(context).view())
        line(if (playing) "退出游戏后可管理存档和成绩。" else "存档和成绩")
        button("导出存档", !playing) { choose(EXPORT) }
        button("导入存档", !playing) { choose(IMPORT) }
        button("恢复上一份", !playing) {
            confirmReplacement("恢复上一份存档和成绩？") {
                transfer { it.restoreLatest(); "已恢复上一份存档和成绩。" }
            }
        }
    }

    fun busy() = content { line("正在处理存档和成绩…") }

    fun confirm(names: List<String>) = content {
        line("确认导入 MOD")
        if (names.isEmpty()) line("没有收到可显示的文件。") else names.forEach { line(it) }
        line("导入还没做好，未读取压缩包内容。")
        button("关闭") { this@ManagerPage.context.finishAndRemoveTask() }
    }

    @Suppress("DEPRECATION")
    fun sharedNames(intent: Intent): List<String> {
        val stream = intent.extras?.get(Intent.EXTRA_STREAM)
        val uris = when (stream) {
            is Uri -> listOf(stream)
            is List<*> -> stream.filterIsInstance<Uri>()
            else -> emptyList()
        }
        return uris.map { displayName(it) ?: it.lastPathSegment ?: "未命名压缩包" }
    }

    private fun displayName(uri: Uri): String? {
        if (uri.scheme != "content") return null
        return try {
            context.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)
                ?.use { if (it.moveToFirst()) it.getString(0) else null }
        } catch (_: SecurityException) {
            null
        } catch (_: IllegalArgumentException) {
            null
        }
    }

    @Suppress("DEPRECATION")
    private fun choose(operation: Int) {
        val action = if (operation == EXPORT) Intent.ACTION_CREATE_DOCUMENT else Intent.ACTION_OPEN_DOCUMENT
        val picker = Intent(action).addCategory(Intent.CATEGORY_OPENABLE).setType("application/zip")
        if (operation == EXPORT) picker.putExtra(Intent.EXTRA_TITLE, "存档和成绩.zip")
        context.startActivityForResult(picker, operation)
    }

    fun document(operation: Int, uri: Uri) {
        val resolver = context.contentResolver
        when (operation) {
            EXPORT -> transfer { archive ->
                val output = resolver.openOutputStream(uri, "wt") ?: throw IOException("无法创建备份。")
                output.use(archive::exportTo)
                "已导出存档和成绩。"
            }
            IMPORT -> confirmReplacement("导入所选的存档和成绩？") {
                transfer { archive ->
                    val input = resolver.openInputStream(uri) ?: throw IOException("无法读取所选的文件。")
                    input.use(archive::importFrom)
                    "已导入存档和成绩。"
                }
            }
        }
    }

    private fun confirmReplacement(title: String, replace: () -> Unit) {
        AlertDialog.Builder(context)
            .setTitle(title)
            .setMessage("将替换本机数据。操作前会自动备份当前的存档和成绩，可用「恢复上一份」撤销。")
            .setNegativeButton("取消", null)
            .setPositiveButton("继续") { _, _ -> replace() }
            .show()
    }

    private fun content(body: LinearLayout.() -> Unit) {
        val margin = (20 * context.resources.displayMetrics.density).toInt()
        val column = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(margin, margin, margin, margin)
            addView(TextView(context).apply { textSize = 25f; setText(R.string.mod_manager) })
            body()
        }
        context.setContentView(ScrollView(context).apply { addView(column) })
    }

    private fun LinearLayout.line(label: String) {
        addView(TextView(context).apply {
            text = label
            textSize = 17f
            setPadding(0, paddingTop + (12 * resources.displayMetrics.density).toInt(), 0, paddingBottom)
        })
    }

    private fun LinearLayout.button(label: String, enabled: Boolean = true, action: () -> Unit) {
        addView(Button(context).apply {
            text = label
            isAllCaps = false
            isEnabled = enabled
            setOnClickListener { action() }
        })
    }
}
