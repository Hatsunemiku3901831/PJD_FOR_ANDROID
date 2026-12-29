package dev.pjdfa.game

import org.junit.Assert.assertEquals
import org.junit.Test

class RefreshTest {
    @Test fun defaultsToSixtyOnHighRefreshScreens() {
        assertEquals(Refresh.DEFAULT, refreshFor(listOf(60f, 119.95f), 2))
        assertEquals(60, refreshFor(listOf(120f), 0).hz)
        assertEquals(null, refreshFor(listOf(120f), 1).reason)
        assertEquals(Refresh.HOT, refreshFor(listOf(120f), 3))
    }

    @Test fun picksOnlyTheDeclaredScreenMode() {
        assertEquals(Refresh.SCREEN, refreshFor(listOf(60f), 0))
        assertEquals(Refresh.SCREEN, refreshFor(listOf(60f, 90f), 2))
        assertEquals(Refresh.SCREEN, refreshFor(listOf(60f, 144f), 0))
        assertEquals(Refresh.FAST, refreshFor(listOf(60f, 119.95f), 2, highRate = true))
        assertEquals(120, refreshFor(listOf(120f), 1, highRate = true).hz)
        assertEquals(Refresh.SCREEN, refreshFor(listOf(60f, 90f), 2, highRate = true))
        assertEquals(Refresh.HOT, refreshFor(listOf(120f), 3, highRate = true))
        assertEquals(Refresh.HOT, refreshFor(listOf(60f), 4))
        assertEquals(60, Refresh.HOT.hz)
        assertEquals(60, Refresh.SCREEN.hz)
    }
}
