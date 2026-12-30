package dev.pjdfa.game.manager

import dev.pjdfa.game.work.WorkProgress
import kotlinx.serialization.json.*
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class SetupSessionTest {
    @Test fun selectCheckCancelAndRestartWithPartialInput() {
        var operation = ""
        lateinit var input: JsonObject
        lateinit var answer: (JsonObject) -> Unit
        lateinit var update: (WorkProgress) -> Unit
        val session = SetupSession(LibraryApi { name, request, progress, reply ->
            operation = name
            input = request
            update = progress
            answer = reply
            return@LibraryApi { reply(Json.parseToJsonElement("""{"error":{"code":"cancelled","message":"已取消"}}""").jsonObject) }
        })
        fun reply(body: String) = answer(Json.parseToJsonElement("""{"ok":$body}""").jsonObject)
        val game = ImportSource("content://test/a", "游戏.xci")
        session.selected(SetupPage.GAMES, listOf(game), saved = false)
        assertFalse(session.busy)
        session.selected(SetupPage.KEYS, listOf(ImportSource("content://test/b", "prod.keys")), saved = false)
        assertEquals("game-keys", operation)
        assertEquals("content://test/b", input.string("uri"))
        reply("{}")
        assertEquals("game-scan", operation)
        assertEquals(game.uri, input.array("sources").single().jsonObject.string("uri"))
        reply("""{"images":[
            {"id":"romfs","title":"本体","bytes":20,"state":"ready","note":null},
            {"id":"1","title":"扩展","bytes":10,"state":"wrong","note":["版本不对。","重新选择。","已装文件没动。"]}],
            "refused":[{"source":"其他文件","note":["读不了。","重新选择。","已装文件没动。"]}],
            "keys":"missing","missingKeys":["example"]}""")
        assertTrue(session.canImport)
        session.start()
        assertEquals("game-import", operation)
        update(WorkProgress("写入本体", 10, 20, 10))
        assertEquals(10L, session.progress?.written)
        session.cancel()
        assertFalse(session.busy)
        assertEquals("已取消", session.error)
        session.start()
        reply("""{"written":["romfs"],"failed":[]}""")
        assertTrue(session.canPlay)
    }
}
