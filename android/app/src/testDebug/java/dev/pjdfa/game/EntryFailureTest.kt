package dev.pjdfa.game

import dev.pjdfa.game.manager.actions
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class EntryFailureTest {
    @get:Rule val home = TemporaryFolder()

    @Test fun failedTestLaunchAndRealActionListKeepTheBaseAndThePlayerFiles() {
        val files = home.root
        SessionJournal(SessionFiles(files, GameMode.TEST), 9, 80).apply { start(); destroy(true) }
        val player = SessionFiles(files, GameMode.NORMAL)
        SessionJournal(player, 10, 100).apply { start(); destroy(true) }
        val originals = listOf("session", "log-owner", "records.sqlite3", "save/sys.dat", "test/session")
            .associateWith { path ->
                val file = files.resolve(path)
                file.parentFile!!.mkdirs()
                if (!file.exists()) file.writeText("自制 $path")
                file.readText()
            }
        val dir = home.newFolder("test", "entry")
        dir.resolve("armed").createNewFile()
        val trial = entryTrial(files)!!
        SessionJournal(trial, 20, 200).start()
        assertNull(previousFailure(files, null, "demo", GameMode.NORMAL) { emptyList() })
        val failure = previousFailure(trial.filesDir, null, "demo", trial.mode) { emptyList() }
        assertEquals("上次没有启动成功。", failure!!.reason)
        val base = files.resolve("base/key/mount/files.map")
        val layer = trial.root.resolve("mods/applied/1")
        val ready = Ready(GameFiles(home.root), baseMap = base, layer = layer)
        val check = LaunchCheck(ready, failure)
        val page = route(Entry.ICON, false, check) as Manage
        val action = page.actions(false).single { it == Entry.WITHOUT_MODS }
        val launch = route(action, false, check) as Start
        val env = launch.game.environment(true, launch.withoutMods)
        assertEquals(base.path, env["DM_ROMFS_OVERLAY"])
        assertFalse("PJD_LAYER" in env)
        assertEquals(layer.path, ready.environment(true)["PJD_LAYER"])
        assertEquals(originals, originals.mapValues { files.resolve(it.key).readText() })
    }
}
