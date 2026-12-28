package dev.pjdfa.game

import android.app.ApplicationExitInfo.*
import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class GameSessionTest {
    @get:Rule val work = TemporaryFolder()
    private val home get() = work.root
    private val player get() = SessionFiles(home, GameMode.NORMAL)
    private val process = "dev.pjdfa.game:game"
    private val record = GameSession(GameState.MENU, 24, 1000, GameMode.NORMAL)
    private fun exit(reason: Int, status: Int = 0) = GameExit(process, 24, 1100, reason, status)
    private val unknown = "上次游戏没有正常结束，查不到原因。"
    private val crash = "上次游戏崩溃。"
    private val hang = "上次游戏卡死。"
    private val killed = "上次游戏被系统结束，可能是内存不够。"
    private val backgroundCrash = "上次游戏在后台时崩溃。"
    private val starting = "上次没有启动成功。"

    @Test fun allExitDecisions() {
        // 同一条系统记录分别核对前台、后台。其余三种会话状态不受系统记录影响。
        val cases = listOf(
            Triple(null, unknown, null),
            Triple(exit(REASON_EXIT_SELF, 0), null, null),
            Triple(exit(REASON_USER_REQUESTED), null, null),
            Triple(exit(REASON_USER_STOPPED), null, null),
            Triple(exit(REASON_EXIT_SELF, 1), crash, backgroundCrash),
            Triple(exit(REASON_EXIT_SELF, 9), crash, backgroundCrash),
            Triple(exit(REASON_EXIT_SELF, 134), crash, backgroundCrash),
            Triple(exit(REASON_EXIT_SELF, 139), crash, backgroundCrash),
            Triple(exit(REASON_CRASH), crash, backgroundCrash),
            Triple(exit(REASON_CRASH_NATIVE), crash, backgroundCrash),
            Triple(exit(REASON_INITIALIZATION_FAILURE), crash, null),
            Triple(exit(REASON_ANR), hang, backgroundCrash),
            Triple(exit(REASON_EXIT_SELF, 142), hang, backgroundCrash),
            Triple(exit(REASON_LOW_MEMORY), killed, null),
            Triple(exit(REASON_SIGNALED, 6), killed, null),
            Triple(exit(REASON_SIGNALED, 9), killed, null),
            Triple(exit(REASON_SIGNALED, 11), killed, null),
            Triple(exit(REASON_SIGNALED, 14), killed, null),
            Triple(exit(REASON_EXCESSIVE_RESOURCE_USAGE), killed, null),
            Triple(exit(REASON_OTHER), killed, null),
        )
        for ((entry, foreground, background) in cases) {
            val exits = listOfNotNull(entry)
            fun result(state: GameState) = gameFailure(record.copy(state = state), process, exits)
            assertNull(gameFailure(null, process, exits))
            assertNull(result(GameState.CLEAN))
            assertEquals(starting, result(GameState.STARTING))
            assertEquals(entry.toString(), foreground, result(GameState.MENU))
            assertEquals(entry.toString(), foreground, result(GameState.PLAYING))
            assertEquals(entry.toString(), background, result(GameState.BACKGROUND))
        }
    }

    @Test fun matchesOnlyThisGameProcessAndThisLaunch() {
        val clean = exit(REASON_EXIT_SELF)
        val unrelated = listOf(
            clean.copy(pid = 25), clean.copy(process = "dev.pjdfa.game:work"),
            clean.copy(process = "dev.other:game"), clean.copy(timestamp = 999),
        )
        assertEquals(unknown, gameFailure(record, process, unrelated))
        val died = exit(REASON_LOW_MEMORY).copy(timestamp = record.started)
        assertEquals(killed, gameFailure(record, process, unrelated + died))
        assertNull(gameFailure(record, process, listOf(clean, died)))
        assertEquals(unknown, gameFailure(record.copy(started = 1200), process, listOf(clean, died)))
    }

    @Test fun malformedRecordDoesNotPreventOpeningTheManager() {
        assertNull(previousFailure(home, null, process) { error("无记录不查系统") })
        for (invalid in listOf("", "menu", "menu\t2\t", "unknown\t23\t1000\tnormal",
                "menu\t0\t1000\tnormal", "menu\t23\t0\tnormal", "menu\t23\t1000\ttest")) {
            player.session.writeText(invalid)
            val issue = previousFailure(home, null, process) { error("损坏会话不查系统") }
            assertTrue(issue!!.reason.contains("会话记录"))
        }
    }

    @Test fun lastMatchingLogLineOnlyAndSessionTimePreserved() {
        val journal = SessionJournal(player, 24, 1000)
        journal.start()
        journal.saveCommitted()
        val log = work.newFile("log.txt")
        val crashLine = "[dm] CRASH sig=11"
        val watchdog = "[dm] [RED] watchdog: 20"
        val fatal = "[dm] 1.03s FATAL save"
        fun inspect() = previousFailure(home, log, process) { pid ->
            assertEquals(24, pid)
            listOf(exit(REASON_EXIT_SELF, 139))
        }!!
        for (last in listOf(fatal, watchdog, crashLine)) {
            log.writeText("$fatal\n$watchdog\n$crashLine\n$last\nstack\n")
            assertEquals("$crash\n$last", inspect().message)
        }
        log.writeText("stack\nnothing relevant\n")
        assertEquals(crash, inspect().message)
        log.writeText(crashLine)
        assertTrue(log.setLastModified(500))
        assertEquals(crash, inspect().message)
        assertEquals(crash, previousFailure(home, null, process) { listOf(exit(REASON_CRASH)) }!!.reason)
    }

    @Test fun journalTracksTheFirstSwapAndReturnsToTheSameForegroundState() {
        val journal = SessionJournal(player, 24, 1000)
        fun state(expected: GameState) {
            assertEquals(record.copy(state = expected), readSession(player.session))
            assertEquals(listOf("session"), home.list()!!.toList())
        }
        journal.start()
        journal.background()
        state(GameState.STARTING)
        journal.foreground()
        journal.saveCommitted()
        state(GameState.MENU)
        journal.background()
        state(GameState.BACKGROUND)
        journal.foreground()
        state(GameState.MENU)
        journal.playing()
        journal.saveCommitted()
        state(GameState.PLAYING)
        journal.background()
        state(GameState.BACKGROUND)
        journal.foreground()
        state(GameState.PLAYING)
        journal.menu()
        state(GameState.MENU)
        journal.destroy(finishing = false)
        state(GameState.MENU)
        journal.destroy(finishing = true)
        state(GameState.CLEAN)
        journal.saveCommitted()
        state(GameState.CLEAN)
    }

    @Test fun oppositeOrderingOfFirstCommitAndStop() {
        val journal = SessionJournal(player, 24, 1000)
        journal.start()
        journal.background()
        journal.saveCommitted()
        assertEquals(GameState.BACKGROUND, readSession(player.session)!!.state)
        journal.foreground()
        assertEquals(GameState.MENU, readSession(player.session)!!.state)
        journal.destroy(finishing = true)
        assertNull(previousFailure(home, null, process) { error("正常退出不查系统") })
    }

    @Test fun testModeIsSeparateAndNoModsSharesThePlayersSave() {
        val auto = SessionFiles(home, GameMode.TEST)
        val plain = SessionFiles(home, GameMode.NO_MODS)
        for (paths in listOf(player, plain, auto)) {
            val base = if (paths === auto) home.resolve("test") else home
            assertEquals(base.resolve("save"), paths.save)
            assertEquals(base.resolve("records.sqlite3"), paths.scores)
            assertEquals(base.resolve("session"), paths.session)
            assertEquals(paths.save.path, paths.environment["DM_SAVE"])
            assertEquals(paths.scores.path, paths.environment["PJD_RECORDS"])
            assertEquals(paths.session.path, paths.environment["PJD_SESSION"])
            assertEquals(home.path, paths.environment["PJD_DATA"])
            assertEquals(if (paths === auto) "1" else "0", paths.environment["PJD_PLAY_TEST"])
            assertEquals(base.resolve("session.play"), paths.playSignal)
        }
        val testRun = SessionJournal(auto, 30, 1002)
        testRun.start()
        assertFalse(player.session.exists())
        assertNull(previousFailure(home, null, process) { error("不看测试模式会话") })
        SessionJournal(plain, 24, 1000).start()
        val original = player.session.readText()
        testRun.saveCommitted()
        testRun.destroy(finishing = true)
        assertEquals(original, player.session.readText())
        assertEquals(GameMode.NO_MODS, readSession(player.session)!!.mode)
        assertEquals(GameMode.TEST, readSession(auto.session)!!.mode)
        assertEquals(starting, previousFailure(home, null, process) { emptyList() }!!.reason)
    }

    @Test fun automatedInputRequiresDebugAndTestArea() {
        val auto = SessionFiles(home, GameMode.TEST)
        val disabled = mapOf("PJD_AUTOPLAY" to "off", "PJD_DELAY_MS" to "0")
        val enabled = mapOf("PJD_AUTOPLAY" to "judge", "PJD_DELAY_MS" to "0")
        for (mode in listOf(GameMode.NORMAL, GameMode.NO_MODS)) {
            val files = SessionFiles(home, mode)
            assertEquals(disabled, files.playEnvironment(true, "input", "60"))
            assertEquals(disabled, files.playEnvironment(false, "judge", "0"))
        }
        assertEquals(enabled, auto.playEnvironment(false, "input", "60"))
        assertEquals(enabled, auto.playEnvironment(true, null, null))
        assertEquals(disabled, auto.playEnvironment(true, "off", "0"))
        assertEquals(mapOf("PJD_AUTOPLAY" to "input", "PJD_DELAY_MS" to "60"),
            auto.playEnvironment(true, "input", "60"))
    }

    @Test fun diagnosticForTestModeNeverUsesPlayerRecordOrViceVersa() {
        val auto = SessionFiles(home, GameMode.TEST)
        val simulated = SessionJournal(auto, 30, 2000)
        simulated.start()
        simulated.saveCommitted()
        val playerRun = SessionJournal(player, 24, 1000)
        playerRun.start()
        playerRun.saveCommitted()
        val mixed = listOf(exit(REASON_SIGNALED, 9), exit(REASON_EXIT_SELF, 139).copy(pid = 30, timestamp = 2500))
        fun previous(mode: GameMode) = previousFailure(home, null, process, mode) { pid ->
            assertEquals(if (mode == GameMode.TEST) 30 else 24, pid)
            mixed
        }?.reason
        assertEquals(crash, previous(GameMode.TEST))
        assertEquals(killed, previous(GameMode.NORMAL))
        assertEquals(killed, previous(GameMode.NO_MODS))
        auto.session.writeText(player.session.readText())
        assertTrue(previous(GameMode.TEST)!!.contains("会话记录"))
        assertEquals(killed, previous(GameMode.NORMAL))
    }

    @Test fun laterTestRunsCannotTurnAPlayerKillIntoASuccess() {
        SessionJournal(player, 24, 1000).apply { start(); saveCommitted() }
        val original = player.session.readText()
        val auto = SessionFiles(home, GameMode.TEST)
        val later = exit(REASON_EXIT_SELF, 0).copy(timestamp = 2500)
        val death = exit(REASON_LOW_MEMORY)
        fun checkPlayer() {
            assertEquals(killed, previousFailure(home, null, process) { listOf(later, death) }?.reason)
            assertEquals(killed, previousFailure(home, null, process, GameMode.NO_MODS) { listOf(death, later) }?.reason)
            assertEquals(unknown, previousFailure(home, null, process) { listOf(later) }?.reason)
            assertEquals(original, player.session.readText())
        }
        SessionJournal(auto, 24, 2000).apply { start(); saveCommitted() }
        assertNull(previousFailure(home, null, process, GameMode.TEST) { listOf(later, death) })
        checkPlayer()
        SessionJournal(auto, 37, 3000).apply { start(); saveCommitted() }
        checkPlayer()
    }

    @Test fun missingPlayerExitRemainsUnknownWhenOnlyTestSuccessIsRetained() {
        SessionJournal(player, 24, 1000).apply { start(); saveCommitted() }
        SessionJournal(SessionFiles(home, GameMode.TEST), 24, 2000).apply { start(); saveCommitted() }
        val later = exit(REASON_EXIT_SELF, 0).copy(timestamp = 2500)
        assertEquals(GameFailure(unknown), previousFailure(home, null, process) { listOf(later) })
    }

    @Test fun debugControlsCannotMistakeAPidReusedByThePlayerForALiveTest() {
        val auto = SessionFiles(home, GameMode.TEST)
        val first = SessionJournal(auto, 24, 1000)
        first.start()
        first.saveCommitted()
        val original = auto.session.readText()
        assertEquals(1000L, auto.currentTestSession()?.started)
        SessionJournal(player, 24, 2000).start()
        assertEquals(original, auto.session.readText())
        assertNull(auto.currentTestSession())
        SessionJournal(auto, 24, 3000).apply { start(); saveCommitted(); background() }
        assertEquals(GameState.BACKGROUND, auto.currentTestSession()?.state)
        SessionJournal(SessionFiles(home, GameMode.NO_MODS), 24, 4000).start()
        assertNull(auto.currentTestSession())
    }

    @Test fun testCrashLogIsNeverAttachedToEarlierPlayerExit() {
        SessionJournal(player, 24, 1000).apply { start(); saveCommitted() }
        val log = work.newFile("log.txt")
        log.writeText("[dm] CRASH sig=11")
        val auto = SessionFiles(home, GameMode.TEST)
        SessionJournal(auto, 30, 2000).apply { start(); saveCommitted() }
        log.writeText("[dm] CRASH sig=6")
        val mixed = listOf(exit(REASON_CRASH), exit(REASON_EXIT_SELF, 134).copy(pid = 30, timestamp = 2500))
        assertEquals(GameFailure(crash), previousFailure(home, log, process) { mixed })
        assertEquals(GameFailure(crash, "[dm] CRASH sig=6"),
            previousFailure(home, log, process, GameMode.TEST) { mixed })
        assertEquals(GameFailure(unknown), previousFailure(home, log, process) { emptyList() })
    }

    @Test fun playerAndTestSwitchesAlsoSeparateStartupAndMissingExitRecords() {
        val auto = SessionFiles(home, GameMode.TEST)
        SessionJournal(player, 24, 1000).start()
        SessionJournal(auto, 24, 2000).apply { start(); saveCommitted() }
        val log = work.newFile("log.txt")
        log.writeText("[dm] FATAL test")
        assertEquals(GameFailure(starting), previousFailure(home, log, process) { error("启动失败不查系统") })
        SessionJournal(SessionFiles(home, GameMode.NO_MODS), 24, 3000).apply { start(); saveCommitted() }
        log.writeText("[dm] FATAL player")
        val later = exit(REASON_CRASH).copy(timestamp = 3000)
        assertEquals(GameFailure(unknown), previousFailure(home, log, process, GameMode.TEST) { listOf(later) })
        assertEquals(GameFailure(crash, "[dm] FATAL player"), previousFailure(home, log, process) { listOf(later) })
    }

    @Test fun interruptedWriteAndReplacementLaunchCannotReuseLastExit() {
        val first = SessionJournal(player, 24, 1000)
        first.start()
        first.saveCommitted()
        val tmp = home.resolve("session.new")
        tmp.writeText("clean\t24")
        val stale = exit(REASON_EXIT_SELF, 139)
        assertEquals(crash, previousFailure(home, null, process) { listOf(stale) }!!.reason)
        // 覆盖安装保留内部目录。即便进程号被复用，同号旧记录也不能判成本次崩溃或正常。
        val second = SessionJournal(player, 24, 1200)
        second.start()
        assertFalse(tmp.exists())
        assertEquals(starting, previousFailure(home, null, process) { listOf(stale) }!!.reason)
        second.saveCommitted()
        val old = listOf(stale, exit(REASON_USER_REQUESTED).copy(timestamp = 1199))
        assertEquals(unknown, previousFailure(home, null, process) { old }!!.reason)
        val now = exit(REASON_SIGNALED, 9).copy(timestamp = 1201)
        assertEquals(killed, previousFailure(home, null, process) { old + now }!!.reason)
    }
}
