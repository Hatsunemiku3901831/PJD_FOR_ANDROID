package dev.pjdfa.game.manager

import android.app.Activity
import android.app.AlertDialog
import android.os.Handler
import android.os.Looper
import android.widget.RadioButton
import android.widget.RadioGroup
import android.view.View
import dev.pjdfa.game.R
import java.util.concurrent.Executors

internal class InstallPrompt(
    val message: String, val post: InstallPost? = null, val resume: InstallFile? = null,
)

private val requests = Executors.newSingleThreadExecutor()

// 不持有活动。页面旋转沿用原请求，关闭或换链接后丢弃迟到的结果。
internal fun LibrarySession.lookup(raw: String) {
    cursor.launchProblem()
    cursor.confirm = null
    val link = parseInstallLink(raw)
    if (link == null) {
        cursor.install = InstallPrompt(NOT_A_LINK)
        return
    }
    val loading = InstallPrompt("正在向 ${link.site} 请求帖子信息…")
    cursor.install = loading
    requests.execute {
        val prompt = try {
            InstallPrompt("打开链接时已请求一次帖子信息。确认后才下载文件。", post = InstallHttp().read(link))
        } catch (error: DownloadError) {
            InstallPrompt(error.message!!)
        } catch (_: Exception) {
            InstallPrompt("${link.site} $NOT_AVAILABLE")
        }
        Handler(Looper.getMainLooper()).post {
            if (cursor.install === loading) {
                cursor.install = prompt
                changed?.invoke()
            }
        }
    }
}

internal fun Activity.installDialog(
    prompt: InstallPrompt, session: LibrarySession, store: DownloadStore,
): AlertDialog {
    val body = column().apply { pad(20, 8) }
    val post = prompt.post
    val resume = prompt.resume
    val builder = AlertDialog.Builder(this).setTitle("一键安装").setView(scroller(body))
        .setNegativeButton(R.string.manager_cancel) { _, _ -> session.cursor.install = null }
        .setOnCancelListener { session.cursor.install = null }
    body.place(words(prompt.message, 15, SOFT), top = 6)
    if (post == null && resume == null) return builder.show()
    val options = RadioGroup(this)
    if (post != null) {
        body.place(words(post.name, 20, PAPER, true), top = 14)
        body.place(words("${post.site} · ${post.author}", 16, MINT), top = 6)
        if (post.dependencies.isNotEmpty()) {
            val missing = post.dependencies.filter { name ->
                session.library?.packs?.none { it.enabled && it.name.equals(name, true) } == true
            }
            body.place(words("网站列出的前置包　${post.dependencies.joinToString("、")}", 15), top = 12)
            if (missing.isNotEmpty()) body.place(words("未找到同名启用包，请核对　${missing.joinToString("、")}", 15, GOLD), top = 6)
        }
        for (file in post.files) {
            options.addView(RadioButton(this).apply {
                id = View.generateViewId()
                text = "${file.name}　${sizeOf(file.bytes)}"
                setTextColor(PAPER)
                minimumHeight = dp(48)
                isChecked = file == post.selected
            })
        }
        body.place(options, top = 12)
    } else if (resume != null) {
        body.place(words("${resume.name}　${sizeOf(resume.bytes)}", 17, bold = true), top = 12)
        builder.setNeutralButton("取消下载") { _, _ ->
            session.cursor.install = null
            store.discard()
            session.dismiss()
        }
        builder.setNegativeButton("稍后") { _, _ -> session.cursor.install = null }
    }
    if (!session.canImport) {
        body.place(words(getString(if (session.busy) R.string.manager_busy else R.string.manager_unavailable), 14, GOLD), top = 10)
        return builder.show()
    }
    val dialog = builder.setPositiveButton(if (post == null) "继续下载并导入" else "下载并导入") { _, _ ->
        session.cursor.install = null
        session.startImport(listOf((resume ?: post!!.selected!!).source()))
    }.show()
    if (post != null) {
        val button = dialog.getButton(AlertDialog.BUTTON_POSITIVE)
        button.isEnabled = post.selected != null
        options.setOnCheckedChangeListener { group, id ->
            post.selected = post.files[group.indexOfChild(group.findViewById(id))]
            button.isEnabled = true
        }
    }
    return dialog
}
