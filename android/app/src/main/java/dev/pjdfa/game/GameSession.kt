package dev.pjdfa.game

import java.io.File
import java.io.IOException
import java.nio.file.Files
import java.nio.file.StandardCopyOption.ATOMIC_MOVE
import java.nio.file.StandardCopyOption.REPLACE_EXISTING

internal enum class GameState { STARTING, MENU, PLAYING, BACKGROUND, CLEAN }
internal enum class GameMode { NORMAL, NO_MODS, TEST }

internal const val SCORES_DB = "records.sqlite3"

// 真实入口验收只认应用内部的固定标记。标记的内容和外部 Intent 都不能指定路径。
internal fun entryTrial(filesDir: File): SessionFiles? {
    if (BuildConfig.DEBUG) {
        val dir = filesDir.resolve("test/entry")
        if (dir.resolve("armed").isFile) return SessionFiles(dir, GameMode.TEST)
    }
    return null
}

// B11 借用已部署的底，M2 另在隔离区从镜像制作。
internal fun SessionFiles?.baseRoot(files: File): File =
    if (BuildConfig.DEBUG && this != null && filesDir.resolve("local-base").isFile) root else files

internal class SessionFiles(val filesDir: File, val mode: GameMode) {
    val root = if (mode == GameMode.TEST) filesDir.resolve("test") else filesDir
    val session = root.resolve("session")
    val save = root.resolve("save")
    val scores = root.resolve(SCORES_DB)
    val playSignal = root.resolve("session.play")
    val environment = mapOf(
        "PJD_DATA" to filesDir.path, "PJD_PLAY_TEST" to if (mode == GameMode.TEST) "1" else "0",
        "DM_SAVE" to save.path, "PJD_RECORDS" to scores.path, "PJD_SESSION" to session.path,
    )

    fun playEnvironment(debug: Boolean, autoplay: String?, delay: String?): Map<String, String> {
        val test = mode == GameMode.TEST
        val scripted = if (test && debug) autoplay else null
        return mapOf(
            "PJD_AUTOPLAY" to (scripted ?: if (test) "judge" else "off"),
            "PJD_DELAY_MS" to if (scripted != null) delay ?: "0" else "0",
        )
    }

    // 两个存档区共用进程名和 log.txt。只在换区时记一次边界，不能被同区下一局推迟。
    private val owner = filesDir.resolve("log-owner")
    private val area = if (mode == GameMode.TEST) "test" else "player"
    private data class LogOwner(val area: String, val since: Long)

    fun claimLog(started: Long) {
        if (logOwner().area != area) owner.replaceText("$area\t$started")
    }

    fun changedAreaAt() = logOwner().takeIf { it.area != area }?.since

    fun currentTestSession(): GameSession? {
        val current = logOwner()
        if (current.area != "test") return null
        return readSession(session)?.takeIf { it.mode == GameMode.TEST && it.started >= current.since }
    }

    private fun logOwner(): LogOwner {
        // 从未启动测试时，只有玩家区会写游戏日志。
        if (!owner.exists()) return LogOwner("player", 0)
        val text = owner.readText()
        val since = text.substringAfter('\t').toLongOrNull() ?: throw IOException("日志归属记录损坏。")
        return LogOwner(text.substringBefore('\t'), since)
    }
}

private fun File.replaceText(text: String) {
    val next = resolveSibling("$name.new")
    next.writeText(text)
    Files.move(next.toPath(), toPath(), ATOMIC_MOVE, REPLACE_EXISTING)
}

internal data class GameSession(val state: GameState, val pid: Int, val started: Long, val mode: GameMode)

internal fun readSession(file: File): GameSession? {
    if (!file.exists()) return null
    val parts = file.readText().removeSuffix("\n").split('\t')
    if (parts.size == 4) {
        val state = GameState.entries.find { it.name.lowercase() == parts[0] }
        val pid = parts[1].toIntOrNull()
        val started = parts[2].toLongOrNull()
        val mode = GameMode.entries.find { it.name.lowercase() == parts[3] }
        if (state != null && pid != null && pid > 0 && started != null && started > 0 && mode != null) {
            return GameSession(state, pid, started, mode)
        }
    }
    throw IOException("会话记录损坏。")
}

// 只有 :game 主线程写。后台仍记住游戏所在阶段，切回来不丢掉“演奏”。
internal class SessionJournal(private val files: SessionFiles, private val pid: Int, private val started: Long) {
    private var phase = GameState.STARTING
    private var stopped = false
    private var published: GameState? = null

    fun start() {
        Files.createDirectories(files.root.toPath())
        files.claimLog(started)
        publish()
    }

    fun saveCommitted() {
        if (phase == GameState.STARTING) menu()
    }

    fun menu() {
        phase = GameState.MENU
        publish()
    }

    fun playing() {
        phase = GameState.PLAYING
        publish()
    }

    fun background() {
        stopped = true
        publish()
    }

    fun foreground() {
        stopped = false
        publish()
    }

    fun destroy(finishing: Boolean) {
        if (finishing) {
            phase = GameState.CLEAN
            publish()
        }
    }

    private fun publish() {
        val state = if (stopped && phase in listOf(GameState.MENU, GameState.PLAYING)) GameState.BACKGROUND else phase
        if (state == published) return
        files.session.replaceText("${state.name.lowercase()}\t$pid\t$started\t${files.mode.name.lowercase()}\n")
        published = state
    }
}
