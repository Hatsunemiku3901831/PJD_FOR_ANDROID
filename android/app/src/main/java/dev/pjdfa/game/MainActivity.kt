package dev.pjdfa.game

import android.app.Activity
import android.app.ActivityManager
import android.content.Intent
import android.os.Bundle
import android.widget.Toast
import dev.pjdfa.game.manager.ManagerPage
import dev.pjdfa.game.manager.SetupPage
import dev.pjdfa.game.manager.SetupSession
import dev.pjdfa.game.manager.deviceLibrary
import dev.pjdfa.game.manager.LibraryHost
import dev.pjdfa.game.manager.importSources
import dev.pjdfa.game.work.WorkClient
import java.io.IOException
import java.util.concurrent.Executors
import kotlin.system.exitProcess
import org.json.JSONObject

class MainActivity : Activity() {
    companion object {
        internal const val GAME_MENU = "dev.pjdfa.game.GAME_MENU"
        internal const val RECENTS = "dev.pjdfa.game.RECENTS"
        internal const val WITHOUT_MODS = "dev.pjdfa.game.WITHOUT_MODS"
        private var host: LibraryHost? = null

        // 重新打开快捷方式会重建界面。换档和下一次启动始终在同一条队列上。
        private val disk = Executors.newSingleThreadExecutor()
    }

    private val flow by lazy { LaunchFlow(applicationContext) }
    private val library get() = host ?: LibraryHost(applicationContext).also { host = it }
    private val manager by lazy {
        ManagerPage(this, { enter(it) }, ::transfer, flow.trial != null, library.session, flow.downloads) {
            showSetup(SetupSession(deviceLibrary(this), fromManager = true))
        }
    }
    private var setup: SetupSession? = null
    private var request = 0
    private var visible = false
    private var playing = false
    private var handedOff = false
    private var recovering = true
    private var started = false
    private val prepared: (Entry, String?) -> Unit = { entry, error ->
        enter(entry, preparationError = error)
    }

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        // Android 12 及以上保留启动画面，直到确定需要显示管理器。
        window.decorView.viewTreeObserver.addOnPreDrawListener { visible }
        val entry = intent.entry()
        if (state == null) host?.launch?.arrive(entry)
        val previous = lastNonConfigurationInstance as? SetupSession
        if (previous != null) showSetup(previous)
        else enter(if (state != null && entry == Entry.SHARE) Entry.SHORTCUT else entry, restoring = state != null)
        if (flow.trial != null && flow.trial.baseRoot(filesDir) == filesDir) {
            recovering = false
            return
        }
        // 内核中断后的核对可能要读整座库，独立于图标的快速检查。
        WorkClient(this).recover { previous ->
            previous?.let {
                val error = JSONObject(it.response.decodeToString()).getJSONObject("error")
                Toast.makeText(applicationContext, error.getString("message"), Toast.LENGTH_LONG).show()
            }
            recovering = false
            if (handedOff && isDestroyed && host?.session?.busy != true) exitProcess(0)
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        if (setup?.busy == true) return
        setIntent(intent)
        host?.launch?.arrive(intent.entry())
        enter(intent.entry())
    }

    private fun Intent.entry() = when (action) {
        "dev.pjdfa.game.MANAGE" -> Entry.SHORTCUT
        GAME_MENU -> Entry.GAME_MENU
        RECENTS -> Entry.RECENTS
        WITHOUT_MODS -> Entry.WITHOUT_MODS
        Intent.ACTION_VIEW, Intent.ACTION_SEND, Intent.ACTION_SEND_MULTIPLE -> Entry.SHARE
        else -> Entry.ICON
    }

    private fun enter(entry: Entry, restoring: Boolean = false, preparationError: String? = null) {
        if (!playing && host?.session?.busy == true && entry != Entry.SHARE) {
            showManager(Manage(), restoring = restoring)
            return
        }
        val from = intent
        val failure = preparationError ?: host?.failure?.takeIf { entry == Entry.WITHOUT_MODS }
        dispatch {
            val decision = flow.open(entry, failure)
            val page = decision.destination
            val link = if (from.action == Intent.ACTION_VIEW) from.dataString.orEmpty() else null
            val sources = if (page == ConfirmImport && link == null) importSources(from) else emptyList()
            return@dispatch display@{
                playing = decision.running
                if (!playing && host?.session?.busy == true && page != ConfirmImport) {
                    showManager(Manage(), restoring = restoring)
                    return@display
                }
                when (page) {
                    is Start -> if (started) startGame(page) else library.notifyReady(entry)
                    is Prepare -> {
                        if (!started) {
                            library.notifyReady(entry)
                            return@display
                        }
                        if (android.os.Build.VERSION.SDK_INT >= 33 &&
                            checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS) !=
                            android.content.pm.PackageManager.PERMISSION_GRANTED) {
                            requestPermissions(arrayOf(android.Manifest.permission.POST_NOTIFICATIONS), 5)
                        }
                        library.prepare(page)
                        showManager(Manage())
                    }
                    is Setup -> showSetup(SetupSession(deviceLibrary(this), upgrade = page.upgrade, fromManager = visible))
                    Resume -> resumeGame()
                    is Manage -> showManager(page, restoring = restoring)
                    ConfirmImport -> {
                        if (link != null) manager.install(link) else manager.confirm(sources)
                        showManager(Manage())
                    }
                    Inspect -> error("尚未完成启动检查")
                }
            }
        }
    }

    // 只在转屏时沿用同一次选取和进度，重开应用不保留文件授权。
    @Deprecated("沿用 Activity 的配置变更回调")
    override fun onRetainNonConfigurationInstance(): Any? = setup

    private fun showSetup(session: SetupSession) {
        if (visible) manager.detach()
        setup = session
        visible = true
        SetupPage(this, session) { enter(Entry.RETRY) }.show()
    }

    private fun startGame(start: Start) {
        val trial = flow.trial
        val selected = trial?.mode ?: AutoPlaySetting(this).mode()
        val mode = if (start.withoutMods && selected != GameMode.TEST) GameMode.NO_MODS else selected
        val launch = GameActivity.launch(this, start.game, mode, start.withoutMods, probe = trial != null)
        if (BuildConfig.DEBUG && trial != null) {
            launch.putExtra("entry-test", true)
            val env = launch.getBundleExtra(GameActivity.ENVIRONMENT)!!
            env.putString("PJD_AUTOPLAY", "off")
            env.putString("DM_CTL", trial.root.resolve("play.ctl").path)
        }
        startActivity(launch)
        handOff()
    }

    private fun resumeGame() {
        val tasks = getSystemService(ActivityManager::class.java)!!.appTasks
        val game = tasks.firstOrNull { it.taskInfo.baseIntent.component?.className == GameActivity::class.java.name }
        if (game == null) {
            playing = false
            showManager(Manage("没有找到游戏任务，请重新启动。"))
            return
        }
        game.moveToFront()
        // 授权来自当前任务。移除它既会撤销分享权限，也会触发服务取消。
        if (host?.session?.busy != true) handOff()
    }

    private fun handOff() {
        handedOff = true
        finishAndRemoveTask()
    }

    override fun onStart() {
        super.onStart()
        started = true
        if (visible && setup == null) library.finish = prepared
    }

    override fun onStop() {
        started = false
        if (host?.finish === prepared) host?.finish = null
        if (visible && setup == null) manager.remember()
        super.onStop()
    }

    override fun onDestroy() {
        setup?.detach()
        if (visible && setup == null) manager.detach()
        super.onDestroy()
        if (handedOff && !recovering && host?.session?.busy != true) exitProcess(0)
    }

    @Deprecated("主任务返回时要显式切回独立的游戏任务")
    override fun onBackPressed() {
        val current = setup
        if (current?.busy == true) return current.cancel()
        if (current?.fromManager == true) {
            if (flow.trial == null) library.session.open()
            return showManager(Manage())
        }
        if (visible && current == null && manager.back()) return
        if (playing) resumeGame() else finishAndRemoveTask()
    }

    private fun showManager(page: Manage, notice: String? = null, restoring: Boolean = false) {
        setup?.detach()
        setup = null
        if (started) library.finish = prepared
        library.open(playing)
        manager.show(page, playing, notice, restoring)
        visible = true
    }

    private fun transfer(operation: (SaveArchive) -> String) {
        if (library.session.busy || playing) return
        val session = library.session
        session.transferring = true
        manager.busy()
        dispatch {
            val message = try { operation(flow.history.archive) }
                finally { runOnUiThread { session.transferring = false } }
            return@dispatch { showManager(Manage(), message) }
        }
    }

    // 新的入口可以取代尚未显示的检查结果，已经开始的存档操作仍执行完。
    private fun dispatch(prepare: () -> () -> Unit) {
        val id = ++request
        disk.execute {
            val show: () -> Unit = try {
                prepare()
            } catch (error: IOException) {
                { showManager(Manage(error.message ?: "无法读写文件。")) }
            } catch (_: SecurityException) {
                { showManager(Manage("无法访问所选文件，请重新选择。")) }
            }
            runOnUiThread { if (request == id && !isDestroyed && !isFinishing) show() }
        }
    }

    @Deprecated("系统文件选择器返回所选存档、压缩包或文件夹的 URI")
    override fun onActivityResult(code: Int, result: Int, data: Intent?) {
        if (result != RESULT_OK || data == null) return
        if (code == SetupPage.GAMES || code == SetupPage.KEYS) {
            dispatch {
                val sources = importSources(data)
                return@dispatch { setup?.selected(code, sources, filesDir.resolve("keys/prod.keys").isFile) }
            }
        } else if (code == ManagerPage.PACKS || code == ManagerPage.FOLDER) {
            dispatch {
                val sources = importSources(data, folder = code == ManagerPage.FOLDER)
                return@dispatch {
                    manager.confirm(sources)
                    showManager(Manage())
                }
            }
        } else data.data?.let { manager.document(code, it) }
    }
}
