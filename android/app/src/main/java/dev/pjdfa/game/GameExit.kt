package dev.pjdfa.game

import android.app.ApplicationExitInfo.*
import java.io.File
import java.io.IOException

internal data class GameExit(
    val process: String, val pid: Int, val timestamp: Long, val reason: Int, val status: Int,
)

internal data class GameFailure(val reason: String, val detail: String? = null) {
    val message get() = if (detail == null) reason else "$reason\n$detail"
}

internal fun gameFailure(
    session: GameSession?, process: String, exits: List<GameExit>, until: Long? = null,
): String? {
    when (session?.state) {
        null, GameState.CLEAN -> return null
        GameState.STARTING -> return "上次没有启动成功。"
        else -> Unit
    }
    val exit = exits.filter {
        it.process == process && it.pid == session.pid && it.timestamp >= session.started &&
            (until == null || it.timestamp < until)
    }.maxByOrNull { it.timestamp }
    if (session.state == GameState.BACKGROUND) {
        val crashed = when (exit?.reason) {
            REASON_EXIT_SELF -> exit.status != 0
            REASON_CRASH, REASON_CRASH_NATIVE, REASON_ANR -> true
            else -> false
        }
        return if (crashed) "上次游戏在后台时崩溃。" else null
    }
    return when (exit?.reason) {
        REASON_EXIT_SELF -> when (exit.status) {
            0 -> null
            142 -> "上次游戏卡死。"
            else -> "上次游戏崩溃。"
        }
        REASON_USER_REQUESTED, REASON_USER_STOPPED -> null
        REASON_CRASH, REASON_CRASH_NATIVE, REASON_INITIALIZATION_FAILURE -> "上次游戏崩溃。"
        REASON_ANR -> "上次游戏卡死。"
        REASON_LOW_MEMORY, REASON_SIGNALED, REASON_EXCESSIVE_RESOURCE_USAGE, REASON_OTHER ->
            "上次游戏被系统结束，可能是内存不够。"
        else -> "上次游戏没有正常结束，查不到原因。"
    }
}

internal fun previousFailure(
    filesDir: File, log: File?, process: String, mode: GameMode = GameMode.NORMAL, exits: (Int) -> List<GameExit>,
): GameFailure? {
    val files = SessionFiles(filesDir, mode)
    val session: GameSession
    val until: Long?
    try {
        session = readSession(files.session) ?: return null
        until = files.changedAreaAt()?.takeIf { it > session.started }
    } catch (_: IOException) {
        return GameFailure("无法读取上次游戏的会话记录。")
    }
    if ((session.mode == GameMode.TEST) != (mode == GameMode.TEST)) {
        return GameFailure("上次游戏的会话记录模式有误。")
    }
    val history = when (session.state) {
        GameState.STARTING, GameState.CLEAN -> emptyList()
        else -> exits(session.pid)
    }
    val reason = gameFailure(session, process, history, until) ?: return null
    val detail = if (until == null) lastGameError(log, session.started) else null
    return GameFailure(reason, detail)
}

// 新一次启动会轮换 log.txt。只取这一局的最后一条故障信息，不把寄存器、堆栈当作原因。
private fun lastGameError(log: File?, started: Long): String? {
    if (log == null || !log.isFile || log.lastModified() < started) return null
    return try {
        log.useLines { lines ->
            lines.lastOrNull { "FATAL" in it || "[RED] watchdog:" in it || "CRASH sig=" in it }
        }
    } catch (_: IOException) {
        null
    }
}
