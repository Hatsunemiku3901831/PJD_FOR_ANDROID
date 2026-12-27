package dev.pjdfa.game

import java.io.ByteArrayOutputStream
import java.io.File
import java.io.IOException
import java.util.zip.CRC32
import java.util.zip.ZipFile
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class SaveArchiveTest {
    @get:Rule val work = TemporaryFolder()
    private val root get() = work.root
    private val db = "records.sqlite3"
    private val data = mapOf("save/pl.dat" to "player".toByteArray(), "save/sys.dat" to "system".toByteArray())

    // 只需 SQLite 文件头和一整页自制数据。
    private fun scores(id: Int) = ByteArray(512).apply {
        "SQLite format 3\u0000".toByteArray().copyInto(this)
        this[16] = 2
        this[100] = id.toByte()
    }

    private fun write(folder: File, files: Map<String, ByteArray>) {
        for ((name, value) in files) {
            val file = folder.resolve(name)
            file.parentFile!!.mkdirs()
            file.writeBytes(value)
        }
    }

    private fun zip(files: Map<String, ByteArray>, comment: String? = null): ByteArray {
        val out = ByteArrayOutputStream()
        ZipOutputStream(out).use { zip ->
            if (comment != null) zip.setComment(comment)
            for ((name, bytes) in files) {
                zip.putNextEntry(ZipEntry(name).apply {
                    method = ZipEntry.STORED
                    size = bytes.size.toLong()
                    crc = CRC32().apply { update(bytes) }.value
                })
                zip.write(bytes)
                zip.closeEntry()
            }
        }
        return out.toByteArray()
    }

    private fun ByteArray.replaceAscii(a: String, b: String) =
        toString(Charsets.ISO_8859_1).replace(a, b).toByteArray(Charsets.ISO_8859_1)

    @Test fun restoresWholeSaveAndScoresWithBackup() {
        val source = work.newFolder("source")
        val incoming = data + mapOf("save/sub/附加" to byteArrayOf(3), db to scores(2), "$db-wal" to byteArrayOf(8))
        write(source, incoming + mapOf(
            "$db-shm" to byteArrayOf(1), "save.work/pl.dat" to byteArrayOf(1), "test/$db" to byteArrayOf(1),
        ))
        val out = ByteArrayOutputStream()
        SaveArchive(source) { false }.exportTo(out)
        val before = data + mapOf(
            "save/pl.dat" to byteArrayOf(9), "save/old" to byteArrayOf(4), db to scores(1), "$db-journal" to byteArrayOf(7),
        )
        write(root, before + ("$db-shm" to byteArrayOf(5)))
        val archive = SaveArchive(root) { false }
        val backup = archive.importFrom(out.toByteArray().inputStream())!!
        assertEquals(backup, archive.latestBackup())
        for ((name, bytes) in incoming) assertArrayEquals(bytes, root.resolve(name).readBytes())
        for (name in listOf("save/old", "$db-shm", "$db-journal", "save.work", "test")) {
            assertFalse(root.resolve(name).exists())
        }
        archive.restoreLatest()
        for ((name, bytes) in before) assertArrayEquals(bytes, root.resolve(name).readBytes())
        assertFalse(root.resolve("$db-wal").exists())
        assertFalse(root.resolve("save/sub").exists())
        assertTrue(backup.exists())
        assertEquals(2, backup.parentFile!!.listFiles()!!.size)
    }

    @Test fun firstImportAndSaveOnlyKeepExistingScores() {
        val archive = SaveArchive(root) { false }
        assertThrows(IOException::class.java) { archive.exportTo(ByteArrayOutputStream()) }
        assertNull(archive.importFrom(zip(data).inputStream()))
        assertNull(archive.latestBackup())
        write(root, mapOf(db to scores(1), "$db-wal" to byteArrayOf(8)))
        archive.importFrom(zip(data + ("save/pl.dat" to byteArrayOf(2))).inputStream())
        assertArrayEquals(byteArrayOf(2), root.resolve("save/pl.dat").readBytes())
        assertArrayEquals(scores(1), root.resolve(db).readBytes())
        assertArrayEquals(byteArrayOf(8), root.resolve("$db-wal").readBytes())
    }

    @Test fun invalidArchivesLeaveCommittedFilesUntouched() {
        val before = data + (db to scores(1))
        write(root, before)
        val valid = zip(data)
        val broken = listOf(
            zip(emptyMap()), zip(data - "save/pl.dat"), zip(data + ("save/sys.dat" to byteArrayOf())),
            zip(data + ("$db-wal" to byteArrayOf(1))), zip(data + (db to ByteArray(512))),
            zip(data + (db to scores(2).copyOf(513))), valid.copyOf(valid.size - 10),
            valid.replaceAscii("player", "broken"), valid.replaceAscii("sys.dat", "pl..dat"),
            zip(data + ("save/xx.dat" to byteArrayOf(2))).replaceAscii("xx.dat", "pl.dat"),
        )
        val archive = SaveArchive(root) { false }
        for (bytes in broken) {
            assertThrows(IOException::class.java) { archive.importFrom(bytes.inputStream()) }
        }
        for (name in listOf("other", "../outside", "save/../outside", "save//file", "save/..\\outside", "/save/dat")) {
            assertThrows(IOException::class.java) { archive.importFrom(zip(data + (name to byteArrayOf(1))).inputStream()) }
        }
        assertFalse(root.resolve("outside").exists())
        assertNull(archive.latestBackup())
        for ((name, bytes) in before) assertArrayEquals(bytes, root.resolve(name).readBytes())
    }

    @Test fun incompleteLocalSaveIsBackedUpBeforeRepair() {
        val damaged = byteArrayOf(2)
        write(root, mapOf("save/pl.dat" to damaged))
        val store = SaveArchive(root) { false }
        assertThrows(IOException::class.java) { store.exportTo(ByteArrayOutputStream()) }
        val backup = store.importFrom(zip(data).inputStream())!!
        ZipFile(backup).use { archive ->
            assertEquals(1, archive.size())
            assertArrayEquals(damaged, archive.getInputStream(archive.getEntry("save/pl.dat")).readBytes())
        }
        for ((name, bytes) in data) assertArrayEquals(bytes, root.resolve(name).readBytes())
    }

    @Test fun restoreCanUndoRepairWithoutDiscardingPriorScores() {
        val old = mapOf("save/pl.dat" to byteArrayOf(11), db to scores(1))
        val replacement = data + (db to scores(2))
        write(root, old)
        val archive = SaveArchive(root) { false }
        val backup = archive.importFrom(zip(replacement).inputStream())!!
        // 不完整的存档只允许作为自己的修复前快照恢复。
        assertThrows(IOException::class.java) { backup.inputStream().use(archive::importFrom) }
        archive.restoreLatest()
        assertFalse(root.resolve("save/sys.dat").exists())
        for ((name, bytes) in old) assertArrayEquals(bytes, root.resolve(name).readBytes())
        archive.restoreLatest()
        for ((name, bytes) in replacement) assertArrayEquals(bytes, root.resolve(name).readBytes())
    }

    @Test fun internalBackupStillRequiresSafePathsAndCorrectChecksum() {
        write(root, data)
        val archive = SaveArchive(root) { false }
        val backup = work.newFolder("save-backups").resolve("before-1.zip")
        for (invalid in listOf(zip(data).replaceAscii("player", "broken"), zip(mapOf("save/../outside" to byteArrayOf(1))))) {
            backup.writeBytes(invalid)
            assertThrows(IOException::class.java) { archive.restoreLatest() }
            for ((name, bytes) in data) assertArrayEquals(bytes, root.resolve(name).readBytes())
            assertFalse(root.resolve("outside").exists())
        }
    }

    @Test fun restoringSnapshotWithoutScoresRemovesNewDatabaseAndJournals() {
        write(root, data)
        val archive = SaveArchive(root) { false }
        val newer = data + mapOf("save/sys.dat" to byteArrayOf(3), db to scores(2), "$db-wal" to byteArrayOf(6))
        archive.importFrom(zip(newer).inputStream())
        write(root, mapOf("$db-shm" to byteArrayOf(5)))
        val undo = archive.restoreLatest()!!
        for (name in listOf(db, "$db-wal", "$db-journal", "$db-shm")) assertFalse(root.resolve(name).exists())
        for ((name, bytes) in data) assertArrayEquals(bytes, root.resolve(name).readBytes())
        assertEquals(undo, archive.latestBackup())
        archive.restoreLatest()
        for ((name, bytes) in newer) assertArrayEquals(bytes, root.resolve(name).readBytes())
    }

    @Test fun backupOrderIsIndependentOfWallClock() {
        val dir = work.newFolder("save-backups")
        val old = dir.resolve("before-9.zip")
        val newest = dir.resolve("before-10.zip")
        old.writeBytes(zip(data))
        newest.writeBytes(zip(data + ("save/pl.dat" to byteArrayOf(17))))
        assertTrue(newest.setLastModified(old.lastModified() - 60000))
        val archive = SaveArchive(root) { false }
        assertEquals(newest, archive.latestBackup())
        archive.restoreLatest()
        assertArrayEquals(byteArrayOf(17), root.resolve("save/pl.dat").readBytes())
    }

    @Test fun failureAtCommitStillOffersPriorBackup() {
        write(root, data)
        val archive = SaveArchive(root) { false }
        val newer = data + ("save/sys.dat" to byteArrayOf(3))
        val original = archive.importFrom(zip(newer).inputStream())!!
        // Windows 允许目录替换未打开的普通文件，保持打开才能阻止提交。
        val blocker = work.newFile("save-committed")
        blocker.outputStream().use {
            assertThrows(IOException::class.java) { archive.restoreLatest() }
        }
        assertTrue(blocker.delete())
        assertEquals(original, archive.latestBackup())
        for ((name, bytes) in newer) assertArrayEquals(bytes, root.resolve(name).readBytes())
        archive.restoreLatest()
        for ((name, bytes) in data) assertArrayEquals(bytes, root.resolve(name).readBytes())
    }

    @Test fun recoveryAfterCommitPublishesBackupAndKeepsNewFiles() {
        val committed = work.newFolder("save-committed")
        work.newFolder("save-backups")
        val newer = data + ("save/sys.dat" to byteArrayOf(3))
        write(root, newer)
        committed.resolve("before-123.zip").writeBytes(zip(data))
        val archive = SaveArchive(root) { false }
        archive.recover()
        assertFalse(committed.exists())
        for ((name, bytes) in newer) assertArrayEquals(bytes, root.resolve(name).readBytes())
        archive.restoreLatest()
        for ((name, bytes) in data) assertArrayEquals(bytes, root.resolve(name).readBytes())
    }

    @Test fun failedBackupStopsBeforeSwap() {
        write(root, data)
        work.newFile("save-backups")
        val replacement = zip(data + ("save/sys.dat" to byteArrayOf(9)))
        assertThrows(IOException::class.java) { SaveArchive(root) { false }.importFrom(replacement.inputStream()) }
        assertArrayEquals(data.getValue("save/sys.dat"), root.resolve("save/sys.dat").readBytes())
    }

    @Test fun interruptedRestoreRollsBackAtEveryMove() {
        val old = data + mapOf(db to scores(1), "$db-journal" to byteArrayOf(5))
        val replacement = data + mapOf("save/sys.dat" to byteArrayOf(3), db to scores(2), "$db-wal" to byteArrayOf(6))
        for (done in 0..6) {
            val home = work.newFolder("step-$done")
            val pending = home.resolve("save-restore")
            val previous = pending.resolve("old")
            val incoming = pending.resolve("new")
            previous.mkdirs()
            write(home, old)
            write(incoming, replacement)
            val backup = home.resolve("save-backups/before-1.zip")
            backup.parentFile!!.mkdirs()
            backup.writeBytes(zip(data))
            pending.resolve("before-2.zip").writeBytes(zip(old))
            pending.resolve("entries").writeText("save\n$db\n$db-wal")
            for (name in listOf("save", db, "$db-journal").take(done)) {
                assertTrue(home.resolve(name).renameTo(previous.resolve(name)))
            }
            for (name in listOf("save", db, "$db-wal").take(maxOf(0, done - 3))) {
                assertTrue(incoming.resolve(name).renameTo(home.resolve(name)))
            }
            SaveArchive(home) { false }.recover()
            for ((name, bytes) in old) assertArrayEquals(bytes, home.resolve(name).readBytes())
            assertFalse(home.resolve("$db-wal").exists())
            assertFalse(pending.exists())
            val archive = SaveArchive(home) { false }
            assertEquals(backup, archive.latestBackup())
            archive.restoreLatest()
            for ((name, bytes) in data) assertArrayEquals(bytes, home.resolve(name).readBytes())
            assertFalse(home.resolve(db).exists())
        }
    }

    @Test fun explicitNoScoresAndLegacySaveOnlyHaveDifferentMeanings() {
        val source = work.newFolder("source")
        write(source, data + mapOf("test/save/sys.dat" to byteArrayOf(1), "test/$db" to scores(2)))
        val backup = ByteArrayOutputStream()
        SaveArchive(source) { false }.exportTo(backup)
        val store = SaveArchive(root) { false }
        val original = data + mapOf("save/pl.dat" to byteArrayOf(9), db to scores(1), "$db-wal" to byteArrayOf(8))
        write(root, original + ("$db-shm" to byteArrayOf(4)))
        val prior = store.importFrom(backup.toByteArray().inputStream())!!
        for (name in listOf(db, "$db-wal", "$db-shm", "$db-journal", "test")) {
            assertFalse(root.resolve(name).exists())
        }
        for ((name, bytes) in data) assertArrayEquals(bytes, root.resolve(name).readBytes())
        ZipFile(prior).use { assertEquals("PJD-SAVE-1 records=present", it.comment) }
        val absent = store.restoreLatest()!!
        for ((name, bytes) in original) assertArrayEquals(bytes, root.resolve(name).readBytes())
        ZipFile(absent).use { assertEquals("PJD-SAVE-1 records=absent", it.comment) }
        // 自动留下的无库版本也可作为完整包重新导入。
        absent.inputStream().use { store.importFrom(it) }
        assertFalse(root.resolve(db).exists())
        assertFalse(root.resolve("$db-wal").exists())
        store.restoreLatest()
        store.importFrom(zip(data).inputStream())
        assertArrayEquals(scores(1), root.resolve(db).readBytes())
        assertArrayEquals(byteArrayOf(8), root.resolve("$db-wal").readBytes())
        store.restoreLatest()
        for ((name, bytes) in original) assertArrayEquals(bytes, root.resolve(name).readBytes())
    }

    @Test fun inconsistentSnapshotDeclarationRefusesToChangeCurrentFiles() {
        val original = data + (db to scores(1))
        write(root, original)
        val store = SaveArchive(root) { false }
        for (archive in listOf(
            zip(data, "PJD-SAVE-1 records=present"),
            zip(original, "PJD-SAVE-1 records=absent"),
            zip(data, "PJD-SAVE-1 records=maybe"),
        )) assertThrows(IOException::class.java) { store.importFrom(archive.inputStream()) }
        assertNull(store.latestBackup())
        for ((name, bytes) in original) assertArrayEquals(bytes, root.resolve(name).readBytes())
    }

    @Test fun refusesToReadReplaceOrRecoverWhileTheGameIsRunning() {
        val original = data + (db to scores(1))
        write(root, original)
        val backup = work.newFolder("save-backups").resolve("before-1.zip")
        backup.writeBytes(zip(data))
        val staged = work.newFolder("save-staging").resolve("unfinished")
        staged.writeText("pending")
        var running = true
        val store = SaveArchive(root) { running }
        val output = ByteArrayOutputStream()
        assertThrows(IOException::class.java) { store.exportTo(output) }
        assertEquals(0, output.size())
        assertThrows(IOException::class.java) { store.importFrom(zip(data).inputStream()) }
        assertThrows(IOException::class.java) { store.restoreLatest() }
        assertThrows(IOException::class.java) { store.recover() }
        assertEquals("pending", staged.readText())
        for ((name, bytes) in original) assertArrayEquals(bytes, root.resolve(name).readBytes())
        running = false
        store.recover()
        assertFalse(staged.exists())
        assertEquals(backup, store.latestBackup())
    }

    @Test fun interruptDuringRollbackAndBackupPublicationKeepsExactlyOneVersion() {
        val old = data + mapOf(db to scores(1), "$db-shm" to byteArrayOf(2), "$db-journal" to byteArrayOf(3))
        val newer = data + ("save/sys.dat" to byteArrayOf(4))
        val oldNames = listOf("save", "$db-shm", db, "$db-journal")
        // 当前目录先已换为无库档。依次模拟回收新档、逐一放回原档的中间状态。
        for (done in 0..(oldNames.size + 1)) {
            val folder = work.newFolder("rollback-$done")
            val pending = folder.resolve("save-restore")
            val previous = pending.resolve("old")
            val incoming = pending.resolve("new")
            incoming.mkdirs()
            write(previous, old)
            write(folder, newer)
            pending.resolve("entries").writeText("save")
            if (done > 0) assertTrue(folder.resolve("save").renameTo(incoming.resolve("save")))
            for (name in oldNames.take(maxOf(0, done - 1))) {
                assertTrue(previous.resolve(name).renameTo(folder.resolve(name)))
            }
            val store = SaveArchive(folder) { false }
            repeat(2) { store.recover() }
            assertNull(store.latestBackup())
            for ((name, bytes) in old) assertArrayEquals(bytes, folder.resolve(name).readBytes())
            assertFalse(pending.exists())
        }
        // 已提交、已把备份放入列表、只剩暂存待清理，三个位置都必须保持整份新档。
        for (done in 0..2) {
            val folder = work.newFolder("publish-$done")
            val committed = folder.resolve("save-committed")
            val backups = folder.resolve("save-backups")
            backups.mkdirs()
            write(committed.resolve("old"), old)
            write(folder, newer)
            val backup = committed.resolve("before-1.zip")
            backup.writeBytes(zip(old - "$db-shm", "PJD-SAVE-1 records=present"))
            if (done > 0) assertTrue(backup.renameTo(backups.resolve(backup.name)))
            if (done == 2) assertTrue(committed.renameTo(folder.resolve("save-staging")))
            val store = SaveArchive(folder) { false }
            repeat(2) { store.recover() }
            assertFalse(committed.exists())
            for ((name, bytes) in newer) assertArrayEquals(bytes, folder.resolve(name).readBytes())
            for (name in oldNames.drop(1)) assertFalse(folder.resolve(name).exists())
            store.restoreLatest()
            for ((name, bytes) in old - "$db-shm") assertArrayEquals(bytes, folder.resolve(name).readBytes())
        }
    }

    @Test fun gameStartsWhileReadingTheArchive() {
        val original = data + (db to scores(1))
        val incoming = zip(data + (db to scores(2)))
        write(root, original)
        var running = false
        val store = SaveArchive(root) { running }
        val input = object : java.io.FilterInputStream(incoming.inputStream()) {
            override fun read(buffer: ByteArray, off: Int, len: Int): Int {
                running = true
                return super.read(buffer, off, len)
            }
        }
        assertThrows(IOException::class.java) { store.importFrom(input) }
        assertTrue(running)
        running = false
        store.recover()
        assertNull(store.latestBackup())
        for ((name, bytes) in original) assertArrayEquals(bytes, root.resolve(name).readBytes())
    }

    @Test fun noArchiveOperationTouchesTestSavesOrSessionFiles() {
        val untouched = mapOf("test/save/pl.dat" to byteArrayOf(11), "test/$db" to scores(2),
            "session" to byteArrayOf(12), "test/session" to byteArrayOf(13), "save.work/sys.dat" to byteArrayOf(14))
        write(root, data + untouched)
        val store = SaveArchive(root) { false }
        val out = work.newFile("snapshot.zip")
        out.outputStream().use { store.exportTo(it) }
        ZipFile(out).use { assertEquals(data.keys, it.entries().asSequence().map { row -> row.name }.toSet()) }
        for (key in untouched.keys) {
            val bytes = zip(data + (key to byteArrayOf(1)))
            assertThrows(IOException::class.java) { store.importFrom(bytes.inputStream()) }
        }
        store.importFrom(zip(data + (db to scores(3))).inputStream())
        store.restoreLatest()
        for ((name, bytes) in untouched) assertArrayEquals(bytes, root.resolve(name).readBytes())
    }
}
