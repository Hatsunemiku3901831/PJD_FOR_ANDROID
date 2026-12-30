package dev.pjdfa.game.manager

import dev.pjdfa.game.Entry
import kotlinx.serialization.json.*
import org.junit.Assert.*
import org.junit.Test

class LibrarySessionTest {
    private val queue = ArrayDeque<() -> Unit>()
    private fun sample(scene: Sample) = sampleSession(scene) { _, action -> queue.add(action) }
    private val LibrarySession.preview get() = requireNotNull(library)
    private fun LibrarySession.pack(id: String) = preview.packs.single { it.id == id }

    @Test fun emptyPlanCanApplyWithoutLoadingAllPacks() {
        val empty = sample(Sample.EMPTY)
        assertFalse(empty.preview.preparing)
        assertTrue(empty.preview.packs.isEmpty())
        assertEquals("默认", empty.preview.current)
        assertFalse(empty.canApply)
        val session = sample(Sample.COVERED)
        session.preview.packs.forEach { session.enable(it.id, false) }
        assertEquals(0, session.preview.enabled)
        assertTrue(session.preview.packs.flatMap { it.contents }.none { it.slot != null })
        assertTrue(session.canApply)
        session.apply()
        queue.removeFirst()()
        assertFalse(session.preview.pending)
        assertEquals(0, session.preview.enabled)
    }

    @Test fun preparingIsNotAnEmptyLibrary() {
        val session = sample(Sample.PREPARING)
        assertTrue(session.preview.preparing)
        assertFalse(session.canApply)
    }

    @Test fun searchRestoresTheUnfilteredListAndNewLaunchProblemsReturnToTop() {
        val cursor = sample(Sample.LARGE).cursor
        cursor.list = Position(43, -18)
        cursor.search(true)
        cursor.query = "天文台"
        cursor.list = Position(15, -6)
        cursor.open("demo-112")
        cursor.open(null)
        assertEquals(Position(15, -6), cursor.list)
        cursor.search(false)
        assertEquals(Position(43, -18), cursor.list)
        assertEquals("", cursor.query)
        cursor.search(true)
        cursor.open("demo-45")
        cursor.launchProblem()
        assertEquals(Position(), cursor.list)
        assertNull(cursor.detail)
        assertFalse(cursor.searching)
    }

    @Test fun dragPreviewMatchesTheCommittedOrderIncludingBothEnds() {
        val source = (0 until 300).toList()
        for (start in listOf(0, 1, 142, 298, 299)) {
            for (target in source.indices) {
                val committed = source.toMutableList()
                committed.add(target, committed.removeAt(start))
                val preview = source.indices.map { row ->
                    if (row == target) start else dragSource(start, target, row)
                }
                assertEquals(committed, preview)
            }
        }
    }

    @Test fun searchInThreeHundredPacksStillSendsCompleteOrder() {
        val session = sample(Sample.LARGE)
        val original = session.preview.packs.map { it.id }
        assertEquals(300, original.distinct().size)
        assertEquals("demo-293", session.preview.search("远行 294").single().id)
        assertEquals("garden", session.preview.search("  空中花园 ").single().id)
        assertEquals(294, session.preview.search("明信片小组").size)
        assertTrue(session.preview.search("没有这个包").isEmpty())
        val filtered = session.preview.search("天文台")
        session.move(filtered.last().id, filtered.first().id)
        val sorted = session.preview.packs.map { it.id }
        assertEquals(filtered.last().id, sorted[6])
        assertEquals(original - filtered.last().id, sorted - filtered.last().id)
        session.move(original.last(), original.first())
        assertEquals(original.last(), session.preview.packs.first().id)
        session.move(original.last(), session.preview.packs.last().id)
        assertEquals(sorted, session.preview.packs.map { it.id })
        assertFalse(session.pack("wind").enabled)
    }

    @Test fun partialExplainsEachItemAndKeepsOneCursorAcrossObservers() {
        val session = sample(Sample.PARTIAL)
        assertEquals("garden", session.cursor.detail)
        val pack = session.pack("garden")
        assertEquals("小满", pack.author)
        assertEquals("3.0", pack.version)
        assertEquals("空中花园.zip", pack.source)
        assertTrue(pack.bytes > 0)
        assertEquals(listOf("ok", "rejected", "rejected", "ok"), pack.contents.map { it.status })
        assertEquals(7301, pack.contents[0].slot)
        assertNull(pack.contents[0].previousNumber)
        assertEquals("没有找到舞台，改放影片", pack.contents[0].notice)
        assertEquals("缺少主音轨，这首歌没有收下", pack.contents[1].reason)
        assertEquals("困难谱的音符时间倒退，没有可用谱面", pack.contents[2].reason)
        assertEquals(Layer.SCENE, pack.contents[3].type)
        session.cursor.list = Position(2, -18)
        session.cursor.parts = Position(1, -7)
        session.changed = null
        session.changed = { assertEquals(pack, session.pack("garden")) }
        session.enable("wind", true)
        assertEquals(Position(2, -18), session.cursor.list)
        assertEquals(Position(1, -7), session.cursor.parts)
        assertEquals("garden", session.cursor.detail)
    }

    @Test fun shortageNamesTheSongsAndReleasesCoversWhenDisabled() {
        val session = sample(Sample.LIMIT)
        assertEquals(2, session.preview.shortage)
        assertEquals(0, session.preview.coverSlots)
        assertEquals(391, session.preview.costumeSlots)
        assertEquals(26_199_300_000L, session.preview.freeBytes)
        val deferred = session.preview.packs.flatMap { it.contents }.filter { it.status == "deferred" }
        assertEquals(listOf("雨幕", "薄暮"), deferred.map { it.title })
        assertTrue(deferred.all { it.slot == null && it.title in session.preview.warning!! })
        session.enable("summer", false)
        assertEquals(0, session.preview.shortage)
        assertNull(session.preview.warning)
        assertNotNull(session.pack("glass").contents[1].slot)
    }

    @Test fun coverageFollowsOrderAndSwitchWithoutWaitingForApply() {
        val session = sample(Sample.COVERED)
        val lower = session.pack("glass").contents
        assertEquals(listOf("夜班之后", "雨幕"), lower.map { it.title })
        assertTrue(lower.all { it.winner == "summer" && "夏至夜行" in it.reason!! && it.slot == null })
        session.move("glass", "summer")
        assertTrue(session.pack("glass").contents.all { it.status == "ok" })
        val hidden = session.pack("summer").contents.take(2)
        assertEquals(listOf("窗边座位", "海岸折返"), hidden.map { it.title })
        assertTrue(hidden.all { it.winner == "glass" && "青玻璃" in it.reason!! })
        session.enable("glass", false)
        assertTrue(session.pack("summer").contents.all { it.status == "ok" })
        session.enable("glass", true)
        session.delete("glass")
        assertTrue(session.pack("summer").contents.all { it.status == "ok" })
        assertFalse(session.preview.packs.any { it.id == "glass" })
    }

    @Test fun applyIsSingleShotAndCanFinishWhilePageIsClosed() {
        val session = sample(Sample.PENDING)
        assertTrue(session.canApply)
        session.apply()
        assertFalse(session.canApply)
        session.apply()
        assertEquals(1, queue.size)
        assertEquals(1L, (session.status as ActivityStatus.Applying).progress?.done)
        session.changed = null
        queue.removeFirst()()
        assertEquals(ActivityStatus.Applied("applied/2/result.json"), session.status)
        assertFalse(session.preview.pending)
        assertFalse(session.canApply)
        session.dismiss()
        assertNull(session.status)
    }

    @Test fun progressAndCancellationKeepLastPublishedSelection() {
        val session = sample(Sample.APPLYING)
        assertTrue(session.applying)
        session.cancelTask()
        queue.removeFirst()()
        assertEquals("cancelled", (session.status as ActivityStatus.Failure).code)
        assertTrue(session.canApply)
        session.enable("wood", false)
        assertFalse(session.preview.pending)
    }

    @Test fun failedApplyPreservesPreviousSelectionAndShowsKernelReason() {
        val session = sample(Sample.FAILED)
        queue.removeFirst()()
        assertEquals(ActivityStatus.Failure("io", "歌曲表写入失败，已保留上次应用的结果。"), session.status)
        assertTrue(session.canApply)
        session.enable("wood", false)
        assertFalse(session.preview.pending)
    }

    @Test fun playingKeepsTheMountedResultAndOnlyOffersReturn() {
        val session = sample(Sample.PLAYING)
        queue.removeFirst()()
        assertEquals(ActivityStatus.Applied("applied/2/result.json"), session.status)
        assertEquals(listOf(Entry.ICON), Sample.PLAYING.launch.actions(true))
        assertFalse(session.preview.pending)
    }

    @Test fun launchProblemsKeepReasonAndBothActionsInB7Order() {
        for (sample in listOf(Sample.CRASH, Sample.MISSING, Sample.MOUNT)) {
            val page = sample.launch
            assertFalse(page.reason.isNullOrEmpty())
            val expected = listOf(Entry.RETRY, Entry.WITHOUT_MODS)
            assertEquals(if (sample == Sample.MOUNT) expected.reversed() else expected, page.actions(false))
        }
        assertEquals(Sample.MOUNT.launch.reason, sample(Sample.MOUNT).preview.bootError)
    }

    @Test fun longExternalTextRoundTripsWithoutRenderingOrParsingIt() {
        val session = sample(Sample.LONG)
        val pack = session.pack("summer")
        assertTrue(pack.name.length > 200 && '\n' in pack.name)
        assertTrue(pack.description.contains("https://example.invalid/library\n<b>这是包里的原文</b>"))
        assertEquals("summer", session.cursor.detail)
        assertEquals(pack, session.preview.search("末班车").single())
    }

    @Test fun statusIsTakenFromFieldsEvenIfReasonSoundsLikeAnotherCase() {
        val pack = buildJsonObject {
            put("id", "a"); put("name", "自制"); put("enabled", true)
            put("author", ""); put("version", ""); put("bytes", 0)
            putJsonObject("source") { put("site", "example"); put("type", "mods"); put("id", 7) }
            putJsonArray("songs") {
                addJsonObject {
                    put("title", "测试"); put("status", "rejected"); put("reason", "被《别的包》盖住")
                }
                addJsonObject {
                    put("title", "另发曲号"); put("status", "ok"); put("reason", "83 是官方歌的号")
                    put("original", 83); put("slot", 24575)
                }
            }
        }
        val doc = buildJsonObject {
            put("current", "练习"); put("pending", false); put("preparing", false)
            put("enabledCount", 1); put("shortage", 0)
            putJsonObject("remaining") { put("songs", 6); put("costumes", 9); put("bytes", 36L) }
            putJsonArray("packs") { add(pack) }
        }
        val entry = libraryFrom(doc).packs.single()
        assertEquals("example / mods / 7", entry.source)
        val (rejected, reassigned) = entry.contents
        assertEquals("rejected", rejected.status)
        assertNull(rejected.winner)
        assertEquals("83", reassigned.previousNumber)
        assertEquals(24575, reassigned.slot)
        assertEquals("83 是官方歌的号", reassigned.reason)
    }
}
