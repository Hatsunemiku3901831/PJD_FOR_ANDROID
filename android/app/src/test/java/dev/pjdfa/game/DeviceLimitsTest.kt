package dev.pjdfa.game

import dev.pjdfa.game.manager.*
import kotlinx.serialization.json.*
import org.junit.Assert.assertEquals
import org.junit.Test

class DeviceLimitsTest {
    @Test fun codecAndMissingCapability() {
        for (cap in listOf(Avc(3840, 2160, 248832000), Avc(1280, 720, 55296000), null)) {
            val limits = libraryLimits(cap)
            val actual = limits.getValue("h264").jsonObject
            val expected = cap ?: Avc(1920, 1080, 124416000)
            assertEquals(expected.width, actual.getValue("width").jsonPrimitive.int)
            assertEquals(expected.height, actual.getValue("height").jsonPrimitive.int)
            assertEquals(expected.pixels, actual.getValue("pixelsPerSecond").jsonPrimitive.long)
            assertEquals(220000000, limits.getValue("bytes").jsonPrimitive.int)
            assertEquals(201326592, limits.getValue("atlasBytes").jsonPrimitive.int)
            assertEquals(37, limits.getValue("stages").jsonPrimitive.int)
            assertEquals(256, limits.getValue("auth3d").jsonPrimitive.int)
            assertEquals(536870912, limits.getValue("movieBytes").jsonPrimitive.int)
        }
    }
}
