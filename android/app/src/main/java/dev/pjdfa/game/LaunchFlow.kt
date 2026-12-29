package dev.pjdfa.game

import android.content.Context
import android.os.SystemClock.elapsedRealtime
import android.util.Log
import dev.pjdfa.game.manager.DownloadStore

internal data class Decision(val destination: Destination, val running: Boolean)

internal class LaunchFlow(private val context: Context) {
    val trial = entryTrial(context.filesDir)
    val history = GameHistory(context, trial)
    val downloads = DownloadStore(trial?.root ?: context.filesDir)

    fun open(entry: Entry, preparationError: String? = null): Decision {
        val begin = elapsedRealtime()
        val running = history.running()
        val next = route(entry, running, pendingDownload = downloads.hasPending())
        if (next != Inspect) return Decision(next, running)

        history.archive.recover()
        val failure = history.lastFailure()
        val preferences = if (trial == null) context.getSharedPreferences("launch", Context.MODE_PRIVATE) else null
        val record = trial?.filesDir?.resolve("previous-failure")
        val previous = preferences?.getString("previous-failure", null)
            ?: record?.takeIf { it.isFile }?.readText()?.ifEmpty { null }
        val filesAt = elapsedRealtime()
        val mods = if (entry == Entry.WITHOUT_MODS) null else (trial?.root ?: context.filesDir).resolve("mods")
        val empty = if (BuildConfig.DEBUG) trial?.filesDir?.resolve("empty-input")?.takeIf { it.isDirectory } else null
        val game = inspectGame(empty ?: context.getExternalFilesDir(null), full = false,
            filesDir = trial.baseRoot(context.filesDir), mods = mods, allowOld = preparationError != null)
        val checked = if (game is Ready && game.baseMap == null)
            Unavailable("生成清单缺少宽精灵表，请重新生成。") else game
        val destination = route(entry, false, LaunchCheck(checked, failure, previous, preparationError = preparationError))
        // 只在实际发起下一局时记一次。反复打开同一次崩溃的管理页不累计。
        if (destination is Start && previous != failure?.reason) {
            if (record != null) record.writeText(failure?.reason.orEmpty())
            else preferences!!.edit().putString("previous-failure", failure?.reason).commit()
        }
        if (destination is Start) {
            val mounted = (trial?.root ?: context.filesDir).resolve("mounted")
            val layer = destination.game.layer
            if (layer == null) mounted.delete() else mounted.writeText(layer.name)
        }
        val end = elapsedRealtime()
        Log.i("GameLaunch", "entry=$entry destination=${destination.javaClass.simpleName} " +
            "check_ms=${end - begin} history_ms=${filesAt - begin} files_ms=${end - filesAt}")
        return Decision(destination, false)
    }
}
