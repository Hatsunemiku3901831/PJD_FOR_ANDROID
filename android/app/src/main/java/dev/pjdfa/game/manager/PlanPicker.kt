package dev.pjdfa.game.manager

import android.app.Activity
import android.app.AlertDialog
import android.widget.EditText
import dev.pjdfa.game.R

internal class PlanPicker(private val context: Activity, private val session: LibrarySession) {
    private var dialog: AlertDialog? = null

    fun dismiss() {
        dialog?.dismiss()
        dialog = null
    }

    fun show() = with(context) {
        val data = session.library!!
        val options = column()
        options.pad(20, 8)
        for (name in data.plans) {
            val current = name == data.current
            options.place(action(R.string.manager_change_plan, if (current) MINT else RAISED,
                if (current) INK else PAPER) {
                dismiss()
                if (!current) session.switchPlan(name)
            }.apply { text = if (current) getString(R.string.manager_selected_plan, name) else name }, top = 8)
        }
        options.place(words(getString(R.string.manager_plan_hint), 14, SOFT), top = 20)
        options.place(action(R.string.manager_new_plan, enabled = !session.busy) {
            edit(data.current, copy = true)
        }, top = 8)
        val row = row()
        row.place(action(R.string.manager_rename_plan, enabled = !session.busy) {
            edit(data.current, copy = false)
        }, 0, weight = 1f)
        row.place(action(R.string.manager_delete_plan, RAISED, PINK, data.plans.size > 1 && !session.busy) {
            remove(data.current)
        }, 0, weight = 1f, left = 8)
        options.place(row, top = 8)
        dialog = AlertDialog.Builder(this).setTitle(R.string.manager_plans)
            .setView(scroller(options)).setNegativeButton(R.string.manager_close, null).show()
    }

    private fun edit(name: String, copy: Boolean) = with(context) {
        dismiss()
        val field = EditText(this).apply {
            setSingleLine()
            setHint(R.string.manager_plan_name)
            if (!copy) { setText(name); selectAll() }
        }
        val content = column().apply {
            pad(20, 8)
            place(field)
        }
        dialog = AlertDialog.Builder(this)
            .setTitle(if (copy) R.string.manager_new_plan else R.string.manager_rename_plan)
            .setView(content)
            .setNegativeButton(R.string.manager_cancel, null)
            .setPositiveButton(if (copy) R.string.manager_copy_plan else R.string.manager_rename_plan) { _, _ ->
                if (copy) session.copyPlan(field.text.toString())
                else session.renamePlan(name, field.text.toString())
            }.show()
    }

    private fun remove(name: String) = with(context) {
        dismiss()
        dialog = AlertDialog.Builder(this).setTitle(R.string.manager_delete_plan)
            .setMessage(getString(R.string.manager_remove_plan, name))
            .setNegativeButton(R.string.manager_cancel, null)
            .setPositiveButton(R.string.manager_delete_plan) { _, _ -> session.deletePlan(name) }
            .show()
    }
}
