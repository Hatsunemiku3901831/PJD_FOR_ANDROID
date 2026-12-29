package dev.pjdfa.game

import org.junit.Assert.assertThrows
import org.junit.Test

class NoLibraryProbeTest {
    @Test fun scriptEntryIsDebugOnly() {
        assertThrows(ClassNotFoundException::class.java) { Class.forName("dev.pjdfa.game.LibraryProbeActivity") }
    }
}
