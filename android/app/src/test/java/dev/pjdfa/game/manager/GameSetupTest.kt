package dev.pjdfa.game.manager

import dev.pjdfa.game.*
import dev.pjdfa.game.work.*
import java.nio.ByteBuffer
import java.nio.ByteOrder.LITTLE_ENDIAN
import java.security.MessageDigest
import kotlinx.serialization.json.*
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class GameSetupTest {
    @get:Rule val tmp = TemporaryFolder()
    private val files get() = GameFiles(tmp.root)
    private val names = BuildConfig.MODULES.split(' ')
    private val raw = ByteArray(256).apply { "NSO0".encodeToByteArray().copyInto(this) }
    private val content = "自制模块".encodeToByteArray()
    private val steps = mutableListOf<String>()
    private val progress = mutableListOf<Long>()
    private var shader = "初版"
    private var broken = false
    private fun digest(data: ByteArray) = MessageDigest.getInstance("SHA-256").digest(data)

    private val recipe = ByteBuffer.allocate(512).order(LITTLE_ENDIAN).apply {
        put("NXRCP001".encodeToByteArray()).putInt(1).put(digest(raw)).put(ByteArray(16))
        repeat(3) {
            putInt(content.size).putInt(1).put(digest(content))
            put(1.toByte()).putInt(content.size).put(content)
        }
    }.let { it.array().copyOf(it.position()) }

    private fun manifest() = buildJsonObject {
        putJsonObject("files") {
            fun output(name: String, data: ByteArray) = putJsonObject(name) {
                put("bytes", data.size)
                put("sha256", digest(data).toHexString())
            }
            for (name in names) for (suffix in listOf("patched.bin", "fixups.tsv", "gates.tsv"))
                output("mods/$name.$suffix", content)
            output("shaders.dmsv", shader.encodeToByteArray())
        }
    }.toString().encodeToByteArray()

    // JVM 不装载安卓 JNI。用小包替身代替三个 Swift 操作、翻译进程和做底，配方与发布走产品代码。
    private fun run(operation: String, upgrade: Boolean = false) {
        val request = buildJsonObject {
            put("available", 3L shl 30)
            putJsonArray("sources") { if (!upgrade) add("自制包") }
        }
        val task = WorkTask("1", operation, byteArrayOf(), { progress.add(it.done) }, {})
        val result = runSetup(task, files, request, { work ->
            steps.add(operation)
            when (operation) {
                "game-keys" -> tmp.root.resolve("keys").writeText("自制")
                "game-scan" -> assertTrue(tmp.root.resolve("keys").exists())
                "game-import" -> {
                    val modules = files.game.resolve("exefs")
                    modules.mkdirs()
                    for (name in names) modules.resolve(name).writeBytes(raw)
                    files.romfs.writeText("本体")
                    work.progress("写镜像", 1, 1, 6)
                }
            }
            """{"ok":{"written":["romfs"],"failed":[]}}""".encodeToByteArray()
        }, { if (it == "manifest.json") manifest() else recipe }, { output ->
            assertEquals(15, output.resolveSibling("mods").list()!!.size)
            steps.add("模块")
            output.writeText(if (broken) "坏" else shader)
            steps.add("着色器")
        }, {
            assertArrayEquals(manifest(), files.manifest.readBytes())
            steps.add("清单")
            tmp.root.resolve("base").writeText("原版底")
            steps.add("底")
            """{"ok":{}}""".encodeToByteArray()
        })
        assertTrue(result.decodeToString().contains("\"ok\""))
    }

    @Test fun prepareAndResumeAfterShaderFailure() {
        run("game-keys")
        run("game-scan")
        run("game-import")
        assertEquals(listOf("game-keys", "game-scan", "game-import", "模块", "着色器", "清单", "底"), steps)
        assertEquals(100L, progress.last())
        assertEquals(progress.sorted(), progress)
        assertTrue(files.current(manifest()))
        assertTrue(tmp.root.resolve("base").isFile)
        val previous = files.manifest.readBytes()
        shader = "新版"
        assertEquals(Missing.UPGRADE, (inspectGame(tmp.root, setupManifest = manifest()) as Unavailable).missing)
        broken = true
        assertThrows(java.io.IOException::class.java) { run("game-import", true) }
        assertArrayEquals(previous, files.manifest.readBytes())
        assertEquals("初版", files.shaders.readText())
        assertFalse(tmp.root.resolve("generated.tmp").exists())
        broken = false
        run("game-import", true)
        assertEquals("新版", files.shaders.readText())
        assertEquals(1, steps.count { it == "game-import" })
    }
}
