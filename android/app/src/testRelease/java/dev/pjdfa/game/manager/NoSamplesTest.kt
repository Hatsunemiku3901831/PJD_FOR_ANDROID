package dev.pjdfa.game.manager

import org.junit.Assert.assertThrows
import org.junit.Test

class NoSamplesTest {
    @Test fun releaseContainsNeitherSamplesNorTheProbe() {
        for (name in listOf("manager.Sample", "manager.SampleLibrary", "ManagerProbeActivity")) {
            assertThrows(ClassNotFoundException::class.java) { Class.forName("dev.pjdfa.game.$name") }
        }
    }
}
