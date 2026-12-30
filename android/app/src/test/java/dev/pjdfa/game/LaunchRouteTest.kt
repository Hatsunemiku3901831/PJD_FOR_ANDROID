package dev.pjdfa.game

import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class LaunchRouteTest {
    private val ready = Ready(GameFiles(File("自制")))
    private val ok = LaunchCheck(ready)
    private val first = GameFailure("上次游戏崩溃。", "CRASH sig=6")
    private val crashed = LaunchCheck(ready, first)
    private val mod = LaunchCheck(ready, modError = "无法挂载 MOD 结果。")

    @Test fun resumeDownloadOnColdOpenOnly() {
        for (entry in listOf(Entry.ICON, Entry.RECENTS)) {
            assertEquals(Manage(), route(entry, false, pendingDownload = true))
            assertEquals(Resume, route(entry, true, pendingDownload = true))
        }
        assertEquals(ConfirmImport, route(Entry.SHARE, true, pendingDownload = true))
        assertEquals(Inspect, route(Entry.RETRY, false, pendingDownload = true))
    }

    @Test fun runningGameComesFirstEvenWhenTheFilesHaveChanged() {
        for (check in listOf(null, ok, crashed, mod, LaunchCheck(Unavailable("缺生成物")))) {
            assertEquals(Resume, route(Entry.ICON, true, check))
        }
    }

    @Test fun coldIconAlwaysChecksAndHistoryRestartsFromTheIcon() {
        for (entry in listOf(Entry.ICON, Entry.RECENTS)) {
            assertEquals(Inspect, route(entry, false))
            assertEquals(Start(ready, false), route(entry, false, ok))
            assertEquals(Manage(first.message), route(entry, false, crashed))
            val format = Unavailable("不支持启动清单格式 8")
            assertEquals(Manage(format.reason), route(entry, false, LaunchCheck(format)))
            assertEquals(Setup(true), route(entry, false, LaunchCheck(Unavailable("更新", Missing.UPGRADE))))
            assertEquals(Manage("无法挂载 MOD 结果。", true), route(entry, false, mod))
        }
    }

    @Test fun newIntentSupersedesAutomaticStartButRotationKeepsIt() {
        val pending = LaunchRequest()
        val first = pending.begin()
        assertTrue(pending.current(first))
        for (entry in listOf(Entry.SHARE, Entry.SHORTCUT)) {
            val before = pending.begin()
            pending.arrive(entry)
            assertFalse(pending.current(before))
        }
    }

    @Test fun shortcutGameMenuAndShareNeverStartOrCheckTheGame() {
        for (running in listOf(false, true)) {
            for (check in listOf(null, ok, crashed)) {
                assertEquals(Manage(), route(Entry.SHORTCUT, running, check))
                assertEquals(Manage(), route(Entry.GAME_MENU, running, check))
                assertEquals(ConfirmImport, route(Entry.SHARE, running, check))
            }
        }
    }

    @Test fun repeatedCausePutsWithoutModsFirstRegardlessOfTheLogDetail() {
        assertEquals(Manage(first.message, true), route(Entry.ICON, false,
            crashed.copy(previousReason = "上次游戏崩溃。")))
        assertEquals(Manage(first.message), route(Entry.ICON, false,
            crashed.copy(previousReason = "上次游戏卡死。")))
    }

    @Test fun explicitRetryOnlyBypassesTheOldFailure() {
        assertEquals(Start(ready, false), route(Entry.RETRY, false, crashed))
        assertEquals(Manage("无法挂载 MOD 结果。", true), route(Entry.RETRY, false, mod))
        for (entry in listOf(Entry.RETRY, Entry.WITHOUT_MODS)) {
            assertEquals(Resume, route(entry, true))
            assertEquals(Inspect, route(entry, false))
            assertEquals(Manage("清单损坏"), route(entry, false, LaunchCheck(Unavailable("清单损坏"))))
        }
    }

    @Test fun withoutModsLastsOneLaunchAndWorksWhenNoModsAreInstalled() {
        for (check in listOf(ok, crashed, mod)) {
            assertEquals(Start(ready, true), route(Entry.WITHOUT_MODS, false, check))
        }
        assertEquals(Start(ready, false), route(Entry.ICON, false, ok))
        assertEquals("", ready.environment(debug = true, withoutMods = true)["DM_ROMFS_OVERLAY"])
        assertEquals(null, ready.environment(debug = true)["DM_ROMFS_OVERLAY"])
    }
}
