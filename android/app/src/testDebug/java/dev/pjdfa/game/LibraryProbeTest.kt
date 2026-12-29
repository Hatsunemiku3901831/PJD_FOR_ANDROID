package dev.pjdfa.game

import kotlinx.serialization.json.*
import java.io.IOException
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class LibraryProbeTest {
    @get:Rule val area = TemporaryFolder()

    @Test fun managerProbeSharesOnlyItsLayerWithScriptedPlay() {
        val files = area.root
        val entry = area.newFolder("test", "entry")
        val play = SessionFiles(files, GameMode.TEST)
        play.root.resolve("probe").writeText("演奏应答")
        val player = area.newFile("mounted")
        player.writeText("7")
        assertThrows(IOException::class.java) { managerRoot(files) }
        entry.resolve("armed").createNewFile()
        assertThrows(IOException::class.java) { managerRoot(files) }
        entry.resolve("local-base").createNewFile()
        val root = managerRoot(files)
        assertEquals(entry.resolve("test"), root)
        root.resolve("probe").mkdirs()
        val game = Ready(GameFiles(files), layer = root.resolve("mods/applied/11"))
        game.recordMount(root)
        assertEquals("11", root.resolve("mounted").readText())
        assertEquals(root.resolve("mods/applied/11").path, game.environment(true)["PJD_LAYER"])
        game.copy(layer = null).recordMount(root)
        assertFalse(root.resolve("mounted").exists())
        assertEquals("7", player.readText())
        assertEquals("演奏应答", play.root.resolve("probe").readText())
        assertEquals(files.resolve("test/save"), play.save)
        assertEquals(files.resolve("test/records.sqlite3"), play.scores)
    }

    @Test fun fixedInboxAndOnlyLibraryOperations() {
        val file = area.newFile("自制.zip")
        val task = probeTask(area.root, """{"operation":"device-import","request":{"source":"自制.zip"}}""")
        assertEquals("device-import", task.operation)
        assertEquals(file.path, task.request.getValue("source").jsonPrimitive.content)
        assertEquals(JsonPrimitive(false), task.request["folder"])
        for (bad in listOf("../玩家", "/data", "a/b", "..", ".")) {
            assertThrows(IllegalArgumentException::class.java) {
                probeTask(area.root, """{"operation":"device-import","request":{"source":"$bad"}}""")
            }
        }
        for (bad in listOf("device-check", "debug-trap", "device-inspect")) {
            assertThrows(IllegalArgumentException::class.java) {
                probeTask(area.root, """{"operation":"$bad","request":{}}""")
            }
        }
        for (bad in listOf("base", "mods", "mounted", "limits", "media", "available", "origin")) {
            assertThrows(IllegalArgumentException::class.java) {
                probeTask(area.root, """{"operation":"device-apply","request":{"$bad":"x"}}""")
            }
        }
    }

    @Test fun orderAndPlansKeepUserArguments() {
        val order = probeTask(area.root, """{"operation":"device-order","request":{"order":["乙","甲"]}}""")
        assertEquals("""{"order":["乙","甲"]}""", order.request.toString())
        val plan = probeTask(area.root, """{"operation":"device-plan-rename","request":{"name":"甲","to":"乙"}}""")
        assertEquals(JsonPrimitive("乙"), plan.request["to"])
    }
}
