package dev.pjdfa.game.manager

import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.net.Uri
import android.widget.EditText
import android.widget.Toast
import dev.pjdfa.game.AutoPlaySetting
import dev.pjdfa.game.BuildConfig
import dev.pjdfa.game.Entry
import dev.pjdfa.game.lastRefreshReason
import dev.pjdfa.game.LowLatencySetting
import dev.pjdfa.game.Manage
import dev.pjdfa.game.R
import dev.pjdfa.game.SaveArchive
import java.io.IOException

internal class ManagerPage(
    private val context: Activity,
    private val enter: (Entry) -> Unit,
    private val transfer: ((SaveArchive) -> String) -> Unit,
    private val trial: Boolean,
    private val appLibrary: LibrarySession,
    private val downloads: DownloadStore,
    private val setup: () -> Unit,
) {
    companion object {
        private const val EXPORT = 1
        private const val IMPORT = 2
        const val PACKS = 3
        const val FOLDER = 4
    }

    private var screen: LibraryScreen? = null
    private var dialog: AlertDialog? = null
    private var canBypass = true
    private var offeredResume = false

    fun show(page: Manage, playing: Boolean, notice: String?, restoring: Boolean) {
        detach()
        canBypass = page.canBypass
        if (notice != null) appLibrary.saved(notice)
        // 新的启动失败先展示处理办法，转屏则保留正在读的内容。
        if (page.reason != null && !restoring) appLibrary.cursor.launchProblem()
        screen = LibraryScreen(context, appLibrary, page, playing, enter, { tools(playing) }, ::pickMod)
            .also { it.show() }
        val refresh = appLibrary.changed
        appLibrary.changed = {
            refresh?.invoke()
            if (appLibrary.canImport && appLibrary.cursor.confirm != null) {
                dialog?.dismiss()
                confirmation(appLibrary.cursor.confirm!!)
            } else showInstall()
        }
        appLibrary.cursor.confirm?.let { confirmation(it) } ?: showInstall()
    }

    fun remember() = screen?.remember()
    fun back() = screen?.back() == true

    fun detach() {
        dialog?.dismiss()
        dialog = null
        if (screen != null) appLibrary.changed = null
        screen?.detach()
        screen = null
    }

    private fun tools(playing: Boolean) = with(context) {
        val box = column()
        box.pad(20, 10)
        fun choice(label: Int, enabled: Boolean = true, click: () -> Unit) {
            box.place(action(label, enabled = enabled) { dialog?.dismiss(); click() }, top = 8)
        }
        if (!playing && canBypass) choice(R.string.manager_without, !appLibrary.busy) { enter(Entry.WITHOUT_MODS) }
        if (!trial) {
            box.place(AutoPlaySetting(this).view().apply {
                setTextColor(PAPER)
                minimumHeight = dp(52)
            }, top = 6)
            box.place(LowLatencySetting(this).view().apply {
                setTextColor(PAPER)
                minimumHeight = dp(52)
            }, top = 6)
            box.place(words(getString(R.string.manager_low_latency_cost), 13, SOFT))
            lastRefreshReason()?.let { box.place(words(it, 15, SOFT), top = 10) }
        }
        val available = !trial && !playing && !appLibrary.busy
        if (!trial) {
            if (playing) box.place(words(getString(R.string.setup_disabled), 15, SOFT), top = 10)
            choice(R.string.setup_add, available, setup)
            val keys = filesDir.resolve("keys/prod.keys")
            choice(R.string.setup_remove, available && keys.isFile) {
                dialog = AlertDialog.Builder(this).setTitle(R.string.setup_remove)
                    .setMessage("只删除应用保存的密钥。已装的游戏文件和原来的 prod.keys 都会保留。")
                    .setNegativeButton(R.string.manager_cancel, null)
                    .setPositiveButton(R.string.setup_remove) { _, _ ->
                        val text = if (keys.delete()) "已删除密钥" else "删除密钥失败"
                        Toast.makeText(this, text, Toast.LENGTH_SHORT).show()
                    }.show()
            }
        }
        box.place(words(getString(if (playing) R.string.save_disabled else R.string.save_heading), 15, SOFT), top = 10)
        choice(R.string.save_export, available) { choose(EXPORT) }
        choice(R.string.save_import, available) { choose(IMPORT) }
        choice(R.string.save_restore, available) {
            confirmReplacement(R.string.save_confirm_restore) {
                transfer { it.restoreLatest(); getString(R.string.save_restored) }
            }
        }
        box.place(words(getString(R.string.manager_app_version, BuildConfig.VERSION_NAME), 15, SOFT), top = 18)
        box.place(words(getString(R.string.manager_game_version, getString(R.string.game_version)), 15, SOFT), top = 6)
        choice(R.string.manager_licenses) {
            dialog = AlertDialog.Builder(this).setTitle(R.string.manager_licenses)
                .setMessage(resources.openRawResource(R.raw.licenses).bufferedReader().use { it.readText() })
                .setPositiveButton(R.string.manager_close, null).show()
        }
        dialog = AlertDialog.Builder(this).setTitle(R.string.manager_tools)
            .setView(scroller(box)).setNegativeButton(R.string.manager_close, null).show()
    }

    fun busy() {
        detach()
        val column = context.column().apply {
            pad(20, 20)
            place(context.words(context.getString(R.string.save_processing), 23, bold = true))
        }
        context.present(context.scroller(column))
    }

    fun confirm(sources: List<ImportSource>) {
        screen?.remember()
        appLibrary.cursor.launchProblem()
        appLibrary.cursor.install = null
        appLibrary.cursor.confirm = sources
    }

    fun install(raw: String) {
        if (appLibrary.busy && !appLibrary.preparing) {
            Toast.makeText(context, R.string.manager_busy, Toast.LENGTH_LONG).show()
            return
        }
        screen?.remember()
        offeredResume = false
        if (!downloads.hasPending()) appLibrary.lookup(raw)
        else Toast.makeText(context, "请先继续或取消上次的下载", Toast.LENGTH_LONG).show()
    }

    private fun showInstall() {
        val cursor = appLibrary.cursor
        if (appLibrary.status is ActivityStatus.Importing) offeredResume = false
        if (cursor.install == null && !offeredResume && appLibrary.canImport && downloads.hasPending()) {
            downloads.pending()?.let { file ->
                offeredResume = true
                cursor.install = InstallPrompt("上次下载没有完成，可以从断点继续。", resume = file)
            }
        }
        val prompt = cursor.install ?: return
        dialog?.dismiss()
        dialog = context.installDialog(prompt, appLibrary, downloads)
    }

    @Suppress("DEPRECATION")
    private fun pickMod() = with(context) {
        val choices = arrayOf(getString(R.string.manager_pick_packs), getString(R.string.manager_pick_folder),
            if (downloads.hasPending()) "继续下载" else "粘贴链接")
        dialog = AlertDialog.Builder(this).setTitle(R.string.manager_import)
            .setItems(choices) { _, index ->
                if (index == 0) {
                    val files = Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                        .setType("*/*").putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true)
                    startActivityForResult(files, PACKS)
                } else if (index == 1) startActivityForResult(Intent(Intent.ACTION_OPEN_DOCUMENT_TREE), FOLDER)
                else if (downloads.hasPending()) {
                    offeredResume = false
                    showInstall()
                } else {
                    val input = EditText(this).apply { hint = "divamodmanager:" }
                    dialog = AlertDialog.Builder(this).setTitle("粘贴链接").setView(input)
                        .setMessage("打开后会向网站请求一次帖子信息。")
                        .setPositiveButton("打开") { _, _ -> install(input.text.toString()); showInstall() }
                        .setNegativeButton(R.string.manager_cancel, null).show()
                }
            }
            .setNegativeButton(R.string.manager_cancel, null).show()
    }

    private fun confirmation(sources: List<ImportSource>) = with(context) {
        val body = column().apply {
            pad(20, 8)
            for (source in sources) place(words(source.name, 16, PAPER, true), top = 8)
            val hint = when {
                sources.isEmpty() -> R.string.manager_no_file
                appLibrary.busy -> R.string.manager_busy
                !appLibrary.canImport -> R.string.manager_unavailable
                else -> R.string.manager_confirm_hint
            }
            place(words(getString(hint), 14, SOFT), top = 16)
        }
        val builder = AlertDialog.Builder(this).setTitle(R.string.manager_share)
            .setView(scroller(body))
            .setOnCancelListener { appLibrary.cursor.confirm = null }
            .setNegativeButton(R.string.manager_cancel) { _, _ -> appLibrary.cursor.confirm = null }
        if (appLibrary.canImport && sources.isNotEmpty()) {
            builder.setPositiveButton(R.string.manager_import) { _, _ ->
                appLibrary.cursor.confirm = null
                appLibrary.startImport(sources)
            }
        }
        dialog = builder.show()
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
