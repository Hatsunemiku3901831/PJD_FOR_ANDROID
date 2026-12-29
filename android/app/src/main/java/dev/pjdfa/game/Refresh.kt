package dev.pjdfa.game

import android.content.Context
import android.hardware.display.DisplayManager
import android.os.PowerManager
import android.view.Display
import android.widget.Toast
import kotlin.math.roundToInt

internal enum class Refresh(val hz: Int, val reason: Int?) {
    DEFAULT(60, null),
    FAST(120, null),
    SCREEN(60, R.string.refresh_screen),
    HOT(60, R.string.refresh_hot),
}

internal fun refreshFor(rates: List<Float>, thermal: Int, highRate: Boolean = false): Refresh = when {
    thermal >= PowerManager.THERMAL_STATUS_SEVERE -> Refresh.HOT
    rates.none { it.roundToInt() == Refresh.FAST.hz } -> Refresh.SCREEN
    highRate -> Refresh.FAST
    else -> Refresh.DEFAULT
}

private const val REASON = "refresh-reason"

internal fun Context.lastRefreshReason(): String? =
    getSharedPreferences("launch", Context.MODE_PRIVATE).getString(REASON, null)

internal fun Context.startRefresh(probe: Boolean, highRate: Boolean): Int {
    val screen = getSystemService(DisplayManager::class.java)!!.getDisplay(Display.DEFAULT_DISPLAY)
    val thermal = getSystemService(PowerManager::class.java)!!.currentThermalStatus
    val choice = refreshFor(screen.supportedModes.map { it.refreshRate }, thermal, probe && highRate)
    if (!probe) {
        val message = choice.reason?.let { getString(it) }
        getSharedPreferences("launch", Context.MODE_PRIVATE).edit().putString(REASON, message).apply()
        if (message != null) Toast.makeText(this, message, Toast.LENGTH_SHORT).show()
    }
    return choice.hz
}
