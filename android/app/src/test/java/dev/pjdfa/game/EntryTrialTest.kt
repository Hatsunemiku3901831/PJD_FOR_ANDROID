package dev.pjdfa.game

import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class EntryTrialTest {
    @get:Rule val home = TemporaryFolder()

    @Test fun onlyTheDebugBuildRecognizesTheFixedMarker() {
        val files = home.root
        assertNull(entryTrial(files))
        val dir = home.newFolder("test", "entry")
        val marker = dir.resolve("armed")
        marker.writeText("../../player")
        val trial = entryTrial(files)
        if (BuildConfig.DEBUG) {
            assertEquals(dir.resolve("test"), trial!!.root)
            assertEquals(GameMode.TEST, trial.mode)
            assertEquals(dir.path, trial.environment["PJD_DATA"])
            assertEquals(dir.resolve("test/save").path, trial.environment["DM_SAVE"])
            assertEquals(dir.resolve("test/records.sqlite3").path, trial.environment["PJD_RECORDS"])
            assertEquals(dir.resolve("test/session").path, trial.environment["PJD_SESSION"])
        } else assertNull(trial)
        assertTrue(marker.renameTo(dir.resolve("done")))
        assertNull(entryTrial(files))
    }
}
