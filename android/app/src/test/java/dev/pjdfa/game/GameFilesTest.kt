package dev.pjdfa.game

import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class GameFilesTest {
    @get:Rule val folder = TemporaryFolder()
    private val root: File get() = folder.root
    private val generated: File get() = root.resolve("generated")
    private val manifest: File get() = generated.resolve("manifest.json")
    private val digest = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad" // abc
    private val modules = listOf("main", "subsdk0", "subsdk1", "subsdk2", "sdk")
    private val inputs = (modules + listOf("main.npdm", "rtld")).associate { "exefs/$it" to digest } +
        ("romfs/shader/example.bnsh" to digest)
    private val entry = buildJsonObject {
        put("bytes", 3)
        put("sha256", digest)
    }
    private val outputs = buildList {
        add("shaders.dmsv")
        for (name in modules) {
            add("mods/$name.patched.bin")
            add("mods/$name.fixups.tsv")
            add("mods/$name.gates.tsv")
        }
    }.associateWith { entry }

    private val body = ByteBuffer.allocate(56).order(ByteOrder.LITTLE_ENDIAN)
        .put("DMROMFS1".toByteArray()).putLong(32).putLong(24).putLong(1).putLong(1).array()
    private val known = ImageRecord(56, "c02e2e4d0309f054c33df1dd93fa8c1b73a95d6a87fba458768f633f53419154")
    private val images = mapOf("romfs" to known, "7" to known)

    @Before fun prepare() {
        folder.newFolder("game", "aoc")
        root.resolve("game/romfs.img").writeBytes(body)
        folder.newFolder("generated", "mods")
        for (name in outputs.keys) generated.resolve(name).writeText("abc")
        publish()
    }

    private fun publish(
        version: Int = 1, generator: String = "a".repeat(64), display: String = "720p", fps: Int? = null,
        sources: Map<String, String> = inputs, entries: Map<String, JsonObject> = outputs,
        wide: Boolean = false,
    ) {
        val data = buildJsonObject {
            put("format", version)
            put("features", JsonArray(if (wide) listOf(JsonPrimitive("wide-sprites")) else emptyList()))
            put("generator", generator)
            put("display", display)
            if (fps == null) put("framerate", "auto") else put("framerate", fps)
            put("inputs", JsonObject(sources.mapValues { JsonPrimitive(it.value) }))
            put("files", JsonObject(entries))
        }
        manifest.writeText(data.toString())
    }

    private fun blocked() = (inspectGame(root, images) as Unavailable).reason

    private fun mountBase(): File {
        publish(wide = true)
        val key = baseKey(root.resolve("game/aoc"))
        val mount = folder.newFolder("internal", "base", key, "mount")
        mount.parentFile!!.resolve("base.json").writeText("{}")
        mount.resolve("spr_db.bin").writeText("wide")
        return mount.resolve("files.map").apply { writeText("/2d/spr_db.bin\tspr_db.bin\t4\n") }
    }

    private fun checkMount(body: Boolean = false) =
        inspectGame(root, images, full = false, filesDir = root.resolve("internal"), bodyOnly = body)

    @Test fun privateThumbnailHasItsOwnBaseAndDoesNotChangeTheImageList() {
        val aoc = root.resolve("game/aoc")
        val images = imageKey(aoc)
        val before = baseKey(aoc, "fixture")
        val old = mountBase()
        root.resolve("game/spr_sel_pvtmb.bin").writeBytes(byteArrayOf(1))
        val expected = """{"atlas":true,"images":"$images","kit":"fixture"}"""
        val value = java.security.MessageDigest.getInstance("SHA-256").digest(expected.toByteArray()).toHexString()
        assertEquals(images, imageKey(aoc))
        assertEquals(value, baseKey(aoc, "fixture"))
        assertFalse(before == value)
        val base = old.parentFile!!.parentFile!!
        base.resolve("base.json").writeText("""{"images":"$images","kit":"${BuildConfig.KERNEL}","files":{}}""")
        assertEquals(base, compatibleBase(base.parentFile!!, aoc))
        base.resolve("base.json").writeText(
            """{"images":"$images","kit":"${BuildConfig.KERNEL}","files":{"jp/spr_sel_pvtmb.bin":{}}}"""
        )
        assertEquals(null, compatibleBase(base.parentFile!!, aoc))
        val withMember = base.resolveSibling(baseKey(aoc))
        assertTrue(base.renameTo(withMember))
        assertTrue(thumbnailMember(aoc).delete())
        assertEquals(withMember, compatibleBase(withMember.parentFile!!, aoc))
    }

    @Test fun rebuildingTheSameKeyDoesNotPublishAnIncompleteBase() {
        val map = mountBase()
        val base = map.parentFile!!.parentFile!!
        val sprite = map.resolveSibling("spr_db.bin")
        assertTrue(sprite.delete())
        org.junit.Assert.assertThrows(java.io.IOException::class.java) {
            installBase(base) { work ->
                assertTrue(work != base.parentFile)
                assertTrue(map.isFile)
                throw java.io.IOException("模拟失败")
            }
        }
        assertTrue(map.isFile)
        installBase(base) { work ->
            val next = work.resolve(base.name)
            base.copyRecursively(next)
            next.resolve("mount/spr_db.bin").writeText("wide")
            assertFalse(sprite.exists())
        }
        assertTrue(readyBase(base))
        assertEquals("wide", sprite.readText())
    }

    @Test fun launchChecksInputsBeforeRebuildingAndPreservesTheOriginalChoice() {
        val map = mountBase()
        val base = map.parentFile!!.parentFile!!
        val mods = root.resolve("internal/mods")
        fun open(entry: Entry = Entry.ICON, failed: String? = null): Destination {
            val game = inspectGame(root, images, full = false, filesDir = root.resolve("internal"),
                mods = mods.takeUnless { entry == Entry.WITHOUT_MODS }, allowOld = failed != null)
            return route(entry, false, LaunchCheck(game, preparationError = failed))
        }
        assertEquals(map, (open() as Start).game.baseMap)
        val oldKit = "a".repeat(64)
        val aoc = root.resolve("game/aoc")
        val old = base.resolveSibling(baseKey(aoc, oldKit))
        base.resolve("base.json").writeText("""{"images":"${imageKey(aoc)}","kit":"$oldKit"}""")
        assertTrue(base.renameTo(old))
        assertEquals(Prepare(Entry.ICON, buildBase = true), open())
        val failed = "空间不足"
        assertEquals(Manage(failed, canBypass = true), open(failed = failed))
        val fallback = open(Entry.WITHOUT_MODS, failed) as Start
        assertEquals(old.resolve("mount/files.map"), fallback.game.baseMap)
        assertTrue(fallback.withoutMods)
        root.resolve("game/aoc/7.img").writeBytes(body)
        assertEquals(Manage(failed, canBypass = false), open(failed = failed))
        root.resolve("game/aoc/7.img").delete()
        assertTrue(old.renameTo(base))
        val layer = folder.newFolder("internal/mods", "applied", "2")
        mods.resolve("current").writeText("""{"result":"applied/2/result.json"}""")
        assertTrue((open() as Manage).reason!!.contains("result.json"))
        assertTrue((open(Entry.WITHOUT_MODS) as Start).withoutMods)
        val tables = """["tables/roster.tsv","tables/names.tsv","tables/font.tsv"]"""
        layer.resolve("result.json").writeText("""{"format":"pjdfa-result/1","base":"${old.name}",
            "packs":["A"],"tables":$tables,"map":"files.map"}""")
        assertEquals(Prepare(Entry.ICON, buildBase = false), open())
        assertEquals(Manage(failed), open(failed = failed))
        assertEquals(map, (open(Entry.WITHOUT_MODS) as Start).game.baseMap)
        manifest.delete()
        assertEquals(Setup(), open())
        publish(wide = true)
        root.resolve("game/romfs.img").delete()
        assertEquals(Setup(), open())
    }

    @Test fun setupUntilBodyAndOutputsAreReadyEvenWithoutDlc() {
        fun open() = route(Entry.ICON, false, LaunchCheck(checkMount()))
        assertTrue(open() is Start)
        root.resolve("game/romfs.img").delete()
        assertEquals(Setup(), open())
        generated.resolve("mods/main.patched.bin").delete()
        assertEquals(Setup(), open())
        root.resolve("game/romfs.img").writeBytes(body)
        assertEquals(Setup(), open())
    }

    @Test fun wideRequiresTheBaseForTheSelectedImages() {
        val map = mountBase()
        fun blocked() = assertEquals(Unavailable("底还没准备好。"), checkMount())
        root.resolve("game/aoc/7.img").writeBytes(body)
        blocked()
        val env = (checkMount(body = true) as Ready).environment(true)
        assertEquals(root.resolve("game/empty-aoc").path, env["DM_AOC_DIR"])
        assertEquals(map.path, env["DM_ROMFS_OVERLAY"])
        assertFalse("PJD_LAYER" in env)
        root.resolve("game/aoc/7.img").delete()
        map.parentFile!!.resolve("spr_db.bin").delete()
        blocked()
        map.delete()
        blocked()
    }

    @Test fun appliedFilesAndTablesFollowTheSameSelection() {
        val map = mountBase()
        val key = map.parentFile!!.parentFile!!.name
        val layer = folder.newFolder("internal/mods", "applied", "1")
        root.resolve("internal/mods/current").writeText("""{"result":"applied/1/result.json"}""")
        val manifest = layer.resolve("result.json")
        val tables = listOf("tables/roster.tsv", "tables/names.tsv", "tables/font.tsv")
        layer.resolve("tables").mkdir()
        for (name in tables + "files.map") layer.resolve(name).writeText("")
        val record = """{"format":"pjdfa-result/1","base":"$key","tables":${JsonArray(tables.map { JsonPrimitive(it) })},
            "files":{"tables/roster.tsv":0,"tables/names.tsv":0,"tables/font.tsv":0,"files.map":0}"""
        manifest.writeText("""$record,"map":null,"packs":[]}""")
        val plain = (checkMount() as Ready).environment(false)
        assertEquals(map.path, plain["DM_ROMFS_OVERLAY"])
        assertFalse("PJD_LAYER" in plain)
        manifest.writeText("""$record,"map":"files.map","packs":["demo"]}""")
        val ready = checkMount() as Ready
        assertEquals(plain, ready.environment(false, withoutMods = true))
        val env = ready.environment(false)
        assertEquals("${layer.resolve("files.map")}:$map", env["DM_ROMFS_OVERLAY"])
        assertEquals(layer.path, env["PJD_LAYER"])
        publish()
        val narrow = checkMount() as Ready
        assertFalse("PJD_LAYER" in narrow.environment(false))
        val single = narrow.withResult(root.resolve("internal/mods"), key).environment(true)
        assertEquals(layer.resolve("files.map").path, single["DM_ROMFS_OVERLAY"])
        assertEquals(layer.path, single["PJD_LAYER"])
        publish(wide = true)
        layer.resolve(tables.first()).delete()
        val damaged = checkMount() as Ready
        assertTrue("roster.tsv" in damaged.modError.orEmpty())
        assertEquals(plain, damaged.environment(false, withoutMods = true))
        manifest.writeText("{")
        assertTrue("result.json" in (checkMount() as Ready).modError.orEmpty())
    }

    @Test fun interruptedPublicationAndForeignBaseOnlyBlockTheModLayer() {
        val map = mountBase()
        val layer = folder.newFolder("internal/mods", "applied", "3")
        val mods = root.resolve("internal/mods")
        val publishing = mods.resolve("publishing")
        publishing.mkdir()
        assertTrue("发布" in (checkMount() as Ready).modError.orEmpty())
        publishing.delete()
        mods.resolve("current").writeText("""{"result":"applied/3/result.json"}""")
        layer.resolve("result.json").writeText("""{"format":"pjdfa-result/1","base":"old","packs":[],"map":null}""")
        val status = checkMount() as Ready
        assertTrue("底不符" in status.modError.orEmpty())
        assertEquals(map.path, status.environment(false, withoutMods = true)["DM_ROMFS_OVERLAY"])
    }

    @Test fun missingImage() {
        root.resolve("game/romfs.img").delete()
        assertTrue("缺少本体镜像" in blocked())
    }

    @Test fun optionalDlcAndDuplicateDirectory() {
        val aoc = root.resolve("game/aoc")
        aoc.resolve("7.img").writeBytes(body)
        aoc.resolve("7").mkdir()
        assertTrue(inspectGame(root, images) is Ready)
        aoc.resolve("7.img").writeBytes(body.copyOf(48))
        assertTrue("7.img 大小" in blocked())
        aoc.resolve("7.img").delete()
        assertTrue("aoc/7" in blocked())
    }

    @Test fun unknownAndDamagedImage() {
        val extra = root.resolve("game/aoc/8.img")
        extra.writeBytes(body)
        assertTrue("8.img" in blocked())
        extra.delete()
        val rom = root.resolve("game/romfs.img")
        rom.writeBytes(body.clone().apply { this[32] = 0 })
        assertTrue("索引" in blocked())
        rom.writeBytes(body.clone().apply { this[8] = 60 })
        assertTrue("索引" in blocked())
    }

    @Test fun readyWithAnotherGeneratorAndNoGameInputs() {
        assertEquals(17, generated.walk().count { it.isFile })
        assertEquals(Ready(GameFiles(root)), inspectGame(root, images))
        publish(generator = "b".repeat(64))
        assertEquals(Ready(GameFiles(root)), inspectGame(root, images))
    }

    @Test fun memoryStagesOnlyChangeTheThreeStartupSettings() {
        val lazy = "DM_VK_ZEROCOPY_LAZY" to "2"
        val imagesAlone = "DM_VK_IMG_BLOCKS" to "0"
        val compact = "PJD_VK_COMPACT_DESCRIPTORS" to "1"
        val defaults = mapOf(lazy, imagesAlone, compact)
        val control = root.resolve("ctl-memory.txt")
        val initial = (inspectGame(root, images) as Ready).environment(true)
        val unchanged = initial - defaults.keys
        assertEquals(unchanged + defaults, initial)
        for ((stage, expected) in listOf("000" to emptyMap(), "100" to mapOf(lazy),
                "110" to mapOf(lazy, imagesAlone), "111" to defaults)) {
            control.writeText(stage + "\n")
            val debug = (inspectGame(root, images, debug = true) as Ready).environment(true)
            val release = (inspectGame(root, images, debug = false) as Ready).environment(false)
            assertEquals(unchanged + expected, debug)
            assertEquals((unchanged - "DM_CTL") + defaults, release)
            val quick = inspectGame(root, images, full = false, debug = true) as Ready
            assertEquals(debug + ("DM_ROMFS_OVERLAY" to ""), quick.environment(true, withoutMods = true))
            val normal = inspectGame(root, images, full = false, debug = false) as Ready
            assertEquals(release, normal.environment(false))
        }
    }

    @Test fun onlyDebugReadsTheFourMemoryStages() {
        val control = root.resolve("ctl-memory.txt")
        for (value in listOf("", "010", "011", "101", "110\nDM_NVN_ASYNC=1")) {
            control.writeText(value)
            val status = inspectGame(root, images, debug = true) as Unavailable
            assertTrue("ctl-memory.txt" in status.reason)
            assertEquals(Ready(GameFiles(root)), inspectGame(root, images, debug = false))
        }
    }

    @Test fun appSuppliesTheEnvironment() {
        val ready = inspectGame(root, images) as Ready
        val env = ready.environment(debug = false)
        assertFalse("DM_LAN" in env)
        assertFalse("DM_LAN" in ready.environment(debug = true))
        assertEquals(generated.resolve("mods").path, env["EXT_APP_MODULES"])
        assertEquals(generated.resolve("shaders.dmsv").path, env["DM_VK_SHADERS"])
        assertEquals(root.resolve("game/romfs.img").path, env["DM_ROMFS"])
        assertEquals(root.resolve("game/aoc").path, env["DM_AOC_DIR"])
        assertEquals("zh-Hans", env["DM_LANG"])
        assertEquals("1", env["DM_OPMODE"])
        assertEquals("1", env["DM_OPMODE_LOCK"])
        assertEquals("58300", env["DM_YIELD_WATCH"])
        assertEquals("100:250", env["DM_YIELD_BACKOFF"])
        assertEquals("1", env["DM_VK_WINDOW_GAME_RATE"])
        assertFalse("DM_PRESENT_HZ" in env)
        assertEquals("display", env["DM_PRESENT_INTERVAL"])
        assertEquals("0", env["DM_FPS_TARGET"])
        assertEquals("0", env["DM_ADAPTIVE_FPS"])
        for (key in listOf("DM_PRESENT_LINK", "DM_PRESENT_FIFO", "DM_FRAMEGEN")) assertFalse(key in env)
        assertFalse("DM_NVN_ASYNC" in env)
        assertFalse("DM_CTL" in env)
        assertEquals(root.resolve("ctl.txt").path, ready.environment(debug = true)["DM_CTL"])
    }

    @Test fun missingFile() {
        generated.resolve("mods/subsdk2.patched.bin").delete()
        assertEquals("缺少启动文件 mods/subsdk2.patched.bin，请重新传入。", blocked())
    }

    @Test fun extraFileOutsideModules() {
        generated.resolve("env.txt").writeText("DM_CTL=none")
        assertEquals("生成目录多出未登记的文件 env.txt。", blocked())
    }

    @Test fun extraRewriterOutput() {
        generated.resolve("mods/main.cuts.tsv").writeText("")
        assertEquals("生成目录多出未登记的文件 mods/main.cuts.tsv。", blocked())
    }

    @Test fun oneByteAdded() {
        generated.resolve("mods/main.gates.tsv").appendText("d")
        assertEquals("启动文件 mods/main.gates.tsv 的大小与清单不符。", blocked())
    }

    @Test fun oneByteChanged() {
        generated.resolve("mods/main.patched.bin").writeText("abd")
        assertEquals("启动文件 mods/main.patched.bin 的 SHA-256 与清单不符。", blocked())
    }

    @Test fun sameLengthDifferentContent() {
        generated.resolve("shaders.dmsv").writeText("xyz")
        assertEquals("启动文件 shaders.dmsv 的 SHA-256 与清单不符。", blocked())
    }

    @Test fun quickCheckOnlySkipsContentDigests() {
        fun quick() = inspectGame(root, images, full = false)
        generated.resolve("shaders.dmsv").writeText("xyz")
        generated.resolve("mods/main.patched.bin").writeText("abd")
        assertEquals(Ready(GameFiles(root)), quick())
        root.resolve("game/romfs.img").writeBytes(body.clone().apply { this[32] = 0 })
        assertTrue("索引" in (quick() as Unavailable).reason)
        generated.resolve("mods/main.patched.bin").appendText("d")
        assertEquals("启动文件 mods/main.patched.bin 的大小与清单不符。", (quick() as Unavailable).reason)
        publish(version = 8)
        assertEquals("不支持启动清单格式 8，当前仅支持 1。", (quick() as Unavailable).reason)
    }

    @Test fun unsupportedVersion() {
        publish(version = 2)
        assertEquals("不支持启动清单格式 2，当前仅支持 1。", blocked())
    }

    @Test fun unsupportedSettings() {
        publish(fps = 60)
        assertTrue("帧率" in blocked())
        publish(fps = 120)
        assertTrue("帧率" in blocked())
        publish(display = "1080p")
        assertTrue("画面档" in blocked())
    }

    @Test fun missingOrUnknownEntries() {
        publish(sources = inputs - "exefs/main.npdm")
        assertTrue("exefs/main.npdm" in blocked())
        publish(sources = inputs - "romfs/shader/example.bnsh")
        assertTrue("着色器" in blocked())
        publish(entries = outputs - "shaders.dmsv")
        assertEquals("启动清单漏列了 shaders.dmsv。", blocked())
        publish(entries = outputs + ("../example" to entry))
        assertEquals("启动清单多列了 ../example。", blocked())
    }

    @Test fun malformedRecords() {
        publish(generator = "old")
        assertTrue("生成器" in blocked())
        publish(sources = inputs + ("exefs/main" to "wrong"))
        assertTrue("exefs/main" in blocked())
        val invalid = JsonObject(entry + ("bytes" to JsonPrimitive("3")))
        publish(entries = outputs + ("shaders.dmsv" to invalid))
        assertTrue("大小或摘要" in blocked())
    }

    @Test fun unreadableManifest() {
        manifest.writeText("{")
        assertTrue("JSON" in blocked())
        manifest.delete()
        assertTrue("缺少启动清单" in blocked())
        assertTrue(inspectGame(null) is Unavailable)
    }
}
