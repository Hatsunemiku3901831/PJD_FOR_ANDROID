package dev.pjdfa.game.manager

import dev.pjdfa.game.work.*
import java.io.File
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.net.URL
import kotlin.concurrent.thread
import kotlinx.serialization.json.*
import org.junit.*
import org.junit.Assert.*
import org.junit.rules.TemporaryFolder

class DownloadTest {
    @get:Rule val home = TemporaryFolder()
    private val server = ServerSocket(0, 1, InetAddress.getByName("127.0.0.1"))
    private val addresses = mutableListOf<String>()
    private val web = InstallHttp { uri ->
        addresses += uri.toString()
        thread(isDaemon = true) {
            server.accept().use { socket ->
                val request = Reply(socket)
                ranges += request.headers["range"] to request.headers["if-range"]
                request.answer()
            }
        }
        URL("http://127.0.0.1:${server.localPort}${uri.rawPath}").openConnection() as HttpURLConnection
    }
    private val link = InstallLink("Mod", 414252, 930732)
    private val sample = link.post(banana.replace("8200000000", "3")).files.single()
    private val downloads get() = DownloadStore(home.root, web)
    private var imported: JsonObject? = null
    private val ranges = mutableListOf<Pair<String?, String?>>()
    private var bytes = "abc"
    private var answer: Reply.() -> Unit = { send("abc") }

    @After fun stop() = server.close()

    private class Reply(private val socket: Socket) {
        private val input = socket.getInputStream().bufferedReader()
        val path = input.readLine().split(' ')[1]
        val headers = generateSequence { input.readLine() }.takeWhile { it.isNotEmpty() }
            .associate { it.substringBefore(':').lowercase() to it.substringAfter(':').trim() }

        fun send(content: String, status: Int = 200, size: Int = content.toByteArray().size, extra: String = "") {
            val header = "HTTP/1.1 $status Test\r\nConnection: close\r\nContent-Length: $size\r\n$extra\r\n"
            socket.getOutputStream().write((header + content).toByteArray())
        }

        fun redirect(target: String) = send("", 303, extra = "Location: $target\r\n")
    }

    private fun download(
        file: InstallFile = sample, available: Long = 1L shl 32,
        cancel: WorkStop? = null, result: String = """{"ok":{"packs":[]}}""",
    ): JsonObject {
        lateinit var work: WorkTask
        val request = buildJsonObject {
            put("source", file.url)
            put("download", file.record)
            put("available", available)
        }
        work = WorkTask("1", "device-import", request.toString().encodeToByteArray(),
            { if (it.done > 0 && cancel != null) work.cancel(cancel) }, {})
        val response = downloads.run(work, request) {
            imported = Json.parseToJsonElement(it.decodeToString()).jsonObject
            val path = File(imported!!.string("source"))
            assertEquals(file.name, path.name)
            assertEquals(bytes, path.readText())
            result.encodeToByteArray()
        }
        return Json.parseToJsonElement(response.decodeToString()).jsonObject
    }

    private fun JsonObject.problem() = getValue("error").jsonObject.string("message")

    private fun clean() {
        assertNull(downloads.pending())
        assertTrue(home.root.walk().none { it.isFile })
    }

    @Test fun confirmationGetsJustOnePostAndNothingElse() {
        answer = { send(banana) }
        assertEquals("自制曲", web.read(link).name)
        assertEquals(listOf("https://gamebanana.com/apiv11/Mod/414252/ProfilePage"), addresses)
        clean()
    }

    @Test fun postRedirectCannotStartADownloadBeforeConfirmation() {
        answer = { redirect("https://files.gamebanana.com/sample.zip") }
        assertThrows(DownloadError::class.java) { web.read(link) }
        assertEquals(listOf(link.api), addresses)
        clean()
    }

    @Test fun allowedRedirectThenOriginalImportWithReceipt() {
        val files = "https://files.gamebanana.com/next"
        val cache = "https://filecache53.gamebanana.com/ok"
        answer = {
            when {
                path.startsWith("/dl") -> redirect(files)
                path == "/next" -> redirect(cache)
                else -> send("abc")
            }
        }
        assertTrue("ok" in download())
        assertEquals(listOf(sample.url, files, cache), addresses)
        val receipt = imported!!.getValue("origin").jsonObject
        assertEquals(sample.origin, JsonObject(receipt - "downloaded"))
        assertTrue(receipt.getValue("downloaded").jsonPrimitive.long > 0)
        clean()
    }

    @Test fun invalidRedirectsStopAtThatHop() {
        for (target in listOf("https://filecachex.gamebanana.com/a", "https://gamebanana.com.x.y/a",
            "http://pixeldrain.com/x", "https://me@gamebanana.com/x", "https://gamebanana.com:444/x")) {
            addresses.clear()
            answer = { if (path.startsWith("/dl")) redirect("https://files.gamebanana.com/a") else redirect(target) }
            assertTrue(URL(target).host in download().problem())
            assertEquals(2, addresses.size)
            assertNull(imported)
            clean()
        }
    }

    @Test fun tableOfRejections() {
        for ((content, expected) in listOf("ab" to "大小", "abcd" to "大小", "xyz" to "MD5")) {
            answer = { send(content) }
            assertTrue(expected in download().problem())
            assertNull(imported)
            clean()
        }
    }

    @Test fun largeFileSpaceCheckedBeforeConnection() {
        val large = link.post(banana).files.single()
        assertTrue("还差 37 字节" in download(large, 16400000000 + (512L shl 20) - 37).problem())
        assertTrue(addresses.isEmpty())
        clean()
    }

    private fun cut(file: InstallFile = sample) {
        answer = { send("a", size = file.bytes.toInt(), extra = "ETag: \"v1\"\r\n") }
        assertTrue("继续" in download(file).problem())
        assertNull(imported)
        assertEquals(file.record, downloads.pending()!!.record)
    }

    @Test fun newWorkerAndRangeResponse() {
        cut()
        answer = {
            send("bc", 206, extra = "ETag: \"v1\"\r\nContent-Range: bytes 1-2/3\r\n")
        }
        assertTrue("ok" in download(downloads.pending()!!))
        assertEquals("bytes=1-" to "\"v1\"", ranges.last())
        clean()
    }

    @Test fun removedTaskKeepsOnlyTheConfirmedDownloadUntilResumed() {
        answer = { send("a", size = 3) }
        assertEquals("上次的操作没有做完，请再试一次", download(cancel = WorkStop.REMOVED).problem())
        val other = InstallLink("posts", 826, null).post(archive).files[1]
        assertEquals("请先继续或取消上次的下载", download(other).problem())
        assertEquals(listOf(sample.url), addresses)
        answer = { send("bc", 206, extra = "Content-Range: bytes 1-2/3\r\n") }
        assertTrue("ok" in download(downloads.pending()!!))
        assertEquals("bytes=1-" to null, ranges.last())
        clean()
    }

    @Test fun unverifiedDmaFragmentIsReplacedInsteadOfMixingFileVersions() {
        val dma = InstallLink("posts", 826, null).post(archive).files[1]
        answer = { send("a", size = 7) }
        assertTrue("继续" in download(dma).problem())
        bytes = "newfile"
        answer = { send(bytes) }
        assertTrue("ok" in download(downloads.pending()!!))
        assertNull(ranges.last().first)
        assertEquals(1, imported!!["origin"]!!.jsonObject["index"]!!.jsonPrimitive.int)
        clean()
    }

    @Test fun noRangeReplacesPartialAndSizeChangeIsNotImported() {
        cut()
        answer = { send("abc") }
        assertTrue("ok" in download())
        assertEquals("bytes=1-", ranges.last().first)
        clean()
        imported = null
        cut()
        answer = { send("abcd") }
        assertTrue("大小" in download().problem())
        assertNull(imported)
        clean()
    }

    @Test fun changedValidatorRestartsDmaAndChecksOnlySize() {
        val dma = InstallLink("posts", 826, null).post(archive).files.first()
        cut(dma)
        bytes = "uvwxyz"
        answer = {
            if (headers["range"] != null) {
                send("bcdef", 206, extra = "ETag: \"v2\"\r\nContent-Range: bytes 1-5/6\r\n")
            } else send(bytes)
        }
        assertTrue("ok" in download(dma))
        assertEquals(listOf(null, "bytes=1-", null), ranges.map { it.first })
        clean()
    }

    @Test fun userCancellationClearsPartial() {
        answer = { send("a", size = 3) }
        assertEquals("已取消", download(cancel = WorkStop.USER).problem())
        assertNull(imported)
        clean()
    }

    @Test fun placeholderPassesThroughImporterAndExplainsExternalDownload() {
        val dma = InstallLink("posts", 826, null).post(archive.replace("[6,7]", "[100,7]")).files.first()
        bytes = "x".repeat(100)
        answer = { send(bytes) }
        val error = download(dma, result = """{"ok":{"rejected":"找不到配置","packs":[]}}""").problem()
        assertNotNull(imported)
        assertEquals("网站上这份是占位文件，请到帖子里的外链手动下载", error)
        clean()
    }
}
