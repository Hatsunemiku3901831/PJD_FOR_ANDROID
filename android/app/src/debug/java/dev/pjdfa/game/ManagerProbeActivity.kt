package dev.pjdfa.game

import android.app.Activity
import android.content.Intent
import android.os.Bundle
import android.widget.Toast
import dev.pjdfa.game.manager.LibraryScreen
import dev.pjdfa.game.manager.LibrarySession
import dev.pjdfa.game.manager.Sample
import dev.pjdfa.game.manager.previewSession

// 受 DUMP 权限保护。独立任务只切换自制数据，不调用启动检查、存档或玩家设置。
class ManagerProbeActivity : Activity() {
    private companion object {
        var scene = Sample.EMPTY
        var session: LibrarySession? = null
    }
    private var screen: LibraryScreen? = null

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        show(intent, state == null)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        show(intent, true)
    }

    private fun show(intent: Intent, newRequest: Boolean) {
        if (intent.getBooleanExtra("finish", false)) {
            finishAndRemoveTask()
            return
        }
        screen?.remember()
        screen?.detach()
        val selected = intent.getStringExtra("scene")
        if (session == null || (newRequest && selected != null)) {
            scene = selected?.let { Sample.valueOf(it.uppercase()) } ?: Sample.EMPTY
            session = previewSession(scene)
        }
        screen = LibraryScreen(this, session!!, scene.launch, scene == Sample.PLAYING,
            { previewOnly() }, ::previewOnly, ::previewOnly).also { it.show() }
    }

    private fun previewOnly() = Toast.makeText(this, R.string.manager_preview, Toast.LENGTH_SHORT).show()

    override fun onStop() {
        screen?.remember()
        super.onStop()
    }

    override fun onDestroy() {
        screen?.detach()
        super.onDestroy()
    }

    @Deprecated("在独立的预览任务内返回")
    override fun onBackPressed() {
        if (screen?.back() != true) finishAndRemoveTask()
    }
}
