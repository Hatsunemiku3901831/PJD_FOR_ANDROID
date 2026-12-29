package dev.pjdfa.game.manager

import android.app.Activity
import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.text.TextUtils
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.WindowInsets
import android.widget.Button
import android.widget.ImageButton
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import dev.pjdfa.game.R
import java.text.DecimalFormat
import kotlin.math.roundToInt

internal const val INK = 0xff0c1420.toInt()
internal const val PANEL = 0xff182537.toInt()
internal const val RAISED = 0xff263953.toInt()
internal const val PAPER = 0xfff0f6ff.toInt()
internal const val SOFT = 0xffb4c3d8.toInt()
internal const val MINT = 0xff65ead4.toInt()
internal const val GOLD = 0xffffcd7b.toInt()
internal const val PINK = 0xffffa8b6.toInt()
internal const val LILAC = 0xffc6b6ff.toInt()
internal const val LINE = 0xff35465e.toInt()

internal val Context.wide get() = resources.configuration.screenWidthDp >= 640
internal fun Context.dp(n: Int) = (n * resources.displayMetrics.density).roundToInt()
internal fun View.pad(x: Int, y: Int) = setPadding(context.dp(x), context.dp(y), context.dp(x), context.dp(y))

internal fun Context.panel(color: Int, radius: Int = 16) = GradientDrawable().apply {
    setColor(color)
    cornerRadius = dp(radius).toFloat()
}

internal fun Context.press(color: Int, radius: Int = 14) =
    RippleDrawable(ColorStateList.valueOf(0x385ce7d0), panel(color, radius), panel(PAPER, radius))

internal fun Context.column() = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
internal fun Context.row() = LinearLayout(this).apply { gravity = Gravity.CENTER_VERTICAL }

// 宽高为正时用 dp，其他值沿用安卓布局参数。
internal fun LinearLayout.place(
    child: View, width: Int = MATCH_PARENT, height: Int = WRAP_CONTENT, weight: Float = 0f,
    top: Int = 0, left: Int = 0,
) {
    addView(child, LinearLayout.LayoutParams(
        if (width > 0) context.dp(width) else width,
        if (height > 0) context.dp(height) else height, weight,
    ).apply { topMargin = context.dp(top); leftMargin = context.dp(left) })
}

internal fun Context.words(value: CharSequence, size: Int, tint: Int = PAPER, bold: Boolean = false) =
    TextView(this).apply {
        text = value
        textSize = size.toFloat()
        setTextColor(tint)
        if (bold) typeface = Typeface.DEFAULT_BOLD
        autoLinkMask = 0
        linksClickable = false
        isFallbackLineSpacing = true
    }

internal fun TextView.limit(lines: Int = 1) {
    maxLines = lines
    ellipsize = TextUtils.TruncateAt.END
}

internal fun Context.action(
    label: Int, fill: Int = RAISED, tint: Int = PAPER, enabled: Boolean = true, click: () -> Unit,
) = Button(this, null, 0).apply {
    setText(label)
    isAllCaps = false
    setTextColor(if (enabled) tint else SOFT)
    textSize = 14f
    typeface = Typeface.DEFAULT_BOLD
    gravity = Gravity.CENTER
    minimumHeight = dp(48)
    background = press(if (enabled) fill else RAISED)
    pad(12, 8)
    isEnabled = enabled
    setOnClickListener { click() }
}

internal fun Context.icon(image: Int, label: Int, click: () -> Unit) = ImageButton(this, null, 0).apply {
    setImageResource(image)
    contentDescription = getString(label)
    imageTintList = ColorStateList.valueOf(PAPER)
    background = press(0, 24)
    pad(12, 12)
    setOnClickListener { click() }
}

internal fun Context.scroller(child: View) = ScrollView(this).apply {
    isVerticalScrollBarEnabled = false
    addView(child)
}

@Suppress("DEPRECATION")
internal fun Activity.present(content: View) {
    window.setDecorFitsSystemWindows(false)
    val root = column().apply {
        background = GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM, intArrayOf(0xff112033.toInt(), INK))
        setOnApplyWindowInsetsListener { view, insets ->
            val area = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout() or WindowInsets.Type.ime())
            view.setPadding(area.left, area.top, area.right, area.bottom)
            insets
        }
        place(content, height = MATCH_PARENT)
    }
    setContentView(root)
}

internal fun Layer.label() = when (this) {
    Layer.SONG -> R.string.manager_song
    Layer.SCENE -> R.string.manager_scene
    Layer.COSTUME -> R.string.manager_costume
    Layer.RESOURCE -> R.string.manager_resource
}

internal fun Layer.color() = when (this) {
    Layer.SONG -> MINT
    Layer.SCENE -> LILAC
    Layer.COSTUME -> PINK
    Layer.RESOURCE -> GOLD
}

private val units = intArrayOf(R.string.manager_bytes, R.string.manager_kb, R.string.manager_mb, R.string.manager_gb)
private val amount by lazy { DecimalFormat("0.#") }

internal fun Context.sizeOf(bytes: Long): String {
    var size = bytes.toDouble()
    var unit = 0
    while (size >= 1024 && unit < units.lastIndex) {
        size /= 1024
        unit++
    }
    return getString(units[unit], amount.format(size))
}
