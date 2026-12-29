package dev.pjdfa.game.manager

import dev.pjdfa.game.Entry
import dev.pjdfa.game.Manage
import dev.pjdfa.game.work.WorkProgress
import kotlinx.serialization.json.*
import org.junit.Assert.*
import org.junit.Test

class LibraryOrderTest {
    private class Request(
        val operation: String, val advance: (WorkProgress) -> Unit, val reply: (JsonObject) -> Unit,
    ) {
        var stops = 0
        fun ok(data: JsonObject = buildJsonObject {}) = reply(buildJsonObject { put("ok", data) })
        fun fail(code: String) = reply(buildJsonObject {
            putJsonObject("error") { put("code", code); put("message", "模拟错误") }
        })
        fun list(name: String, pending: Boolean = true) = ok(buildJsonObject {
            put("current", name); put("pending", pending); put("preparing", false)
            put("enabledCount", 0); put("shortage", 0)
            putJsonObject("remaining") { put("songs", 20); put("costumes", 3); put("bytes", 256L) }
        })
    }

    private val requests = ArrayDeque<Request>()
    private lateinit var input: JsonObject
    private val api = LibraryApi { operation, data, advance, reply ->
        input = data
        val request = Request(operation, advance, reply)
        requests.add(request)
        return@LibraryApi { request.stops++ }
    }
    private fun next(operation: String) = requests.removeFirst().also { assertEquals(operation, it.operation) }
    private fun opened() = LibrarySession(api).also { next("device-list").list("默认") }
    private val source = ImportSource("content://test/archive", "测试.zip")
    private val progress = WorkProgress("检查", 3, 5, 12)

    @Test fun downloadUsesExistingImportQueueAndOnlyTheConfirmedSelection() {
        val session = opened()
        val file = InstallLink("posts", 826, null).post(archive).files[1]
        session.startImport(listOf(file.source()))
        val first = next("device-import")
        assertEquals(file.record, input["download"])
        assertEquals(file.url, input.string("source"))
        session.startImport(listOf(source))
        assertTrue(requests.isEmpty())
        first.ok()
        next("device-list").list("默认")
        session.startImport(listOf(source))
        next("device-import")
        assertFalse("download" in input)
    }

    @Test fun listIssuedBeforePlanSwitchIsStaleEvenBeforeTheSwitchReplies() {
        val session = opened()
        session.refresh()
        val old = next("device-list")
        session.switchPlan("夜间")
        old.list("过期")
        assertEquals("默认", session.library!!.current)
        next("device-plan-switch").ok()
        val first = next("device-list")
        session.switchPlan("周末")
        next("device-plan-switch").ok()
        next("device-list").list("周末")
        first.list("夜间")
        assertEquals("周末", session.library!!.current)
    }

    @Test fun lateImportProgressCannotReviveCancelledOrReplaceNextOperation() {
        val session = opened()
        session.startImport(listOf(source, source))
        val first = next("device-import")
        session.cancelTask()
        first.advance(progress)
        assertNull((session.status as ActivityStatus.Importing).progress)
        assertTrue(session.busy)
        assertEquals(1, first.stops)
        first.fail("cancelled")
        session.apply()
        val second = next("device-apply")
        second.advance(progress)
        first.advance(progress)
        assertEquals(ActivityStatus.Applying(progress), session.status)
        second.ok(buildJsonObject { put("result", "applied/8/result.json") })
        second.advance(progress)
        assertEquals(ActivityStatus.Applied("applied/8/result.json"), session.status)
        next("device-list").list("默认")
        assertTrue(requests.isEmpty())
    }

    @Test fun importCompletionReloadsWithoutUndoingTheLatestPlan() {
        val session = opened()
        session.startImport(listOf(source))
        val job = next("device-import")
        session.switchPlan("夜间")
        next("device-plan-switch").ok()
        val early = next("device-list")
        job.advance(progress)
        assertTrue(session.busy)
        job.ok()
        next("device-list").list("夜间")
        early.fail("io")
        assertEquals("夜间", session.library!!.current)
        assertTrue(session.status is ActivityStatus.Imported)
    }

    @Test fun repairRemainsAvailableWithoutEditingThePlan() {
        val session = LibrarySession(api, initiallyPreparing = true)
        session.open()
        next("device-open").ok(buildJsonObject { put("state", "base") })
        next("device-list").list("默认", pending = false)
        assertTrue(session.canApply)
        session.apply()
        next("device-apply").ok(buildJsonObject { put("result", "applied/2/result.json") })
        next("device-list").list("默认", pending = false)
        assertFalse(session.canApply)
    }

    @Test fun fastSwitchBackSendsBothRequestsBeforeTheFirstReply() {
        val session = opened()
        session.enable("A", false)
        session.enable("A", true)
        val disable = next("device-disable")
        next("device-enable").ok()
        next("device-list").list("最新")
        disable.ok()
        assertTrue(requests.isEmpty())
        assertEquals("最新", session.library!!.current)
    }

    @Test fun workLossReportsThenReloadsWithoutSubmittingTheSourceAgain() {
        for (code in listOf("crash", "interrupted")) {
            val session = opened()
            session.startImport(listOf(source, source))
            val job = next("device-import")
            session.switchPlan("夜间")
            val edit = next("device-plan-switch")
            job.fail(code)
            val message = ActivityStatus.Failure(code, "刚才的导入没有做完，已收下的还在")
            assertEquals(message, session.status)
            next("device-open").ok(buildJsonObject { put("state", "ready") })
            next("device-list").list("夜间")
            edit.fail("interrupted")
            job.advance(progress)
            assertEquals(message, session.status)
            assertEquals("夜间", session.library!!.current)
            assertFalse(session.busy)
            assertTrue(requests.isEmpty())
        }
    }

    @Test fun interruptedPublicationFinishesOnFirstIdleVisit() {
        val session = opened()
        session.apply()
        next("device-apply").fail("interrupted")
        next("device-open").ok(buildJsonObject { put("state", "busy") })
        next("device-list").fail("busy")
        session.reopenIfIdle(playing = true)
        assertTrue(requests.isEmpty())
        session.reopenIfIdle(playing = false)
        next("device-open").ok(buildJsonObject { put("state", "ready") })
        next("device-list").list("已发布")
        assertEquals("已发布", session.library!!.current)
        session.reopenIfIdle(playing = false)
        assertTrue(requests.isEmpty())
    }

    @Test fun missingBaseAndSaveTransfersBlockOperations() {
        val session = LibrarySession(api, initiallyPreparing = true)
        assertTrue(session.busy)
        session.refresh()
        assertTrue(requests.isEmpty())
        session.preparing = false
        session.refresh()
        next("device-list").list("默认")
        session.transferring = true
        assertTrue(session.busy)
        session.apply()
        session.startImport(listOf(source))
        session.switchPlan("夜间")
        assertTrue(requests.isEmpty())
        session.transferring = false
        assertTrue(session.canApply)
        assertEquals(listOf(Entry.RETRY), Manage("底缺失", canBypass = false).actions(false))
        assertEquals(listOf(Entry.ICON), Manage(canBypass = false).actions(true))
    }

    @Test fun aShortEditCannotOvertakeAnUnfinishedDeletion() {
        val session = opened()
        session.delete("甲")
        val deleting = next("device-delete")
        assertFalse(session.canEdit)
        session.switchPlan("夜间")
        session.enable("甲", true)
        assertTrue(requests.isEmpty())
        deleting.ok()
        next("device-list").list("默认")
        assertTrue(session.canEdit)
        session.startImport(listOf(source))
        assertTrue(session.canEdit)
        next("device-import")
        session.enable("乙", true)
        next("device-enable")
    }

    @Test fun stopAfterTheKernelHasCommittedDoesNotContinueTheBatch() {
        val session = opened()
        session.startImport(listOf(source, source))
        val first = next("device-import")
        session.cancelTask()
        first.ok(buildJsonObject {
            putJsonArray("packs") { addJsonObject { put("name", "甲"); put("result", "imported") } }
        })
        next("device-list").list("默认")
        assertEquals("甲", (session.status as ActivityStatus.Imported).items.single().name)
        assertTrue(requests.isEmpty())
    }
}
