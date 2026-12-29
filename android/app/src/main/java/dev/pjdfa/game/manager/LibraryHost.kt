package dev.pjdfa.game.manager

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import dev.pjdfa.game.*
import kotlinx.serialization.json.*

// 只在打开管理器时创建，转屏和重进页面共用同一批工作。
internal class LibraryHost(private val app: Context) {
    private val trial = entryTrial(app.filesDir)
    private val readOnly = trial != null && trial.baseRoot(app.filesDir) == app.filesDir
    private val api = deviceLibrary(app)
    val session = LibrarySession(if (readOnly) null else api, initiallyPreparing = !readOnly)
    private var opened = readOnly
    val launch = LaunchRequest()
    var finish: ((Entry, String?) -> Unit)? = null
    var failure: String? = null
        private set

    fun open(playing: Boolean = false) {
        if (opened) return session.reopenIfIdle(playing)
        opened = true
        session.open()
    }

    fun prepare(request: Prepare) {
        val id = launch.begin()
        opened = true
        failure = null
        session.preparing = true
        val operation = when {
            request.buildBase -> "device-base"
            request.cleanup -> "device-open"
            else -> "device-reapply"
        }
        call(operation) { error ->
            failure = error
            opened = readOnly
            session.preparing = false
            if (!launch.current(id)) {
                open()
                return@call
            }
            val visible = finish
            if (visible != null) visible(request.entry, error)
            else if (error == null) notifyReady(request.entry) else session.saved(error)
        }
    }

    private fun call(name: String, done: (String?) -> Unit) {
        if (readOnly) return done("入口验收需要预先部署原版底。")
        api.call(name, JsonObject(emptyMap()), {}) { response ->
            val error = response["error"]?.jsonObject?.string("message")
            val opened = response["ok"]?.jsonObject
            val messages = opened?.array("messages").orEmpty().map { it.jsonPrimitive.content }
            done(error ?: messages.takeIf { it.isNotEmpty() }?.joinToString("\n"))
        }
    }

    fun notifyReady(entry: Entry) {
        val manager = app.getSystemService(NotificationManager::class.java)!!
        val channel = "manager_ready"
        manager.createNotificationChannel(NotificationChannel(channel, app.getString(R.string.work_channel),
            NotificationManager.IMPORTANCE_DEFAULT))
        val intent = Intent(app, MainActivity::class.java)
        if (entry == Entry.WITHOUT_MODS) intent.action = MainActivity.WITHOUT_MODS
        val pending = PendingIntent.getActivity(app, 0, intent, PendingIntent.FLAG_IMMUTABLE)
        val notice = Notification.Builder(app, channel).setSmallIcon(android.R.drawable.stat_sys_download_done)
            .setContentTitle(app.getString(R.string.app_name)).setContentText(app.getString(R.string.manager_ready))
            .setContentIntent(pending).setAutoCancel(true).build()
        manager.notify(2002, notice)
    }
}
