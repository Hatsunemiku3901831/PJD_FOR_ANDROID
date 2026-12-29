package dev.pjdfa.game

import android.app.Activity
import android.app.ActivityManager
import android.content.Intent
import android.os.Bundle
import android.os.Process
import android.os.SystemClock
import android.widget.TextView
import dev.pjdfa.game.manager.deviceLibrary
import dev.pjdfa.game.manager.deviceLimits
import dev.pjdfa.game.work.workError
import java.io.File
import java.io.IOException
import kotlinx.serialization.json.*

internal data class ProbeTask(val operation: String, val request: JsonObject)

// 每项只收界面会给的字段。库、工作目录、挂载编号、设备能力仍由正式调用方决定。
internal fun probeTask(inbox: File, text: String): ProbeTask {
    val doc = Json.parseToJsonElement(text).jsonObject
    val op = doc["operation"]?.jsonPrimitive?.content.orEmpty()
    val arguments = doc["request"]?.jsonObject ?: throw IllegalArgumentException("缺少请求")
    val fields = when (op) {
        "device-list", "device-apply", "device-base", "device-open", "device-reapply", "finish" -> emptySet()
        "device-enable", "device-disable", "device-delete" -> setOf("id")
        "device-order" -> setOf("order")
        "device-plan-copy", "device-plan-delete", "device-plan-switch" -> setOf("name")
        "device-plan-rename" -> setOf("name", "to")
        "cancel", "kill-worker" -> setOf("target")
        "device-import" -> setOf("source", "imported")
        else -> throw IllegalArgumentException("不支持的操作")
    }
    require(arguments.keys.all { it in fields }) { "不允许指定其他字段" }
    if (op != "device-import") return ProbeTask(op, arguments)
    val name = (arguments["source"] as? JsonPrimitive)?.takeIf { it.isString }?.content.orEmpty()
    require(name.isNotEmpty() && name != "." && name != ".." && '/' !in name && '\\' !in name) { "导入文件名有误" }
    val file = inbox.resolve(name)
    require(file.exists() && file.canonicalFile.parentFile == inbox.canonicalFile) { "导入源不在收件目录" }
    return ProbeTask(op, buildJsonObject {
        put("source", file.path)
        put("name", name)
        put("folder", file.isDirectory)
        arguments["imported"]?.let { put("imported", it) }
    })
}

class LibraryProbeActivity : Activity() {
    private val api by lazy { deviceLibrary(applicationContext) }
    private val jobs = mutableMapOf<Pair<Long, Int>, () -> Unit>()

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        setContentView(TextView(this).apply { text = "正在验收隔离的 MOD 库" })
        if (state == null) dispatch(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        dispatch(intent)
    }

    private fun dispatch(intent: Intent) {
        val session = intent.getLongExtra("session", 0)
        val step = intent.getIntExtra("step", 0)
        val trial = entryTrial(filesDir)
        if (trial == null || session <= 0 || step <= 0) {
            finishAndRemoveTask()
            return
        }
        val folder = trial.root.resolve("probe/$session").apply { mkdirs() }
        val key = session to step
        val output = folder.resolve("$step.json")
        if (output.exists() || key in jobs) return
        val start = SystemClock.elapsedRealtime()
        fun reply(response: JsonObject) {
            jobs.remove(key)
            val record = buildJsonObject {
                put("reply", response)
                put("startMs", start)
                put("elapsedMs", SystemClock.elapsedRealtime() - start)
                put("limits", deviceLimits())
            }
            val temp = folder.resolve("$step.part")
            temp.writeText(record.toString())
            check(temp.renameTo(output))
        }
        fun reject(message: String) = reply(Json.parseToJsonElement(workError("invalid", message).decodeToString()).jsonObject)
        val task = try {
            val root = requireNotNull(getExternalFilesDir(null)).resolve("manager-probe/$session")
            probeTask(root.resolve("input"), root.resolve("$step.json").readText())
        } catch (error: IllegalArgumentException) {
            return reject(error.message.orEmpty())
        } catch (error: IOException) {
            return reject("读取操作文件失败")
        }
        if (task.operation in setOf("device-base", "device-open") && trial.baseRoot(filesDir) == filesDir) {
            return reject("当前没有启用隔离底")
        }
        when (task.operation) {
            "finish" -> {
                if (jobs.isNotEmpty()) return reject("仍有未完成的任务")
                finishAndRemoveTask()
            }
            "cancel", "kill-worker" -> {
                val target = (task.request["target"] as? JsonPrimitive)?.intOrNull ?: return reject("目标编号有误")
                val cancel = jobs[session to target]
                    ?: return reject("找不到正在执行的请求")
                if (task.operation == "cancel") cancel() else {
                    val worker = getSystemService(ActivityManager::class.java).runningAppProcesses.orEmpty()
                        .singleOrNull { it.uid == Process.myUid() && it.processName == "$packageName:work" }
                        ?: return reject("工作进程已经退出")
                    Process.killProcess(worker.pid)
                }
            }
            else -> {
                val started = folder.resolve("$step.progress")
                val cancel = api.call(task.operation, task.request, { progress ->
                    started.appendText("${progress.stage}\t${progress.done}\t${progress.total}\n")
                }, ::reply)
                if (!output.exists()) jobs[key] = cancel
                return
            }
        }
        reply(buildJsonObject { putJsonObject("ok") {} })
    }
}
