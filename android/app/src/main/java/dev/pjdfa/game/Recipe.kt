package dev.pjdfa.game

import dev.pjdfa.game.work.WorkCallbacks
import java.io.File
import java.io.IOException
import java.nio.BufferUnderflowException
import java.nio.ByteBuffer
import java.nio.ByteOrder.LITTLE_ENDIAN
import java.nio.file.Files
import java.nio.file.StandardCopyOption.ATOMIC_MOVE
import java.security.MessageDigest
import kotlinx.serialization.json.*

// 模块、着色器和清单一起换上。返回 false 表示收到取消请求。
internal fun generateGame(
    files: GameFiles, work: WorkCallbacks, manifest: ByteArray,
    load: (String) -> ByteArray, translate: (File) -> Unit,
): Boolean {
    val expected = Json.parseToJsonElement(manifest.decodeToString()).jsonObject.getValue("files").jsonObject
    val exefs = files.game.resolve("exefs")
    val recipes = BuildConfig.MODULES.split(' ').map { name ->
        if (work.cancelled()) return false
        Recipe(name, exefs.resolve(name).readBytes(), load("$name.recipe"))
    }
    val temp = files.root.resolve("generated.tmp")
    val stage = temp.resolve("mods")
    if (temp.exists()) temp.deleteRecursively()
    Files.createDirectories(stage.toPath())
    try {
        var written = 0L
        for ((index, recipe) in recipes.withIndex()) {
            if (work.cancelled()) return false
            written += recipe.write(stage, expected)
            work.progress("准备游戏模块", index + 1L, recipes.size.toLong(), written)
        }
        if (work.cancelled()) return false
        val shaders = temp.resolve(files.shaders.name)
        translate(shaders)
        if (work.cancelled()) return false
        if (fingerprint(shaders) != expected.sha(shaders.name)) throw IOException("着色器 SHA-256 不符。")
        work.progress("写入启动清单", 1, 1, shaders.length())
        temp.resolve(files.manifest.name).writeBytes(manifest)
        if (work.cancelled()) return false
        publishGeneration(temp, files.generated)
        return true
    } finally {
        temp.deleteRecursively()
    }
}

private fun JsonObject.sha(path: String) = getValue(path).jsonObject.getValue("sha256").jsonPrimitive.content

private fun publishGeneration(stage: File, target: File) {
    val previous = stage.resolveSibling("generated.previous")
    val replacing = target.exists()
    if (replacing && previous.exists()) previous.deleteRecursively()
    if (replacing) Files.move(target.toPath(), previous.toPath(), ATOMIC_MOVE)
    try {
        Files.move(stage.toPath(), target.toPath(), ATOMIC_MOVE)
    } catch (error: IOException) {
        if (replacing) Files.move(previous.toPath(), target.toPath(), ATOMIC_MOVE)
        throw error
    }
    previous.deleteRecursively()
}

private class Recipe(private val name: String, raw: ByteArray, recipe: ByteArray) {
    private val data = ByteBuffer.wrap(recipe).order(LITTLE_ENDIAN)
    private val nso = ByteBuffer.wrap(raw).order(LITTLE_ENDIAN)
    private val sha = MessageDigest.getInstance("SHA-256")

    init {
        if (recipe.size < 60 || bytes(8).decodeToString() != "NXRCP001" || data.int != 1) fail("配方头不符")
        if (!bytes(32).contentEquals(sha.digest(raw))) fail("输入 SHA-256 不符")
        if (raw.size < 256 || raw.decodeToString(0, 4) != "NSO0") fail("NSO 头不符")
        if (!bytes(16).contentEquals(raw.copyOfRange(64, 80))) fail("build ID 不符")
    }

    fun write(stage: File, expected: JsonObject): Long {
        val source = expand()
        var written = 0L
        try {
            for (suffix in listOf("patched.bin", "fixups.tsv", "gates.tsv")) {
                val output = section(suffix, source, expected.sha("mods/$name.$suffix"))
                stage.resolve("$name.$suffix").writeBytes(output)
                written += output.size
            }
        } catch (_: BufferUnderflowException) {
            fail("配方截断 @${data.position()}")
        }
        if (data.hasRemaining()) fail("配方末尾多余内容 @${data.position()}")
        return written
    }

    private fun fail(reason: String): Nothing = throw IOException("$name $reason")
    private fun bytes(count: Int) = ByteArray(count).also { data.get(it) }

    private fun section(suffix: String, source: ByteBuffer, manifestSha: String): ByteArray {
        val length = data.int
        val count = data.int
        val expected = bytes(32)
        if (length < 0 || count < 0) fail("$suffix 长度或记录数不符")
        val output = ByteBuffer.allocate(length).order(LITTLE_ENDIAN)
        repeat(count) {
            val at = data.position()
            val kind = data.get().toInt()
            val size = data.int
            if (kind !in 1..3 || (suffix != "patched.bin" && kind != 1)) fail("未知记录 @$at")
            if (size <= 0 || size > output.remaining()) fail("输出越界 @$at")
            if (kind == 1) {
                data.get(output.array(), output.position(), size)
                output.position(output.position() + size)
            } else {
                val start = data.int
                if (start < 0 || start > source.limit() - size) fail("来源越界 @$at")
                if (kind == 2) output.put(source.array(), start, size)
                else {
                    if (size != 4 || (start or output.position()) and 3 != 0) fail("异或位置不符 @$at")
                    val word = source.getInt(start)
                    val mask = data.int
                    if (mask and allowed(word).inv() != 0) fail("掩码越界 @$at")
                    output.putInt(word xor mask)
                }
            }
        }
        if (output.hasRemaining()) fail("$suffix 输出长度不符")
        if (!sha.digest(output.array()).contentEquals(expected) || expected.toHexString() != manifestSha)
            fail("$suffix 输出 SHA-256 不符")
        return output.array()
    }

    // 普通指令只能改 x18/w18，分支和 ADRP 还允许调整距离。
    private fun allowed(word: Int): Int {
        var low = if (word and 31 == 18) 31 else 0
        if (word and 0xfc000000.toInt() == 0x14000000) return 0x03ffffff
        if (word and 0x9f000000.toInt() == 0x90000000.toInt()) return 0x60ffffe0 or low
        if (word and 0xff000010.toInt() == 0x54000000) return 0x00ffffe0
        if (word and 0x7e000000 == 0x34000000) return 0x00ffffe0 or low
        if (word and 0x7e000000 == 0x36000000) return 0x0007ffe0 or low
        for (shift in intArrayOf(5, 10, 16)) {
            if (word ushr shift and 31 == 18) low = low or (31 shl shift)
        }
        return low
    }

    private fun expand(): ByteBuffer {
        var end = 0
        for (i in 0..2) {
            val address = nso.getInt(20 + 16 * i)
            val size = nso.getInt(24 + 16 * i)
            if (address < end || size < 0 || size > Int.MAX_VALUE - address) fail("NSO 段 $i 越界 @$address")
            end = address + size
        }
        val source = ByteArray(end)
        for (i in 0..2) {
            val offset = nso.getInt(16 + 16 * i)
            val address = nso.getInt(20 + 16 * i)
            val size = nso.getInt(24 + 16 * i)
            val compressed = nso.get(12).toInt() and (1 shl i) != 0
            val packed = if (compressed) nso.getInt(96 + 4 * i) else size
            if (offset < 0 || packed < 0 || offset > nso.limit() - packed) fail("NSO 段 $i 读取越界 @$offset")
            if (compressed) {
                val block = ByteBuffer.wrap(nso.array(), offset, packed).order(LITTLE_ENDIAN)
                expandBlock(block, source, address, address + size, i)
            } else nso.array().copyInto(source, address, offset, offset + size)
        }
        return ByteBuffer.wrap(source).order(LITTLE_ENDIAN)
    }

    // NSO 每段独立使用 LZ4 原始块。匹配可引用刚刚写出的字节。
    private fun expandBlock(input: ByteBuffer, dst: ByteArray, start: Int, end: Int, index: Int) {
        var cursor = start
        fun bad(): Nothing = fail("LZ4 段 $index 长度或引用不符 @${input.position()}")
        fun length(base: Int): Int {
            if (base < 15) return base
            var total = base
            do {
                if (!input.hasRemaining()) bad()
                val extra = input.get().toInt() and 255
                if (extra > end - cursor - total) bad()
                total += extra
            } while (extra == 255)
            return total
        }
        while (input.hasRemaining()) {
            val token = input.get().toInt() and 255
            val literals = length(token ushr 4)
            if (literals > input.remaining() || literals > end - cursor) bad()
            input.get(dst, cursor, literals)
            cursor += literals
            if (!input.hasRemaining()) break
            if (input.remaining() < 2) bad()
            val distance = input.short.toInt() and 65535
            if (distance == 0 || distance > cursor - start) bad()
            val match = length(token and 15) + 4
            if (match > end - cursor) bad()
            repeat(match) {
                dst[cursor] = dst[cursor - distance]
                cursor++
            }
        }
        if (cursor != end) bad()
    }
}
