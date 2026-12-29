package dev.pjdfa.game.manager

import android.app.Activity
import android.content.res.ColorStateList
import android.text.Editable
import android.text.TextWatcher
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputMethodManager
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.ScrollView
import dev.pjdfa.game.Entry
import dev.pjdfa.game.Manage
import dev.pjdfa.game.R

internal class LibraryScreen(
    private val activity: Activity,
    private val session: LibrarySession,
    private val launch: Manage,
    private val playing: Boolean,
    private val enter: (Entry) -> Unit,
    private val tools: () -> Unit,
    private val importMod: () -> Unit,
) {
    private val cursor = session.cursor
    private val pages = FrameLayout(activity)
    private val root = activity.column()
    private val top = activity.row()
    private val plans = PlanPicker(activity, session)
    private val controls = Dashboard(activity, session, launch, playing, enter, plans::show)
    private val heading = activity.column()
    private val caption = activity.row()
    private val count = activity.words("", 14, bold = true)
    private val add = activity.action(R.string.manager_import, RAISED, MINT, click = importMod)
    private val placeholder = activity.column()
    private val list = PackList(activity, heading, session, ::detail)
    private var side: ScrollView? = null
    private var detail: PackDetail? = null
    private val redraw = { refresh() }
    private var withSearch = false
    private var canStart = false

    fun show() = with(activity) {
        top.setPadding(dp(16), dp(4), dp(4), dp(4))
        root.place(top, height = 64)
        val body = row()
        if (wide) {
            side = scroller(controls.view)
            body.place(side!!, 0, MATCH_PARENT, 0.39f)
        } else {
            heading.place(controls.view)
        }
        caption.pad(14, 6)
        caption.place(count, 0, weight = 1f)
        caption.place(words(getString(R.string.manager_order), 12, SOFT), WRAP_CONTENT, left = 4)
        caption.place(add, WRAP_CONTENT, left = 8)
        heading.place(caption)
        heading.place(placeholder)
        body.place(list, 0, MATCH_PARENT, 0.61f)
        root.place(body, height = 0, weight = 1f)
        session.changed = redraw
        bar(keyboard = false)
        refresh()
        pages.addView(root)
        present(pages)
        list.setSelectionFromTop(cursor.list.index, cursor.list.top)
        val pack = session.library?.packs?.find { it.id == cursor.detail }
        side?.let { scroll -> scroll.post { scroll.scrollTo(0, cursor.dashboardScroll) } }
        if (pack != null) open(pack)
    }

    fun remember() {
        val page = detail
        if (page != null) page.remember() else {
            cursor.list = list.position()
            side?.let { cursor.dashboardScroll = it.scrollY }
        }
    }

    fun detach() {
        plans.dismiss()
        if (session.changed === redraw) session.changed = null
    }

    fun back(): Boolean {
        if (detail != null) {
            detail = null
            cursor.open(null)
            pages.removeViewAt(1)
            root.visibility = View.VISIBLE
            refresh()
            list.setSelectionFromTop(cursor.list.index, cursor.list.top)
        } else if (cursor.searching) {
            search(false)
        } else return false
        return true
    }

    private fun detail(id: String) {
        hideKeyboard()
        remember()
        cursor.open(id)
        open(session.library!!.packs.first { it.id == id })
    }

    private fun open(pack: Pack) {
        val page = PackDetail(activity, pack, cursor) { back() }
        detail = page
        root.visibility = View.GONE
        pages.addView(page.view())
    }

    private fun bar(keyboard: Boolean) = with(activity) {
        top.removeAllViews()
        if (cursor.searching) {
            top.place(icon(R.drawable.manager_back, R.string.manager_back) { search(false) }, 48, 48)
            val field = searchField()
            top.place(field, 0, weight = 1f)
            top.place(icon(R.drawable.manager_close, R.string.manager_clear) { field.setText("") }, 48, 48)
            if (keyboard) field.post {
                field.requestFocus()
                getSystemService(InputMethodManager::class.java)?.showSoftInput(field, InputMethodManager.SHOW_IMPLICIT)
            }
        } else {
            top.place(ImageView(this).apply {
                setImageResource(R.drawable.manager_wave)
                imageTintList = ColorStateList.valueOf(MINT)
            }, 25, 25)
            val title = column()
            title.place(words(getString(R.string.mod_manager), 22, bold = true).apply {
                isAccessibilityHeading = true
                limit()
                setAutoSizeTextTypeUniformWithConfiguration(13, 22, 1, TypedValue.COMPLEX_UNIT_SP)
            })
            if (launch.reason == null) {
                title.place(words(getString(if (playing) R.string.manager_playing else R.string.manager_stopped), 11, SOFT)
                    .apply { limit(2) })
            }
            top.place(title, 0, weight = 1f, left = 9)
            canStart = playing || !session.busy
            if (launch.reason == null || playing) {
                top.place(action(if (playing) R.string.manager_return else R.string.manager_start, MINT, INK, canStart) {
                    enter(if (playing) Entry.ICON else Entry.RETRY)
                }, WRAP_CONTENT, left = 6)
            }
            withSearch = session.library?.packs?.isNotEmpty() == true
            if (withSearch) {
                top.place(icon(R.drawable.manager_search, R.string.manager_filter) { search(true) }, 48, 48)
            }
            top.place(icon(R.drawable.manager_settings, R.string.manager_tools, tools), 48, 48)
        }
    }

    private fun search(active: Boolean) {
        if (active) remember() else hideKeyboard()
        cursor.search(active)
        bar(keyboard = active)
        refresh()
        list.setSelectionFromTop(cursor.list.index, cursor.list.top)
    }

    private fun searchField() = EditText(activity).apply {
        isSingleLine = true
        imeOptions = EditorInfo.IME_ACTION_SEARCH
        textSize = 16f
        setHint(R.string.manager_query)
        setHintTextColor(SOFT)
        setTextColor(PAPER)
        background = context.panel(PANEL)
        pad(12, 10)
        setText(cursor.query)
        setSelection(length())
        setOnEditorActionListener { _, _, _ -> hideKeyboard(); true }
        addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) {}
            override fun afterTextChanged(s: Editable?) {}
            override fun onTextChanged(s: CharSequence, start: Int, before: Int, count: Int) {
                cursor.query = s.toString()
                results()
                list.setSelection(0)
            }
        })
    }

    private fun hideKeyboard() {
        activity.getSystemService(InputMethodManager::class.java)?.hideSoftInputFromWindow(top.windowToken, 0)
    }

    private fun refresh() {
        pages.keepScreenOn = session.busy
        if (detail != null) return
        if (!cursor.searching && (withSearch != (session.library?.packs?.isNotEmpty() == true) ||
                canStart != (playing || !session.busy))) bar(false)
        controls.update()
        controls.view.visibility = if (cursor.searching && !activity.wide) View.GONE else View.VISIBLE
        results()
    }

    private fun results() = with(activity) {
        val library = session.library
        val visible = library?.search(cursor.query).orEmpty()
        list.show(visible)
        add.isEnabled = session.canImport
        add.alpha = if (add.isEnabled) 1f else 0.5f
        add.visibility = if (cursor.searching) View.GONE else View.VISIBLE
        caption.visibility = if (visible.isNotEmpty()) View.VISIBLE else View.GONE
        placeholder.visibility = if (visible.isEmpty()) View.VISIBLE else View.GONE
        placeholder.removeAllViews()
        when {
            session.preparing -> empty(R.string.manager_preparing)
            library == null -> empty(R.string.manager_unavailable)
            library.preparing -> empty(R.string.manager_preparing)
            library.packs.isEmpty() -> empty(R.string.manager_empty)
            visible.isEmpty() -> empty(R.string.manager_none)
            else -> count.text = if (cursor.query.isBlank())
                getString(R.string.manager_count, library.enabled, library.packs.size)
            else getString(R.string.manager_matches, visible.size)
        }
    }

    private fun empty(message: Int) = with(activity) {
        placeholder.gravity = Gravity.CENTER_HORIZONTAL
        placeholder.pad(18, if (wide) 18 else 42)
        if (message == R.string.manager_preparing) {
            placeholder.place(android.widget.ProgressBar(this).apply {
                indeterminateTintList = ColorStateList.valueOf(MINT)
            }, 36, 36)
        } else {
            placeholder.place(ImageView(this).apply {
                setImageResource(R.drawable.manager_album)
                imageTintList = ColorStateList.valueOf(MINT)
                background = panel(0xff183c42.toInt(), 24)
                pad(17, 17)
            }, 76, 76)
        }
        placeholder.place(words(getString(message), 19, bold = true), WRAP_CONTENT, top = 14)
        if (message == R.string.manager_empty) {
            placeholder.place(words(getString(R.string.manager_hint), 14, SOFT), WRAP_CONTENT, top = 7)
            placeholder.place(action(R.string.manager_import, MINT, INK, session.canImport, importMod), WRAP_CONTENT, top = 20)
        }
    }
}
