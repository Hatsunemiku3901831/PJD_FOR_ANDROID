package dev.pjdfa.game.manager

import android.content.Context
import android.content.res.ColorStateList
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.LinearLayout
import android.widget.ProgressBar
import dev.pjdfa.game.Entry
import dev.pjdfa.game.Manage
import dev.pjdfa.game.R

internal class Dashboard(
    private val context: Context, private val session: LibrarySession,
    private val launch: Manage, private val playing: Boolean, private val enter: (Entry) -> Unit,
) {
    val view = context.column().apply { pad(14, 4) }

    fun update() {
        view.removeAllViews()
        if (launch.reason != null) view.place(problem(launch.reason), top = 6)
        val library = session.library
        if (library != null && !library.preparing) {
            view.place(plan(library), top = 6)
            if (library.warning != null) view.place(message(library.warning, GOLD), top = 10)
        }
        val status = session.status ?: return
        val panel = when (status) {
            is ActivityStatus.Applying -> progress(status)
            is ActivityStatus.Failure -> message(status.message, if (status.code == "cancelled") SOFT else PINK, true)
            is ActivityStatus.Save -> message(status.message, MINT, true)
            is ActivityStatus.Applied -> message(context.getString(
                if (playing) R.string.manager_restart else R.string.manager_applied,
            ), MINT, true)
        }
        view.place(panel, top = 10)
    }

    private fun problem(reason: String) = with(context) {
        val card = column()
        card.background = panel(0xff3c2c31.toInt())
        card.pad(12, 12)
        card.place(words(reason, 15, PINK, true).apply { accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE })
        val choices = row()
        for ((i, entry) in launch.actions(playing).withIndex()) {
            val text = when (entry) {
                Entry.WITHOUT_MODS -> R.string.manager_without
                Entry.ICON -> R.string.manager_return
                else -> R.string.manager_retry
            }
            val button = action(text, if (i == 0) PAPER else 0xff5a4148.toInt(), if (i == 0) INK else PAPER) {
                enter(entry)
            }
            choices.place(button, 0, weight = 1f, left = i * 8)
        }
        card.place(choices, top = 10)
        card
    }

    private fun plan(data: Library) = with(context) {
        val card = column()
        card.background = panel(PANEL, 20).apply { setStroke(dp(1), LINE) }
        card.pad(14, 14)
        val head = row()
        val scheme = column()
        scheme.place(words(getString(R.string.manager_current), 12, SOFT))
        scheme.place(words(data.current, 19, bold = true).apply { limit() }, top = 2)
        head.place(scheme, 0, weight = 1f)
        val apply = action(if (session.applying) R.string.manager_applying else R.string.manager_apply,
            GOLD, INK, session.canApply, session::apply)
        head.place(apply, WRAP_CONTENT, left = 6)
        card.place(head)
        if (data.pending && !session.applying) {
            card.place(words(getString(R.string.manager_pending), 13, GOLD, true), top = 5)
        }
        card.place(View(this).apply { setBackgroundColor(LINE) }, height = 1, top = 12)
        val metrics = row()
        metrics.place(balance(R.string.manager_songs, data.songSlots.toString(), data.shortage > 0), 0, weight = 1f)
        metrics.place(balance(R.string.manager_costumes, data.costumeSlots.toString()), 0, weight = 1f)
        metrics.place(balance(R.string.manager_space, sizeOf(data.freeBytes)), 0, weight = 1.2f)
        card.place(metrics, top = 10)
        card
    }

    private fun balance(title: Int, amount: String, warn: Boolean = false) = context.column().apply {
        gravity = Gravity.CENTER_HORIZONTAL
        place(context.words(amount, 16, if (warn) GOLD else PAPER, true), WRAP_CONTENT)
        place(context.words(context.getString(title), 12, SOFT), WRAP_CONTENT, top = 2)
    }

    private fun message(text: String, color: Int, dismiss: Boolean = false) = with(context) {
        row().apply {
            background = panel((color and 0xffffff) or 0x1c000000)
            place(words(text, 14, color).apply {
                pad(12, 11)
                accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
            }, 0, weight = 1f)
            if (dismiss) place(icon(R.drawable.manager_close, R.string.manager_close, session::dismiss), 48, 48)
        }
    }

    private fun progress(status: ActivityStatus.Applying) = with(context) {
        val event = status.progress
        val value = if (event == null || event.total <= 0) getString(R.string.manager_applying)
        else getString(R.string.manager_step, event.stage, event.done, event.total)
        val panel = row()
        val progress = column()
        progress.place(words(value, 14, MINT))
        progress.place(ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal).apply {
            progressTintList = ColorStateList.valueOf(MINT)
            isIndeterminate = event == null || event.total <= 0
            if (!isIndeterminate && event != null) {
                this.progress = (max * event.done.toDouble() / event.total).toInt()
            }
        })
        panel.place(progress, 0, weight = 1f)
        panel.place(action(R.string.manager_cancel, 0, SOFT) { session.cancelTask() }, WRAP_CONTENT)
        panel
    }
}
