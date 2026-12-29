package dev.pjdfa.game.manager

import dev.pjdfa.game.work.WorkStop
import dev.pjdfa.game.work.WorkTask
import java.io.ByteArrayInputStream
import java.io.File
import java.io.InputStream
import kotlinx.serialization.json.*
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class ImportFilesTest {
    @get:Rule val home = TemporaryFolder()
    private val archive = ImportSource("content://demo/1", "新曲.zip", bytes = 3)
    private val folder = ImportSource("content://demo/2", "新曲", folder = true)
    private val success = """{"ok":{}}""".encodeToByteArray()
    private var files = listOf(archive)
    private var stream: (String) -> InputStream = { "abc".byteInputStream() }
    private val documents = object : ImportDocuments {
        override fun children(uri: String) = if (uri == folder.uri) files else listOf(archive)
        override fun open(uri: String) = stream(uri)
    }

    private fun task(source: ImportSource, available: Long = 1000000): WorkTask {
        val request = buildJsonObject {
            put("source", source.uri)
            put("name", source.name)
            put("folder", source.folder)
            put("available", available)
            source.bytes?.let { put("sourceBytes", it) }
            put("mods", "库")
        }
        return WorkTask("1", "device-import", request.toString().encodeToByteArray(), {}, {})
    }

    private fun run(task: WorkTask, call: (ByteArray) -> ByteArray): JsonObject {
        val cache = home.root.resolve("import")
        val response = stageImport(cache, task, documents, call)
        assertFalse(cache.exists())
        return Json.parseToJsonElement(response.decodeToString()).jsonObject
    }

    private fun failure(task: WorkTask): JsonObject =
        run(task) { error("错误输入不应进入内核") }.getValue("error").jsonObject

    @Test fun copiesEachSourceBeforeCallingAndRemovesStagingAfterReturn() {
        for (source in listOf(archive, folder)) {
            val response = run(task(source)) { input ->
                val request = Json.parseToJsonElement(input.decodeToString()).jsonObject
                val file = File(request.string("source"))
                assertEquals(source.name, file.name)
                assertEquals("库", request.string("mods"))
                assertEquals("abc", (if (source.folder) file.resolve(archive.name) else file).readText())
                assertEquals(999997L, request.getValue("available").jsonPrimitive.long)
                success
            }
            assertTrue("ok" in response)
        }
    }

    @Test fun splitArchiveIsIdentifiedBeforeOpening() {
        stream = { error("不应打开单个分卷") }
        for (part in listOf("导入.7z.001", "导入.7Z.012")) {
            val result = failure(task(archive.copy(name = part)))
            val text = result.string("message")
            assertTrue(part in text && "分卷" in text && "先解压" in text)
        }
    }

    @Test fun messagesPreserveDetailsAndTellWhatToDo() {
        assertTrue("先解压" in importReason("不支持 ZIP 加密包"))
        assertEquals("包内路径无效：'a/../p'", importReason("unsafe relative path 'a/../p'"))
        assertEquals("保留原提示", importReason("保留原提示"))
        val message = "剩余空间不足，需要 2102913 字节，可用 1048576 字节"
        assertEquals("$message，还差 1054337 字节", spaceMessage(message))
        assertEquals("无法读取存储空间", spaceMessage("无法读取存储空间"))
    }

    @Test fun knownSizeStopsBeforeOpeningAndReportsBothByteCounts() {
        stream = { error("空间不足仍打开了文件") }
        val problem = failure(task(archive, 1))
        assertEquals("space", problem.string("code"))
        assertTrue("需要 3 字节" in problem.string("message"))
        assertTrue("可用 1 字节" in problem.string("message"))
    }

    @Test fun cancellationDuringCopyDropsThePartialFile() {
        val work = task(archive.copy(bytes = null))
        stream = {
            object : ByteArrayInputStream(ByteArray(300000)) {
                override fun read(buffer: ByteArray, offset: Int, count: Int): Int {
                    work.cancel(WorkStop.USER)
                    return super.read(buffer, offset, count)
                }
            }
        }
        assertEquals("cancelled", failure(work).string("code"))
    }

    @Test fun inaccessibleAndTruncatedInputsFailAsReadErrors() {
        stream = { throw SecurityException() }
        assertEquals("io", failure(task(archive)).string("code"))
        stream = { "a".byteInputStream() }
        assertEquals("io", failure(task(archive)).string("code"))
    }

    @Test fun outsideNamesAndDuplicateChildrenCannotOverwriteAnything() {
        val other = home.newFile("original").apply { writeText("保留") }
        files = listOf(archive.copy(name = "../../original"))
        failure(task(folder))
        assertEquals("保留", other.readText())
        files = listOf(archive, archive)
        failure(task(folder))
    }

    @Test fun nestedDirectoriesAndOldInterruptedCopy() {
        val old = home.newFolder("import").resolve("previous").apply { writeText("上一次的暂存") }
        files = listOf(ImportSource("content://demo/3", "子目录", folder = true))
        run(task(folder)) { input ->
            assertFalse(old.exists())
            val request = Json.parseToJsonElement(input.decodeToString()).jsonObject
            val local = File(request.string("source"))
            assertEquals("abc", local.resolve("子目录/新曲.zip").readText())
            success
        }
    }

    @Test fun localScriptPathsDoNotUseTheContentProvider() {
        stream = { error("不应打开内容地址") }
        val work = task(archive.copy(uri = home.root.resolve("input.zip").path))
        run(work) { input ->
            assertArrayEquals(work.request, input)
            success
        }
    }
}
