package dev.pjdfa.game.manager

import org.junit.Assert.*
import org.junit.Test

class ImportPlanTest {
    private val queue = ArrayDeque<() -> Unit>()
    private fun sample(scene: Sample) = sampleSession(scene) { _, action -> queue.add(action) }
    private val LibrarySession.preview get() = requireNotNull(library)
    private val source = ImportSource("content://fixture/zip", "走廊.zip")
    private val folder = ImportSource("content://fixture/tree/item", "二楼", folder = true)

    @Test fun halfwayKeepsSelectionAndCursorWhileThePageIsClosed() {
        val session = sample(Sample.IMPORTING)
        val task = session.status as ActivityStatus.Importing
        assertEquals(1, task.number)
        assertEquals(1, task.total)
        assertEquals(2L, task.progress!!.done)
        assertEquals(4L, task.progress.total)
        session.enable("summer", false)
        session.move("glass", "summer")
        assertEquals("glass", session.preview.packs.first().id)
        assertFalse(session.preview.packs[1].enabled)
        assertFalse(session.canApply)
        session.dismiss()
        session.apply()
        session.startImport(listOf(source))
        assertEquals(1, queue.size)
        session.cursor.list = Position(2, -16)
        session.changed = null
        assertEquals(task, session.status)
        queue.removeFirst()()
        assertEquals(Position(2, -16), session.cursor.list)
        assertEquals("glass", session.preview.packs.first().id)
        assertFalse(session.preview.packs[1].enabled)
        assertEquals(8, session.preview.packs.size)
        assertTrue(session.canApply)
    }

    @Test fun cancelledNeverPublishesAnIncomingPack() {
        val session = sample(Sample.CANCELLED)
        assertEquals("cancelled", (session.status as ActivityStatus.Failure).code)
        val before = session.preview
        queue.removeFirst()()
        assertEquals(before, session.preview)
        assertEquals(6, before.packs.size)
        assertFalse(before.pending)
        session.startImport(listOf(source, folder))
        session.cancelTask()
        queue.removeFirst()()
        assertEquals(before, session.preview)
        assertTrue(queue.isEmpty())
    }

    @Test fun spaceReportsShortfallAndCanSwitchPlans() {
        val session = sample(Sample.SPACE)
        val failure = session.status as ActivityStatus.Failure
        assertEquals("space", failure.code)
        assertTrue("还差 1 GiB" in failure.message)
        assertEquals(1L shl 30, session.preview.freeBytes)
        assertFalse(session.preview.pending)
        session.switchPlan("轻量")
        assertEquals("轻量", session.preview.current)
        assertEquals(1, session.preview.enabled)
        assertTrue(session.canApply)
    }

    @Test fun copyRenameAndSwitchRestoreTheExactOrderAndSwitches() {
        val session = sample(Sample.COVERED)
        val initial = session.preview.packs
        session.copyPlan("练习")
        assertEquals("练习", session.preview.current)
        assertEquals(initial, session.preview.packs)
        session.move("glass", "summer")
        session.enable("wind", true)
        val edited = session.preview.packs
        assertNotEquals(initial, edited)
        session.renamePlan("练习", "夜场")
        assertEquals(listOf("默认", "夜场"), session.preview.plans)
        assertEquals("夜场", session.preview.current)
        session.switchPlan("默认")
        assertEquals(initial, session.preview.packs)
        session.switchPlan("夜场")
        assertEquals(edited, session.preview.packs)
        session.deletePlan("夜场")
        assertEquals("默认", session.preview.current)
        assertEquals(initial, session.preview.packs)
        session.deletePlan("默认")
        assertEquals("invalid", (session.status as ActivityStatus.Failure).code)
        assertEquals(listOf("默认"), session.preview.plans)
    }

    @Test fun invalidPlanNamesCannotReplaceTheCurrentTask() {
        val session = sample(Sample.IMPORTING)
        session.copyPlan("  ")
        assertEquals(listOf("默认"), session.preview.plans)
        assertTrue(session.status is ActivityStatus.Importing)
        session.cancelTask()
        session.copyPlan(" ")
        assertEquals("方案名不能为空", (session.status as ActivityStatus.Failure).message)
        session.copyPlan("默认")
        assertEquals("invalid", (session.status as ActivityStatus.Failure).code)
        assertEquals(listOf("默认"), session.preview.plans)
    }

    @Test fun completingAfterSwitchAppendsEachConfigurationToTheNewPlanOnly() {
        val session = sample(Sample.EMPTY)
        session.copyPlan("平日")
        session.startImport(listOf(sampleArchive))
        session.switchPlan("默认")
        queue.removeFirst()()
        val imported = (session.status as ActivityStatus.Imported).items
        assertEquals(listOf("河岸灯火", "桥下回声"), imported.map { it.name })
        assertTrue(imported.all { it.result == "imported" })
        assertEquals(2, session.preview.enabled)
        session.switchPlan("平日")
        assertEquals(0, session.preview.enabled)
        session.startImport(listOf(sampleArchive))
        queue.removeFirst()()
        assertEquals(2, session.preview.packs.size)
        assertTrue((session.status as ActivityStatus.Imported).items.all { it.result == "updated" })
        assertEquals(0, session.preview.enabled)
    }

    @Test fun twoSourcesAppendInOrderAndStayDisabledInOtherPlans() {
        val session = sample(Sample.EMPTY)
        session.copyPlan("练习")
        session.startImport(listOf(source, folder))
        queue.removeFirst()()
        val task = session.status as ActivityStatus.Importing
        assertEquals(2, task.number)
        assertEquals(2, task.total)
        assertEquals(folder.name, task.name)
        queue.removeFirst()()
        assertEquals(2, (session.status as ActivityStatus.Imported).items.size)
        val added = session.preview.packs
        assertEquals(listOf("走廊", "二楼"), added.map { it.name })
        assertTrue(added.all { it.enabled })
        session.switchPlan("默认")
        assertEquals(0, session.preview.enabled)
        assertEquals(added.map { it.id }, session.preview.packs.map { it.id })
        session.delete(added.first().id)
        session.switchPlan("练习")
        assertEquals(added.last().id, session.preview.packs.single().id)
    }
}
