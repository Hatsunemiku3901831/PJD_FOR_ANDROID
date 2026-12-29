package dev.pjdfa.game.manager

import kotlinx.serialization.json.*
import org.junit.Assert.*
import org.junit.Test

class InstallLinkTest {
    private val prefix = "divamodmanager:"
    private val mmdl = prefix + "https://gamebanana.com/mmdl/"
    private val mod = mmdl + "930732,Mod,414252"
    private val dma = prefix + "dma/826"

    @Test fun exactOpaqueLinksOnly() {
        for (type in listOf("Mod", "Wip", "Sound")) {
            assertEquals(InstallLink(type, 414252, 930732), parseInstallLink(mod.replace("Mod", type)))
        }
        assertEquals(InstallLink("posts", 826, null), parseInstallLink(dma))
        val bad = listOf(
            mod.replace("Mod", "Tool"), mod.substringBeforeLast(','), "$mod,9", "$mod\n",
            mod.replace("https", "http"), mod.replace(".com", ".com.x.y"), mod.replace(".com", ".com:443"),
            mod.replace("gamebanana", "other"), mod.replace("gamebanana", "me@gamebanana"),
            mod.replace(",", "%2C"), dma.replace("/", "%2f"), dma + "0".repeat(2049),
            "https://gamebanana.com/mmdl/930732,Mod,414252", prefix + "//dma/826", "$dma?q=1", "$dma#x",
        )
        for (badLink in bad) assertNull(badLink, parseInstallLink(badLink))
        for (id in listOf("-1", "0", "12A", "2147483648", "4294967296")) {
            assertNull(parseInstallLink(mod.replace("930732", id)))
            assertNull(parseInstallLink(mod.replace("414252", id)))
            assertNull(parseInstallLink(dma.replace("826", id)))
        }
    }

    @Test fun apiChoosesOnlyTheMatchingFile() {
        val link = parseInstallLink(mod)!!
        val post = link.post(banana)
        assertEquals("自制曲", post.name)
        assertEquals("小风", post.author)
        assertEquals(listOf("前置"), post.dependencies)
        val file = post.files.single()
        assertEquals("样本.zip", file.name)
        assertEquals(8200000000L, file.bytes)
        assertEquals("https://gamebanana.com/dl/930732", file.url)
        assertEquals(930732, file.origin.getValue("file").jsonPrimitive.int)
        for (invalid in listOf(banana.replace("930732", "8"), banana.replace("414252", "0"),
            banana.replace("样本", "../bad"), banana.replace("false", "true"), banana.replace("900150", ""))) {
            assertThrows(IllegalArgumentException::class.java) { link.post(invalid) }
        }
    }

    @Test fun archiveShowsBothFilesWithNoDefault() {
        val link = parseInstallLink(dma)!!
        val post = link.post(archive)
        assertEquals("作者", post.author)
        assertEquals(listOf("底包"), post.dependencies)
        assertNull(post.selected)
        assertEquals(listOf("甲.zip", "乙.7z"), post.files.map { it.name })
        val file = post.files[1]
        assertEquals(7L, file.bytes)
        assertEquals("https://divamodarchive.com/api/v1/posts/826/download/1", file.url)
        assertNull(file.md5)
        assertEquals(1, file.origin.getValue("index").jsonPrimitive.int)
        assertEquals("Song", file.origin.string("type"))
        assertThrows(IllegalArgumentException::class.java) { link.post(archive.replace("[6,7]", "[6]")) }
        assertThrows(IllegalArgumentException::class.java) { link.post(archive.replace("false", "true")) }
    }
}

internal val banana = """{
    "_idRow":414252,"_sName":"自制曲","_aSubmitter":{"_sName":"小风"},"_tsDateModified":100,
    "_bIsPrivate":false,"_aRequirements":[["前置","https://example.org"]],
    "_aFiles":[{"_idRow":9},{"_idRow":930732,"_sDownloadUrl":"https://example.org/file",
    "_sFile":"样本.zip","_nFilesize":8200000000,"_sMd5Checksum":"900150983cd24fb0d6963f7d28e17f72"}]}"""
internal val archive = """{
    "id":826,"name":"自制曲","private":false,"authors":[{"display_name":"作者"}],
    "time":"2026-01-01T00:00:00Z","post_type":"Song","dependencies":[{"name":"底包"}],
    "files":["ignored","ignored"],"file_names":["甲.zip","乙.7z"],"file_sizes":[6,7]}"""
