package dev.pjdfa.game

import android.app.Activity
import android.os.Bundle
import android.util.Log
import android.view.Gravity
import android.widget.TextView
import android.widget.Toast
import dev.pjdfa.game.work.WorkClient
import java.io.IOException
import org.json.JSONObject
import kotlin.concurrent.thread

class MainActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val message = TextView(this).apply {
            gravity = Gravity.CENTER
            text = "正在核对启动文件…"
        }
        setContentView(message)
        val client = WorkClient(this)
        thread(name = "check-generated") {
            val previous = client.previous()
            val status = checkGame()
            runOnUiThread {
                if (isFinishing || isDestroyed) return@runOnUiThread
                if (previous != null) {
                    val error = JSONObject(previous.response.decodeToString()).getJSONObject("error")
                    Toast.makeText(this, error.getString("message"), Toast.LENGTH_LONG).show()
                }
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

    private fun checkGame(): GameStatus = try {
        val history = GameHistory(this)
        if (!history.running()) {
            history.archive.recover()
            // 下一次装载会轮换日志，故障详情在主进程读取。
            val failure = history.lastFailure()
            if (BuildConfig.DEBUG && failure != null) Log.i("GameSession", failure.message)
        }
        inspectGame(getExternalFilesDir(null))
    } catch (error: IOException) {
        Unavailable("检查存档失败，${error.message.orEmpty()}")
    }
}
