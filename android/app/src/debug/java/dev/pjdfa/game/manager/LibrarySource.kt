package dev.pjdfa.game.manager

import android.os.Handler
import android.os.Looper

internal val appLibrary by lazy { previewSession(Sample.EMPTY) }

internal fun previewSession(sample: Sample) = sampleSession(sample) { delay, action ->
    Handler(Looper.getMainLooper()).postDelayed({ action() }, delay)
}
