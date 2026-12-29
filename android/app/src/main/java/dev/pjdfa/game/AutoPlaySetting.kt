package dev.pjdfa.game

import android.content.Context
import android.widget.CheckBox

// 管理页只控制判定模式，选项在下次启动游戏时生效。
internal class AutoPlaySetting(private val context: Context) {
    private val settings = context.getSharedPreferences("play", Context.MODE_PRIVATE)
    private val enabled get() = settings.getBoolean("autoplay", false)

    fun mode() = if (enabled) GameMode.TEST else GameMode.NORMAL

    fun view() = CheckBox(context).apply {
        setText(R.string.manager_auto)
        isChecked = enabled
        setOnCheckedChangeListener { _, checked ->
            settings.edit().putBoolean("autoplay", checked).apply()
        }
    }
}
