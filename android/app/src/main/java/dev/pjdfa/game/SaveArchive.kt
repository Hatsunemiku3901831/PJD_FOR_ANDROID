package dev.pjdfa.game

import java.io.DataInputStream
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.nio.file.Files
import java.nio.file.StandardCopyOption.ATOMIC_MOVE
import java.util.zip.CRC32
import java.util.zip.CheckedInputStream
import java.util.zip.ZipEntry
import java.util.zip.ZipException
import java.util.zip.ZipFile
import java.util.zip.ZipOutputStream

private const val DB = SCORES_DB
private const val SNAPSHOT = "PJD-SAVE-1 records="
private val scores = listOf(DB, "$DB-wal", "$DB-journal")

// 只在 :game 停下时读取已提交的存档和成绩库，WAL、回滚日志随主库一起交换。
internal class SaveArchive(private val root: File, private val running: () -> Boolean) {
    private val backups = root.resolve("save-backups")
    private val work = root.resolve("save-staging")
    private val pending = root.resolve("save-restore")
    private val committed = root.resolve("save-committed")

    // 安卓连续两份备份的修改时间可能相同，按序号排序。
    private val File.number get() = nameWithoutExtension.removePrefix("before-").toLong()
    fun latestBackup(): File? = backups.listFiles()?.maxByOrNull { it.number }

    fun exportTo(output: OutputStream) {
        recover()
        validate(root)
        writeArchive(output)
    }

    fun importFrom(input: InputStream): File? {
        recover()
        return replace(input, snapshot = false)
    }

    fun restoreLatest(): File? {
        recover()
        val file = latestBackup() ?: throw IOException("没有可恢复的备份。")
        return file.inputStream().use { replace(it, snapshot = true) }
    }

    private fun replace(input: InputStream, snapshot: Boolean): File? {
        try {
            val incoming = work.resolve("new")
            Files.createDirectories(incoming.toPath())
            val complete = extract(input, incoming)
            // 修复前自动留下的内部快照可能是不完整的原档，也应允许撤销修复。
            if (!snapshot) validate(incoming)
            requireStopped()
            val backup = backUpCurrent()
            val names = incoming.children().map { it.name }
            work.resolve("entries").writeText(names.joinToString("\n"))
            Files.createDirectory(work.resolve("old").toPath())

            // 提交前保留所有原件和原先能恢复的那一份。旧式单独存档包没有指定成绩库，沿用本机库。
            move(work, pending)
            val changed = if (snapshot || complete || DB in names) listOf("save", "$DB-shm") + scores else listOf("save")
            for (name in changed) {
                val current = root.resolve(name)
                if (current.exists()) move(current, pending.resolve("old/$name"))
            }
            for (name in names) move(pending.resolve("new/$name"), root.resolve(name))
            move(pending, committed)
            return backup
        } finally {
            recover()
        }
    }

    private fun requireStopped() {
        if (running()) throw IOException("请先退出游戏，再备份或恢复存档。")
    }

    fun recover() {
        requireStopped()
        if (pending.exists()) {
            // 新档目录里缺的项已装到正式位置，先逐项撤回，再放回旧档。
            for (name in pending.resolve("entries").readLines()) {
                val staged = pending.resolve("new/$name")
                if (!staged.exists()) move(root.resolve(name), staged)
            }
            for (file in pending.resolve("old").children()) move(file, root.resolve(file.name))
            move(pending, work)
        }
        if (committed.isDirectory) {
            // 只有已提交的导入才更新可供恢复的上一份。
            val backup = committed.children().firstOrNull { it.extension == "zip" && it.name.startsWith("before-") }
            if (backup != null) move(backup, backups.resolve(backup.name))
            move(committed, work)
        }
        if (work.exists() && !work.deleteRecursively()) throw IOException("无法清理存档临时目录。")
    }

    private fun backUpCurrent(): File? {
        val save = root.resolve("save")
        if ((!save.exists() || save.children().isEmpty()) && scores.none { root.resolve(it).exists() }) return null
        val next = (latestBackup()?.number ?: 0L) + 1
        val file = work.resolve("before-$next.zip")
        file.outputStream().use { writeArchive(it) }
        Files.createDirectories(backups.toPath())
        return backups.resolve(file.name)
    }

    private fun writeArchive(output: OutputStream) {
        val save = root.resolve("save").walkTopDown().onFail { _, cause -> throw cause }
        val files = save.filter { it.isFile } + scores.asSequence().map(root::resolve).filter { it.isFile }
        ZipOutputStream(output.buffered()).use { zip ->
            zip.setComment(SNAPSHOT + if (root.resolve(DB).isFile) "present" else "absent")
            for (file in files) {
                zip.putNextEntry(ZipEntry(file.relativeTo(root).invariantSeparatorsPath))
                file.inputStream().use { it.copyTo(zip) }
                zip.closeEntry()
            }
        }
    }

    private fun extract(input: InputStream, incoming: File): Boolean {
        // 完整打开 ZIP，避免截断的文件缺少中央目录却被流式解压接受。
        val source = work.resolve("input.zip")
        Files.copy(input, source.toPath())
        try {
            ZipFile(source).use { zip ->
                val seen = mutableSetOf<String>()
                for (entry in zip.entries()) {
                    val name = entry.name.removeSuffix("/")
                    if (!seen.add(name)) throw IOException("存档 ZIP 中有重复文件 $name。")
                    val inSave = name.startsWith("save/") || (entry.isDirectory && name == "save")
                    if ((!inSave && (entry.isDirectory || name !in scores)) ||
                        name.any { it == '\\' || it == ':' || it == '\u0000' } ||
                        name.split('/').any { it.isEmpty() || it == "." || it == ".." }
                    ) throw IOException("存档 ZIP 中的路径无效，$name。")
                    val target = incoming.resolve(name)
                    if (entry.isDirectory) {
                        Files.createDirectories(target.toPath())
                        continue
                    }
                    Files.createDirectories(target.parentFile!!.toPath())
                    CheckedInputStream(zip.getInputStream(entry), CRC32()).use { data ->
                        val bytes = Files.copy(data, target.toPath())
                        if (bytes != entry.size || data.checksum.value != entry.crc) {
                            throw IOException("存档 ZIP 中的 $name 校验失败。")
                        }
                    }
                }
                val comment = zip.comment ?: return false
                if (!comment.startsWith("PJD-SAVE-")) return false
                val records = if (DB in seen) "present" else "absent"
                if (comment != SNAPSHOT + records) throw IOException("存档 ZIP 的版本或成绩库声明不正确。")
                return true
            }
        } catch (error: ZipException) {
            throw IOException("存档 ZIP 损坏或格式不正确。", error)
        }
    }

    private fun validate(folder: File) {
        for (name in listOf("save/pl.dat", "save/sys.dat")) {
            val file = folder.resolve(name)
            if (!file.isFile || file.length() == 0L) throw IOException("存档缺少 $name 或文件为空。")
        }
        if (scores.any { folder.resolve(it).exists() }) {
            val file = folder.resolve(DB)
            if (!file.isFile) throw IOException("存档缺少成绩库 $DB。")
            val header = ByteArray(16)
            if (file.length() < 512) throw IOException("成绩库 $DB 文件不完整。")
            val size = DataInputStream(file.inputStream()).use { data ->
                data.readFully(header)
                data.readUnsignedShort()
            }
            val page = if (size == 1) 65536 else size
            if (!header.contentEquals("SQLite format 3\u0000".toByteArray()) ||
                page !in 512..65536 || page.countOneBits() != 1 || file.length() % page != 0L
            ) throw IOException("成绩库 $DB 格式不正确。")
        }
    }

    private fun File.children() = listFiles() ?: throw IOException("无法读取存档目录 $name。")

    private fun move(from: File, to: File) {
        Files.move(from.toPath(), to.toPath(), ATOMIC_MOVE)
    }
}
