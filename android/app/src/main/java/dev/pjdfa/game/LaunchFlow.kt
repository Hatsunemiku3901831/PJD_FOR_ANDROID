package dev.pjdfa.game

import android.content.Context
import android.os.SystemClock.elapsedRealtime
import android.util.Log

internal data class Decision(val destination: Destination, val running: Boolean)

internal class LaunchFlow(private val context: Context) {
    val trial = entryTrial(context.filesDir)
    val history = GameHistory(context, trial)

    fun open(entry: Entry): Decision {
        val begin = elapsedRealtime()
        val running = history.running()
        val next = route(entry, running)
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
        val game = inspectGame(empty ?: context.getExternalFilesDir(null), full = false, filesDir = context.filesDir, mods = mods)
        val destination = route(entry, false, LaunchCheck(game, failure, previous, (game as? Ready)?.modError))
        // 只在实际发起下一局时记一次。反复打开同一次崩溃的管理页不累计。
        if (destination is Start && previous != failure?.reason) {
            if (record != null) record.writeText(failure?.reason.orEmpty())
            else preferences!!.edit().putString("previous-failure", failure?.reason).commit()
        }
        val end = elapsedRealtime()
        Log.i("GameLaunch", "entry=$entry destination=${destination.javaClass.simpleName} " +
            "check_ms=${end - begin} history_ms=${filesAt - begin} files_ms=${end - filesAt}")
        return Decision(destination, false)
    }
}
