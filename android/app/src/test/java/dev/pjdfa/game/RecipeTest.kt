package dev.pjdfa.game

import dev.pjdfa.game.work.WorkCallbacks
import java.io.File
import java.io.IOException
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class RecipeTest {
    private val repo = File("../..").canonicalFile
    private val build = repo.resolve("private/build")
    @get:Rule val trial = TemporaryFolder(build)
    private val work = object : WorkCallbacks {
        override fun cancelled() = false
        override fun progress(stage: String, done: Long, total: Long, written: Long) {}
    }

    @Test fun matchesLocalOutputsAndKeepsThemOnBadInput() {
        val properties = repo.resolve("local.properties")
        val recipes = build.resolve("recipe")
        val expected = build.resolve("generated/mods")
        assumeTrue(properties.isFile && recipes.isDirectory && expected.isDirectory)
        val game = properties.readLines().firstOrNull { it.startsWith("pjd.gameRoot=") }
        assumeTrue(game != null)
        val profile = repo.resolve("profiles").walkTopDown().single { it.name == "game.tsv" }
        val source = repo.resolve(game!!.substringAfter('=').trim()).resolve(profile.parentFile.parentFile.name)
            .resolve("ExeFS")
        val names = BuildConfig.MODULES.split(' ')
        assumeTrue(names.all { source.resolve(it).isFile && recipes.resolve("$it.recipe").isFile })
        val files = GameFiles(trial.root)
        val exefs = files.game.resolve("exefs")
        for (name in names) source.resolve(name).copyTo(exefs.resolve(name))

        val generated = expected.parentFile!!
        fun apply() = generateGame(files, work, generated.resolve("manifest.json").readBytes(),
            { recipes.resolve(it).readBytes() }, { generated.resolve("shaders.dmsv").copyTo(it) })
        fun compare() {
            val outputs = expected.listFiles()!!
            assertEquals(15, outputs.size)
            assertEquals(15, files.modules.listFiles()!!.size)
            for (file in outputs) {
                assertTrue(file.name, file.readBytes().contentEquals(files.modules.resolve(file.name).readBytes()))
            }
        }

        assertTrue(apply())
        compare()
        val bad = names.last()
        exefs.resolve(bad).writeText("错误模块")
        val error = assertThrows(IOException::class.java) { apply() }
        assertTrue(error.message!!.contains(bad))
        compare()
    }
}
