package dev.pjdfa.game

import android.content.Context
import android.media.AudioDeviceInfo
import android.media.AudioManager
import android.widget.CheckBox

// 外放改走单声道的通话输出，默认关闭，下次启动游戏时生效。
internal class LowLatencySetting(private val context: Context) {
    private val settings = context.getSharedPreferences("play", Context.MODE_PRIVATE)
    private val enabled get() = settings.getBoolean("low_latency", false)

    // 运行层收到外放的设备号才会换输出。
    fun speaker(): Int? = if (!enabled) null else
        context.getSystemService(AudioManager::class.java)!!.getDevices(AudioManager.GET_DEVICES_OUTPUTS)
            .firstOrNull { it.type == AudioDeviceInfo.TYPE_BUILTIN_SPEAKER }?.id

    fun view() = CheckBox(context).apply {
        setText(R.string.manager_low_latency)
        isChecked = enabled
        setOnCheckedChangeListener { _, checked ->
            settings.edit().putBoolean("low_latency", checked).apply()
        }
    }
}
