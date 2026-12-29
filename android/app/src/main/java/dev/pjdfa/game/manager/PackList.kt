package dev.pjdfa.game.manager

import android.app.AlertDialog
import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.drawable.ColorDrawable
import android.os.SystemClock
import android.text.SpannableStringBuilder
import android.text.style.ForegroundColorSpan
import android.view.*
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.*
import dev.pjdfa.game.R
import kotlin.math.abs
import kotlin.math.roundToInt

// 最多可同时看见多少行，取第一行只剩 1 像素、后面每行刚露头的情况。
internal fun sparePackRows(height: Int, rowHeight: Int, divider: Int, visible: Int, total: Int): Int {
    val peak = 1 + (height + rowHeight - 2) / (rowHeight + divider)
    return (minOf(peak, total) - visible).coerceAtLeast(0)
}

internal class PackList(
    context: Context, header: View, private val session: LibrarySession, private val open: (String) -> Unit,
) : ListView(context) {
    private val rows = Rows()
    private val rowHeight = context.dp(82)
    private var spares: ArrayDeque<PackRow>? = null
    private val slop = ViewConfiguration.get(context).scaledTouchSlop
    private val edge = context.dp(52)
    private var pressed: PackRow? = null
    private var down = 0f
    private var grip = false
    private var lift: Lift? = null

    init {
        divider = ColorDrawable(LINE)
        dividerHeight = context.dp(1)
        setSelector(android.R.color.transparent)
        cacheColorHint = Color.TRANSPARENT
        addHeaderView(header, null, false)
        adapter = rows
    }

    fun show(packs: List<Pack>) {
        if (rows.packs === packs && rows.editable == session.canEdit) return
        if (lift != null) release(commit = false)
        rows.packs = packs
        rows.editable = session.canEdit
        rows.notifyDataSetChanged()
    }

    override fun onLayout(changed: Boolean, left: Int, top: Int, right: Int, bottom: Int) {
        super.onLayout(changed, left, top, right, bottom)
        // 页头滚出后，屏幕能多放几行。首屏画完再备好空行，只在系统没有回收行时取用。
        if (spares != null || firstVisiblePosition != 0 || childCount == 0) return
        val visible = childCount - headerViewsCount
        val extra = sparePackRows(height, rowHeight, dividerHeight, visible, rows.count)
        if (extra > 0) {
            val ready = ArrayDeque<PackRow>(extra)
            spares = ready
            post { repeat(extra) { ready.addLast(PackRow()) } }
        }
    }

    // 在列表层持有触点与浮起的副本。原行滚出屏幕交还复用池，拖动仍能继续。
    override fun dispatchTouchEvent(event: MotionEvent): Boolean {
        val y = event.y
        when (event.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                down = y
                val position = pointToPosition(event.x.toInt(), y.toInt()) - firstVisiblePosition
                pressed = getChildAt(position) as? PackRow
                grip = event.x < context.dp(48)
            }
            MotionEvent.ACTION_MOVE -> {
                val row = pressed
                if (lift == null && row != null && grip && abs(y - down) > slop) {
                    begin(row)
                }
                lift?.let { move(it, y); return true }
            }
            MotionEvent.ACTION_CANCEL, MotionEvent.ACTION_UP -> {
                pressed = null
                if (lift != null) {
                    release(commit = event.actionMasked == MotionEvent.ACTION_UP)
                    return true
                }
            }
        }
        return lift != null || super.dispatchTouchEvent(event)
    }

    override fun onDetachedFromWindow() {
        if (lift != null) release(commit = false)
        super.onDetachedFromWindow()
    }

    private class Lift(val row: PackRow, val start: Int, var y: Float, val grab: Float) {
        var target = start
    }

    private fun begin(source: PackRow) {
        if (!rows.editable) return
        val now = SystemClock.uptimeMillis()
        val cancel = MotionEvent.obtain(now, now, MotionEvent.ACTION_CANCEL, 0f, down, 0)
        super.dispatchTouchEvent(cancel)
        cancel.recycle()
        performHapticFeedback(HapticFeedbackConstants.LONG_PRESS)
        parent.requestDisallowInterceptTouchEvent(true)
        val ghost = PackRow().apply {
            bind(source.index, source.pack)
            background = context.panel(RAISED)
            elevation = context.dp(7).toFloat()
            measure(MeasureSpec.makeMeasureSpec(source.width, MeasureSpec.EXACTLY),
                MeasureSpec.makeMeasureSpec(source.height, MeasureSpec.EXACTLY))
            layout(0, 0, source.width, source.height)
            translationY = source.top.toFloat()
        }
        overlay.add(ghost)
        lift = Lift(ghost, source.index, down, down - source.top)
        rows.notifyDataSetChanged()
        postOnAnimation(scrollEdge)
    }

    private fun move(drag: Lift, y: Float) {
        drag.y = y
        drag.row.translationY = (y - drag.grab).coerceIn(0f, (height - drag.row.height).coerceAtLeast(0).toFloat())
        val child = (0 until childCount).firstOrNull { getChildAt(it).bottom > y } ?: childCount - 1
        val index = (firstVisiblePosition + child - headerViewsCount).coerceIn(0, rows.packs.lastIndex)
        if (drag.target != index) {
            drag.target = index
            rows.notifyDataSetChanged()
        }
    }

    private val scrollEdge = object : Runnable {
        override fun run() {
            val drag = lift ?: return
            val pressure = when {
                drag.y < edge -> drag.y - edge
                drag.y > height - edge -> drag.y - height + edge
                else -> 0f
            }
            val step = (pressure / edge).coerceIn(-1f, 1f) * context.dp(9)
            if (step != 0f && canScrollList(if (step < 0) -1 else 1)) {
                scrollListBy(step.roundToInt())
                move(drag, drag.y)
            }
            postOnAnimation(this)
        }
    }

    private fun release(commit: Boolean) {
        val drag = lift!!
        lift = null
        removeCallbacks(scrollEdge)
        overlay.remove(drag.row)
        parent?.requestDisallowInterceptTouchEvent(false)
        if (commit && drag.start != drag.target) {
            session.move(drag.row.pack.id, rows.packs[drag.target].id)
        } else {
            rows.notifyDataSetChanged()
        }
    }

    private inner class Rows : BaseAdapter() {
        var packs = emptyList<Pack>()
        var editable = false
        override fun getCount() = packs.size
        override fun getItem(position: Int) = packs[position]
        override fun getItemId(position: Int) = position.toLong()
        override fun getView(position: Int, recycled: View?, parent: ViewGroup): View {
            val row = recycled as? PackRow ?: spares?.removeFirstOrNull() ?: PackRow()
            val drag = lift
            row.alpha = if (drag?.target == position) 0f else 1f
            val index = if (drag == null) position else dragSource(drag.start, drag.target, position)
            row.bind(position, packs[index])
            return row
        }
    }

    private inner class PackRow : LinearLayout(this@PackList.context) {
        private val number = context.words("", 11, SOFT)
        private val handle = context.column()
        private val title = context.words("", 16, bold = true).apply { limit() }
        private val size = context.words("", 12, SOFT)
        private val tags = context.words("", 12, SOFT).apply { limit() }
        private val attention = context.words("", 12, GOLD).apply { limit() }
        private val toggle = Switch(context)
        lateinit var pack: Pack
        var index = 0

        init {
            gravity = Gravity.CENTER_VERTICAL
            // 两层横排都垂直居中。跳过对权重子项的基线预量，直接按分到的宽度测量。
            isBaselineAligned = false
            minimumHeight = rowHeight
            background = context.press(PANEL, 0)
            setPadding(0, context.dp(7), context.dp(5), context.dp(7))
            handle.gravity = Gravity.CENTER
            handle.background = context.press(0)
            handle.place(number, WRAP_CONTENT)
            handle.place(ImageView(context).apply {
                setImageResource(R.drawable.manager_grip)
                imageTintList = ColorStateList.valueOf(SOFT)
            }, 20, 20)
            handle.setOnClickListener { menu(handle, pack) }
            place(handle, 48, 56)
            val body = context.column()
            val primary = context.row().apply { isBaselineAligned = false }
            primary.place(title, 0, weight = 1f)
            primary.place(size, WRAP_CONTENT, left = 6)
            body.place(primary)
            body.place(tags, top = 3)
            body.place(attention, top = 1)
            place(body, 0, weight = 1f)
            val on = arrayOf(intArrayOf(android.R.attr.state_checked), intArrayOf())
            toggle.thumbTintList = ColorStateList(on, intArrayOf(MINT, SOFT))
            toggle.trackTintList = ColorStateList(on, intArrayOf(0xff267e77.toInt(), 0xff53627a.toInt()))
            toggle.showText = false
            toggle.gravity = Gravity.CENTER
            place(toggle, 54, 52, left = 4)
            setOnClickListener { open(pack.id) }
            setOnLongClickListener {
                if (pressed == this) begin(this) else menu(handle, pack)
                true
            }
        }

        fun bind(position: Int, item: Pack) {
            index = position
            pack = item
            number.text = (position + 1).toString()
            title.text = item.name
            title.setTextColor(if (item.enabled) PAPER else SOFT)
            size.text = context.sizeOf(item.bytes)
            tags.text = SpannableStringBuilder().apply {
                for (type in item.labels) {
                    if (isNotEmpty()) append("  ·  ")
                    append(context.getString(type.label()), ForegroundColorSpan(if (item.enabled) type.color() else SOFT), 0)
                }
            }
            attention.text = item.summary
            attention.visibility = if (item.summary.isBlank()) GONE else VISIBLE
            handle.contentDescription = context.getString(R.string.manager_drag, position + 1, item.name)
            handle.isEnabled = rows.editable
            toggle.isEnabled = rows.editable
            toggle.contentDescription = context.getString(R.string.manager_switch, item.name)
            toggle.setOnCheckedChangeListener(null)
            toggle.isChecked = item.enabled
            toggle.setOnCheckedChangeListener { _, checked -> session.enable(item.id, checked) }
            toggle.jumpDrawablesToCurrentState()
        }
    }

    private fun menu(anchor: View, pack: Pack) {
        if (!session.canEdit) return
        val all = session.library!!.packs
        val popup = PopupMenu(context, anchor)
        fun entry(label: Int, enabled: Boolean, click: () -> Unit) {
            popup.menu.add(label).apply {
                isEnabled = enabled
                setOnMenuItemClickListener { click(); true }
            }
        }
        entry(R.string.manager_top, all.first().id != pack.id) {
            session.move(pack.id, all.first().id)
            setSelection(0)
        }
        entry(R.string.manager_bottom, all.last().id != pack.id) {
            session.move(pack.id, all.last().id)
            setSelection(count - 1)
        }
        entry(R.string.manager_delete, !session.busy) {
            AlertDialog.Builder(context).setTitle(R.string.manager_delete)
                .setMessage(context.getString(R.string.manager_remove, pack.name))
                .setNegativeButton(R.string.manager_cancel, null)
                .setPositiveButton(R.string.manager_delete) { _, _ -> session.delete(pack.id) }
                .show()
        }
        popup.show()
    }
}
