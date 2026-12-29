package dev.pjdfa.game.work

import java.io.File
import java.io.IOException
import java.util.UUID
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class WorkTest {
    @get:Rule val files = TemporaryFolder()
    private val journal get() = WorkJournal(files.root)
    private val mods get() = files.root.resolve("mods")
    private val old get() = mods.resolve("Packs/old/pack.json")
    private val temp get() = mods.resolve("tmp/da580310-e430-4929-b7c2-b116c36d14b9")
    private val success = """{"ok":{"packs":[{"result":"imported"},{"result":"rejected"}]}}""".encodeToByteArray()
    private val replies = mutableMapOf<String,ByteArray>()

    private fun task(id: String, operation: String = "device-import", source: String = "自制.zip"): WorkTask {
        val request = buildJsonObject {
            put("source", files.root.resolve(source).path)
            put("mods", mods.path)
        }.toString().encodeToByteArray()
        return WorkTask(id, operation, request, {}, { replies[id] = it })
    }

    private fun ByteArray.field(key: String): String =
        Json.parseToJsonElement(decodeToString()).jsonObject.getValue("error").jsonObject.getValue(key).jsonPrimitive.content

    private fun baseline() {
        old.parentFile!!.mkdirs()
        old.writeText("原件")
    }

    private fun stage() {
        temp.mkdirs()
        temp.resolve("part").writeText("正在转制")
    }

    // Swift 的 defer 只清当前长活的目录。并行的短活还在用另一个目录。
    private fun simulatedImport(task: WorkTask, during: () -> Unit): ByteArray {
        stage()
        during()
        if (!task.cancelled()) return success
        assertTrue(temp.deleteRecursively())
        return workError("cancelled", "已取消")
    }

    @Test fun reportsOnlyWhatTheKernelReceived() {
        baseline()
        val result = journal.execute(task("one"), 35) {
            old.writeText("更新后")
            success
        }
        assertArrayEquals(success, result)
        assertEquals("更新后", old.readText())
        assertNull(journal.recover({ false }, { _, _ -> true }))
    }

    @Test fun cancellationAndKernelErrorsKeepTheLibrary() {
        baseline()
        val run = task("one")
        val queue = WorkQueue({}, {})
        queue.submit(run)
        val editing = mods.resolve("tmp/${UUID.randomUUID()}")
        val result = journal.execute(run, 35) {
            simulatedImport(run) {
                assertTrue(editing.mkdirs())
                queue.cancel("one")
                assertTrue(run.cancelled())
            }
        }
        assertTrue(editing.isDirectory)
        assertEquals("cancelled", result.field("code"))
        assertEquals("已取消", result.field("message"))
        assertFalse(temp.exists())
        assertEquals("原件", old.readText())
        for ((code, text) in listOf("space" to "剩余空间不足，需要 20 MB，可用 8 MB", "invalid" to "无法识别压缩包")) {
            val error = workError(code, text)
            assertArrayEquals(error, journal.execute(task("fail"), 35) { error })
            assertEquals("原件", old.readText())
        }
    }

    @Test fun onTimeoutStopsAfterCancellationAndDropsPendingWork() {
        baseline()
        val launched = mutableListOf<String>()
        var stopped = false
        val queue = WorkQueue({ launched.add(it.id) }, { stopped = it })
        val run = task("active")
        queue.submit(run)
        queue.submit(task("waiting"))
        val result = journal.execute(run, 35) {
            simulatedImport(run) {
                queue.onTimeout()
                assertTrue(run.cancelled())
            }
        }
        queue.finished(run)
        assertTrue(stopped)
        assertEquals(listOf("active"), launched)
        for (reply in listOf(result, replies.getValue("waiting"))) {
            assertEquals("timeout", reply.field("code"))
            assertEquals("系统不让继续了，打开应用再导入一次", reply.field("message"))
        }
        assertEquals("原件", old.readText())
        assertFalse(temp.exists())
        assertNull(journal.recover({ false }, { _, _ -> true }))
    }

    @Test fun removingTheManagerOnlyInterruptsOnce() {
        baseline()
        val queue = WorkQueue({}, {})
        val run = task("active")
        queue.submit(run)
        val result = journal.execute(run, 35) {
            simulatedImport(run) {
                queue.onTaskRemoved(gameTask = true)
                assertFalse(run.cancelled())
                queue.onTaskRemoved(gameTask = false)
                assertTrue(run.cancelled())
            }
        }
        queue.finished(run)
        assertEquals("interrupted", result.field("code"))
        val nextLaunch = journal.recover({ true }, { _, _ -> true })!!
        assertEquals("上次的导入没有做完", nextLaunch.response.field("message"))
        assertNull(journal.recover({ false }, { _, _ -> true }))
        assertFalse(temp.exists())
        assertEquals("原件", old.readText())
    }

    @Test fun removalWhileCheckingTheLibraryIsReportedOnce() {
        baseline()
        stage()
        val run = task("checking")
        val queue = WorkQueue({}, {})
        queue.submit(run)
        val preparing = WorkJournal(files.root) { file ->
            queue.onTaskRemoved(gameTask = false)
            file.inputStream()
        }
        val result = preparing.execute(run, 35) { error("核对期间已滑掉管理页") }
        assertEquals("interrupted", result.field("code"))
        val previous = journal.recover({ true }, { _, _ -> true })!!
        assertEquals("上次的导入没有做完", previous.response.field("message"))
        assertNull(journal.recover({ false }, { _, _ -> true }))
        assertEquals("原件", old.readText())
        assertEquals("正在转制", temp.resolve("part").readText())
    }

    @Test fun cancellationWhileCheckingDoesNotLeaveAnInterruption() {
        baseline()
        stage()
        val run = task("checking")
        val queue = WorkQueue({}, {})
        queue.submit(run)
        val preparing = WorkJournal(files.root) { file ->
            queue.cancel(run.id)
            file.inputStream()
        }
        val result = preparing.execute(run, 35) { error("核对期间已取消") }
        assertEquals("cancelled", result.field("code"))
        assertNull(journal.recover({ false }, { _, _ -> true }))
        assertEquals("原件", old.readText())
        assertEquals("正在转制", temp.resolve("part").readText())
    }

    @Test fun killedWhileCheckingDoesNotClaimAnUnverifiedLibraryIsUnchanged() {
        baseline()
        stage()
        val preparing = WorkJournal(files.root) { throw ProcessDied() }
        assertThrows(ProcessDied::class.java) {
            preparing.execute(task("checking"), 35) { error("未完成核对") }
        }
        assertNull(journal.recover({ it == 35 }, { _, _ -> true }))
        val previous = journal.recover({ false }, { _, _ -> true })!!
        assertEquals("checking", previous.id)
        assertEquals("interrupted", previous.response.field("code"))
        assertEquals("上次的导入没有做完", previous.response.field("message"))
        assertNull(journal.recover({ false }, { _, _ -> true }))
        assertEquals("原件", old.readText())
        assertEquals("正在转制", temp.resolve("part").readText())
    }

    @Test fun removalBeforeTheWorkerStartsIsAlsoReportedOnce() {
        baseline()
        val run = task("starting")
        val queue = WorkQueue({}, {})
        queue.submit(run)
        queue.onTaskRemoved(gameTask = false)
        val result = journal.execute(run, 35) { error("调用前已滑掉管理页") }
        assertEquals("interrupted", result.field("code"))
        assertEquals("starting", journal.recover({ true }, { _, _ -> true })!!.id)
        assertNull(journal.recover({ false }, { _, _ -> true }))
    }

    @Test fun libraryReadErrorIsNotReportedAgainAsAnInterruption() {
        baseline()
        val preparing = WorkJournal(files.root) { throw IOException("原文件无法读取") }
        assertThrows(IOException::class.java) {
            preparing.execute(task("checking"), 35) { error("未完成核对") }
        }
        assertNull(journal.recover({ false }, { _, _ -> true }))
        assertEquals("原件", old.readText())
    }

    @Test fun shortOperationsDoNotQueueBehindAnImport() {
        val launched = mutableListOf<WorkTask>()
        val idle = mutableListOf<Boolean>()
        val queue = WorkQueue({ launched.add(it) }, { idle.add(it) })
        val first = task("a")
        val second = task("b", "device-apply")
        queue.submit(first)
        queue.submit(second)
        queue.submit(task("c"))
        for (name in listOf("device-list", "device-disable", "device-enable", "device-order", "device-plan-switch")) {
            val short = task(name, name)
            queue.submit(short)
            assertSame(short, launched.last())
            queue.finished(short)
        }
        queue.cancel("c")
        assertEquals("cancelled", replies.getValue("c").field("code"))
        assertFalse(first.cancelled())
        assertFalse(second in launched)
        assertTrue(idle.isEmpty())
        queue.finished(first)
        assertSame(second, launched.last())
        queue.finished(second)
        assertEquals(listOf(false), idle)
    }

    private class ProcessDied : Error()

    private fun die(job: WorkTask, changed: Boolean = false) {
        assertThrows(ProcessDied::class.java) {
            journal.execute(job, 578) {
                stage()
                if (changed) old.writeText("已改")
                throw ProcessDied()
            }
        }
    }

    @Test fun coldStartDoesNotInterruptLiveWork() {
        baseline()
        die(task("a"))
        assertNull(journal.recover({ it == 578 }, { _, _ -> false }))
        assertTrue(temp.exists())
        val interrupted = journal.recover({ false }, { _, _ -> false })!!
        assertEquals("interrupted", interrupted.response.field("code"))
        assertEquals("上次的导入没有做完", interrupted.response.field("message"))
        assertEquals("原件", old.readText())
        assertFalse(temp.exists())
        assertNull(journal.recover({ false }, { _, _ -> false }))
    }

    @Test fun sameInputCrashingTwiceRequiresManualRetry() {
        baseline()
        val job = task("a")
        repeat(2) { index ->
            assertFalse(journal.blocked(job.operation, job.request))
            die(job)
            val result = journal.recover({ false }, { _, _ -> true })!!
            assertEquals("crash", result.response.field("code"))
            assertEquals("处理《自制.zip》时出错，已停下，原来的内容没有变", result.response.field("message"))
            assertEquals("device-import", result.operation)
            assertEquals("自制.zip", File(result.source).name)
            assertEquals(index == 1, journal.blocked(job.operation, job.request))
            assertEquals("原件", old.readText())
            assertFalse(temp.exists())
        }
        assertFalse(journal.blocked(job.operation, task("b", source = "另一个.zip").request))
        assertArrayEquals(success, journal.execute(job, 579) { success })
        assertFalse(journal.blocked(job.operation, job.request))
    }

    @Test fun changedLibraryIsNeverCalledUnchanged() {
        baseline()
        die(task("a"), changed = true)
        val result = journal.recover({ false }, { _, _ -> true })!!
        assertFalse(result.response.field("message").contains("没有变"))
        assertEquals("已改", old.readText())
        val cancelled = journal.execute(task("b"), 579) {
            old.writeText("不同")
            workError("cancelled", "已取消")
        }
        assertNotEquals("cancelled", cancelled.field("code"))
    }

    @Test fun longAnswersUseFilesOnlyAboveTheLimit() {
        for (size in listOf(256 * 1024, 256 * 1024 + 1)) {
            val original = ByteArray(size) { it.toByte() }
            val payload = WorkPayload.write(files.root, UUID.randomUUID().toString(), original)
            val large = size > 256 * 1024
            assertEquals(large, payload.file != null)
            assertEquals(large, payload.bytes == null)
            assertArrayEquals(original, payload.consume())
            assertFalse(payload.file?.exists() == true)
        }
    }

    @Test fun onlyThisInternalLibraryMayBeChanged() {
        val request = buildJsonObject { put("mods", files.root.resolve("other").path) }.toString()
        val job = WorkTask("bad", "device-delete", request.encodeToByteArray(), {}, {})
        val result = journal.execute(job, 578) { fail("不应调用内核"); success }
        assertEquals("invalid", result.field("code"))
    }
}
