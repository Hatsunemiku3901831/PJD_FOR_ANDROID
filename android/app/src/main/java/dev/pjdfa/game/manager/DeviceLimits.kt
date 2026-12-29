package dev.pjdfa.game.manager

import android.media.MediaCodecInfo
import android.media.MediaCodecList
import android.media.MediaFormat
import kotlinx.serialization.json.*

internal data class Avc(val width: Int, val height: Int, val pixels: Long)

internal fun libraryLimits(codec: Avc?) = buildJsonObject {
    val avc = codec ?: Avc(1920, 1080, 1920L * 1080 * 60)
    putJsonObject("h264") {
        put("width", avc.width)
        put("height", avc.height)
        put("pixelsPerSecond", avc.pixels)
    }
    putJsonObject("vp9") { put("width", 3840); put("height", 2160) }
    put("movieBytes", 512 shl 20)
    put("bytes", 220_000_000)
    put("stages", 37)
    put("auth3d", 256)
    put("atlasBytes", 192 shl 20)
}

private val limits by lazy {
    val decoder = MediaCodecList(MediaCodecList.REGULAR_CODECS).codecInfos.firstOrNull {
        !it.isEncoder && MediaFormat.MIMETYPE_VIDEO_AVC in it.supportedTypes
    }
    libraryLimits(decoder?.let { avcCapacity(it) })
}

internal fun deviceLimits(): JsonObject = limits

private fun avcCapacity(decoder: MediaCodecInfo): Avc? = try {
    decoder.getCapabilitiesForType(MediaFormat.MIMETYPE_VIDEO_AVC).videoCapabilities?.let {
        val width = it.supportedWidths.upper
        val height = it.getSupportedHeightsFor(width).upper
        Avc(width, height, (width.toLong() * height * it.getSupportedFrameRatesFor(width, height).upper).toLong())
    }
} catch (_: IllegalArgumentException) {
    null
}
