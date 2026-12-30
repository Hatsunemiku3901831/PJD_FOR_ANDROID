package dev.pjdfa.game.manager

import android.content.Context
import android.graphics.drawable.ColorDrawable
import android.view.View
import android.view.ViewGroup
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.BaseAdapter
import android.widget.LinearLayout
import android.widget.ListView
import android.widget.ScrollView
import dev.pjdfa.game.R

internal class PackDetail(
    private val context: Context,
    private val pack: Pack,
    private val cursor: LibraryCursor,
    private val close: () -> Unit,
) {
    private val rows = ListView(context)
    private var left: ScrollView? = null

    fun view(): View = with(context) {
        val heading = row()
        heading.place(icon(R.drawable.manager_back, R.string.manager_back, close), 48, 48)
        heading.place(words(getString(R.string.manager_detail), 19, bold = true), 0, weight = 1f)
        val status = if (pack.enabled) R.string.manager_on else R.string.manager_off
        heading.place(words(getString(status), 14, if (pack.enabled) MINT else SOFT).apply { pad(14, 0) }, WRAP_CONTENT)
        val header = column()
        val content = row()
        if (wide) {
            val summary = scroller(summary())
            left = summary
            content.place(summary, 0, -1, 0.41f)
            summary.post { summary.scrollTo(0, cursor.summaryScroll) }
        } else {
            header.place(summary())
        }
        header.place(words(getString(R.string.manager_contents), 16, bold = true).apply {
            pad(16, 13)
            isAccessibilityHeading = true
        })
        rows.divider = ColorDrawable(LINE)
        rows.dividerHeight = dp(1)
        rows.setSelector(android.R.color.transparent)
        rows.addHeaderView(header, null, false)
        rows.adapter = Parts()
        rows.setSelectionFromTop(cursor.parts.index, cursor.parts.top)
        content.place(rows, 0, -1, 0.59f)
        column().apply {
            place(heading, height = 56)
            place(content, height = 0, weight = 1f)
        }
    }

    fun remember() {
        cursor.parts = rows.position()
        left?.let { cursor.summaryScroll = it.scrollY }
    }

    private fun summary() = with(context) {
        val name = words(pack.name, 23, bold = true).apply { isAccessibilityHeading = true }
        val description = words(pack.description, 15).apply { setLineSpacing(dp(3).toFloat(), 1f) }
        val unknown = getString(R.string.manager_unknown)
        val card = column()
        card.pad(16, 12)
        card.place(name)
        card.place(words(getString(R.string.manager_author, pack.author.ifBlank { unknown }), 14, MINT), top = 8)
        card.place(words(getString(R.string.manager_version, pack.version.ifBlank { unknown }), 14, SOFT), top = 4)
        card.place(words(getString(R.string.manager_source, pack.source.ifBlank { unknown }), 14, SOFT), top = 4)
        card.place(words(sizeOf(pack.bytes), 14, SOFT), top = 4)
        if (pack.description.isNotBlank()) card.place(description, top = 12)
        val toggle = action(R.string.manager_expand, 0, MINT) { }
        fun fold(expanded: Boolean) {
            cursor.expanded = expanded
            name.limit(if (expanded) Int.MAX_VALUE else 2)
            description.limit(if (expanded) Int.MAX_VALUE else 3)
            toggle.setText(if (expanded) R.string.manager_fold else R.string.manager_expand)
        }
        fold(cursor.expanded)
        toggle.setOnClickListener { fold(!cursor.expanded) }
        if (!cursor.expanded) {
            toggle.visibility = View.GONE
            card.post {
                if (listOf(name, description).any { text ->
                    val layout = text.layout
                    layout != null && layout.lineCount > 0 && layout.getEllipsisCount(layout.lineCount - 1) > 0
                }) toggle.visibility = View.VISIBLE
            }
        }
        card.place(toggle, WRAP_CONTENT)
        for (note in pack.notes) card.place(words(note, 14, GOLD), top = 8)
        card
    }

    private inner class Parts : BaseAdapter() {
        override fun getCount() = pack.contents.size
        override fun getItem(position: Int) = pack.contents[position]
        override fun getItemId(position: Int) = position.toLong()
        override fun isEnabled(position: Int) = false
        override fun areAllItemsEnabled() = false
        override fun getView(position: Int, recycled: View?, parent: ViewGroup): View =
            (recycled as? PartRow ?: PartRow(context)).apply { bind(getItem(position)) }
    }

    private class PartRow(context: Context) : LinearLayout(context) {
        private val title = context.words("", 16, bold = true)
        private val status = context.words("", 14, bold = true)
        private val kind = context.words("", 13)
        private val info = context.words("", 13, SOFT)
        private val reason = context.words("", 14)

        init {
            pad(16, 13)
            orientation = VERTICAL
            setBackgroundColor(PANEL)
            val top = context.row()
            top.place(title, 0, weight = 1f)
            top.place(status, WRAP_CONTENT, left = 12)
            place(top)
            val summary = context.row()
            summary.place(kind, WRAP_CONTENT)
            summary.place(info, 0, weight = 1f, left = 12)
            place(summary, top = 4)
            place(reason, top = 6)
        }

        fun bind(item: Part) {
            val (state, tint) = when (item.status) {
                "ok" -> R.string.manager_ok to MINT
                "rejected" -> R.string.manager_missed to PINK
                "covered" -> R.string.manager_covered to GOLD
                "deferred" -> R.string.manager_deferred to GOLD
                else -> R.string.manager_off to SOFT
            }
            title.text = item.title
            status.setText(state)
            status.setTextColor(tint)
            kind.setText(item.type.label())
            kind.setTextColor(item.type.color())
            val previous = item.previousNumber
            info.text = listOfNotNull(
                previous?.let { context.getString(R.string.manager_original, it) },
                item.slot?.let {
                    val changed = item.type == Layer.SONG && previous != null
                    context.getString(if (changed) R.string.manager_changed_slot else R.string.manager_slot, it)
                },
            ).joinToString("  ·  ")
            reason.text = listOfNotNull(item.reason, item.notice).joinToString("\n")
            reason.setTextColor(if (item.status == "rejected") PINK else SOFT)
            reason.visibility = if (reason.text.isEmpty()) GONE else VISIBLE
        }
    }
}

internal fun ListView.position() = Position(firstVisiblePosition, getChildAt(0)?.top ?: 0)
