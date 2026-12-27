package dev.pjdfa.game

import android.app.Activity
import android.os.Bundle
import android.view.Gravity
import android.widget.TextView
import kotlin.concurrent.thread

class MainActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val message = TextView(this).apply {
            gravity = Gravity.CENTER
            text = "正在核对启动文件…"
        }
        setContentView(message)
        thread(name = "check-generated") {
            val status = inspectGame(getExternalFilesDir(null))
            runOnUiThread {
                if (isFinishing || isDestroyed) return@runOnUiThread
                when (status) {
                    is Unavailable -> message.text = status.reason
                    is Ready -> {
                        startActivity(GameActivity.launch(this, status))
                        finish()
                    }
                }
            }
        }
    }
}
