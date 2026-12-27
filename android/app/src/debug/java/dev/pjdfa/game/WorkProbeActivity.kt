package dev.pjdfa.game

import android.app.Activity
import android.app.ActivityManager
import android.content.Intent
import android.os.Bundle
import android.os.Process
import android.os.SystemClock
import android.view.Gravity
import android.view.WindowManager
import android.widget.TextView
import dev.pjdfa.game.work.WorkClient
import dev.pjdfa.game.work.WorkResult
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

// 只从应用私有目录领一次请求，不接受 Intent 提供的路径或操作。
class WorkProbeActivity : Activity() {
    private val root by lazy { File(filesDir, "work-probe") }
    private val client by lazy { WorkClient(applicationContext) }
    private val jobs = mutableMapOf<Int, String>()
    private val cancellations = mutableMapOf<Int, Long>()

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        setContentView(TextView(this).apply {
            gravity = Gravity.CENTER
            text = "正在用自制包验证导入服务\n${getString(R.string.work_advice)}"
        })
        dispatch()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        dispatch()
    }

    private fun dispatch() {
        val input = File(root, "request.json")
        if (!input.isFile) return
        val request = JSONObject(input.readText())
        check(input.delete())
        val id = request.getInt("id")
        val operation = request.getString("operation")
        val start = SystemClock.elapsedRealtimeNanos()
        val events = JSONArray()

        fun complete(result: WorkResult) {
            val end = SystemClock.elapsedRealtimeNanos()
            val meta = JSONObject().put("owner", Process.myPid()).put("pid", result.pid)
                .put("version", result.version).put("viaFile", result.viaFile)
                .put("elapsedNs", end - start).put("events", events)
            cancellations.remove(id)?.let { meta.put("cancelNs", end - it) }
            File(root, "$id.reply").writeBytes(result.response)
            val temp = File(root, "$id.part")
            temp.writeText(meta.toString())
            check(temp.renameTo(File(root, "$id.json")))
        }

        when (operation) {
            "finish" -> finishAndRemoveTask()
            "kill-worker" -> {
                // 只结束本包的工作进程，调试请求不接收任意进程号。
                val worker = getSystemService(ActivityManager::class.java).runningAppProcesses.single {
                    it.uid == Process.myUid() && it.processName == "$packageName:work"
                }
                Process.killProcess(worker.pid)
            }
            "cancel" -> {
                val target = request.getInt("target")
                cancellations[target] = SystemClock.elapsedRealtimeNanos()
                client.cancel(jobs.getValue(target))
            }
            "recover" -> client.recover { result -> result?.let { complete(it) } }
            "device-import", "device-list", "debug-trap", "debug-wait" -> {
                val params = JSONObject()
                    .put("mods", File(filesDir, "mods").path)
                    .put("base", File(root, "base").path)
                if (operation != "device-list") {
                    val name = if (request.optBoolean("large")) "large.zip" else "pack.zip"
                    params.put("source", File(root, name).path)
                        .put("media", File(root, "media").path)
                        .put("available", if (request.optBoolean("noSpace")) 0L else filesDir.usableSpace)
                        .put("imported", "2026-12-27T00:00:00Z")
                }
                if (operation.startsWith("debug-")) {
                    File(filesDir, "mods/tmp/debug-stage").delete()
                    params.put("stage", request.getString("stage"))
                    if (operation == "debug-wait") params.put("seconds", request.getInt("seconds"))
                }
                jobs[id] = client.submit(
                    operation, params.toString().toByteArray(), request.optBoolean("automatic"),
                    progress = { event ->
                        events.put(JSONArray().put(event.stage).put(event.done).put(event.total)
                            .put(event.written).put(SystemClock.elapsedRealtimeNanos() - start))
                    },
                    complete = ::complete
                )
            }
        }
    }
}
