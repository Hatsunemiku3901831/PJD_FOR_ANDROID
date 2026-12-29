package dev.pjdfa.game.manager

import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.net.Uri
import android.provider.OpenableColumns
import android.widget.LinearLayout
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

    private var screen: LibraryScreen? = null
    private var dialog: AlertDialog? = null

    fun show(page: Manage, playing: Boolean, notice: String?, restoring: Boolean) {
        detach()
        if (notice != null) appLibrary.saved(notice)
        // 新的启动失败先展示处理办法，转屏则保留正在读的内容。
        if (page.reason != null && !restoring) appLibrary.cursor.launchProblem()
        screen = LibraryScreen(context, appLibrary, page, playing, enter, { tools(playing) }) {
            dialog = AlertDialog.Builder(context).setTitle(R.string.manager_import)
                .setMessage(R.string.manager_wait_import).setPositiveButton(R.string.manager_close, null).show()
        }.also { it.show() }
    }

    fun remember() = screen?.remember()
    fun back() = screen?.back() == true

    fun detach() {
        dialog?.dismiss()
        dialog = null
        screen?.detach()
        screen = null
    }

    private fun tools(playing: Boolean) = with(context) {
        val box = column()
        box.pad(20, 10)
        fun choice(label: Int, enabled: Boolean = true, click: () -> Unit) {
            box.place(action(label, enabled = enabled) { dialog?.dismiss(); click() }, top = 8)
        }
        if (!playing) choice(R.string.manager_without) { enter(Entry.WITHOUT_MODS) }
        box.place(AutoPlaySetting(this).view().apply {
            setTextColor(PAPER)
            minimumHeight = dp(52)
        }, top = 6)
        box.place(words(getString(if (playing) R.string.save_disabled else R.string.save_heading), 15, SOFT), top = 10)
        val available = !playing && !appLibrary.applying
        choice(R.string.save_export, available) { choose(EXPORT) }
        choice(R.string.save_import, available) { choose(IMPORT) }
        choice(R.string.save_restore, available) {
            confirmReplacement(R.string.save_confirm_restore) {
                transfer { it.restoreLatest(); getString(R.string.save_restored) }
            }
        }
        dialog = AlertDialog.Builder(this).setTitle(R.string.manager_tools)
            .setView(scroller(box)).setNegativeButton(R.string.manager_close, null).show()
    }

    fun busy() = content(R.string.save_processing) {}

    fun confirm(names: List<String>) = content(R.string.manager_share) {
        if (names.isEmpty()) place(context.words(context.getString(R.string.manager_no_file), 16))
        else names.forEach { place(context.words(it, 16), top = 8) }
        place(context.words(context.getString(R.string.manager_wait_import), 15, SOFT), top = 16)
        place(context.action(R.string.manager_close) { this@ManagerPage.context.finishAndRemoveTask() }, top = 18)
    }

    private fun content(title: Int, body: LinearLayout.() -> Unit) {
        detach()
        val column = context.column().apply {
            pad(20, 20)
            place(context.words(context.getString(title), 23, bold = true))
            body()
        }
        context.present(context.scroller(column))
    }

    @Suppress("DEPRECATION")
    fun sharedNames(intent: Intent): List<String> {
        val stream = intent.extras?.get(Intent.EXTRA_STREAM)
        val uris = when (stream) {
            is Uri -> listOf(stream)
            is List<*> -> stream.filterIsInstance<Uri>()
            else -> emptyList()
        }
        return uris.map { displayName(it) ?: it.lastPathSegment ?: context.getString(R.string.manager_file) }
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
        if (operation == EXPORT) picker.putExtra(Intent.EXTRA_TITLE, context.getString(R.string.save_title))
        context.startActivityForResult(picker, operation)
    }

    fun document(operation: Int, uri: Uri) {
        val resolver = context.contentResolver
        when (operation) {
            EXPORT -> transfer { archive ->
                val output = resolver.openOutputStream(uri, "wt") ?: throw IOException(context.getString(R.string.save_error_create))
                output.use(archive::exportTo)
                context.getString(R.string.save_exported)
            }
            IMPORT -> confirmReplacement(R.string.save_confirm_import) {
                transfer { archive ->
                    val input = resolver.openInputStream(uri) ?: throw IOException(context.getString(R.string.save_error_read))
                    input.use(archive::importFrom)
                    context.getString(R.string.save_imported)
                }
            }
        }
    }

    private fun confirmReplacement(title: Int, replace: () -> Unit) {
        dialog = AlertDialog.Builder(context)
            .setTitle(title)
            .setMessage(R.string.save_warning)
            .setNegativeButton(R.string.manager_cancel, null)
            .setPositiveButton(R.string.manager_continue) { _, _ -> replace() }
            .show()
    }
}
