package dev.pjdfa.game.manager

import org.junit.Assert.*
import org.junit.Test

class PackRowTest {
    @Test fun headerLeavesSixRowsOnFirstScreen() {
        // 首屏有页头，滑走后首尾可能各只露出一部分。
        assertEquals(3, sparePackRows(2063, 256, 3, 6, 300))
        assertEquals(1, sparePackRows(2063, 256, 3, 6, 7))
        assertEquals(0, sparePackRows(2063, 256, 3, 6, 6))
        assertEquals(0, sparePackRows(2063, 256, 3, 9, 300))
        assertEquals(0, sparePackRows(2063, 256, 3, 0, 0))
    }

    @Test fun peakIncludesBothClippedEndsAndExcludesDividers() {
        for (row in listOf(1, 3, 16, 82)) for (gap in listOf(0, 1, 3)) {
            val pitch = row + gap
            for (height in 1..(pitch * 5)) {
                // 枚举首行偏移，直接数与窗口有像素相交的行。
                val peak = (0 until pitch).maxOf { offset ->
                    (0..6).count { index ->
                        val top = index * pitch - offset
                        top < height && top + row > 0
                    }
                }
                assertEquals(peak, sparePackRows(height, row, gap, 0, 300))
            }
        }
    }
}
