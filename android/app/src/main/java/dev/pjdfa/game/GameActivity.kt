package dev.pjdfa.game

import android.app.NativeActivity
import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.system.Os
import android.view.WindowInsets
import android.view.WindowInsetsController

class GameActivity : NativeActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        // NativeActivity 在 super.onCreate 内装载 libdmhost。
        val environment = intent.getBundleExtra(ENVIRONMENT)!!
        for (name in environment.keySet()) Os.setenv(name, environment.getString(name)!!, true)
        if (!BuildConfig.DEBUG) Os.unsetenv("DM_CTL")
        super.onCreate(savedInstanceState)
        window.insetsController?.apply {
            systemBarsBehavior = WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
            hide(WindowInsets.Type.systemBars())
        }
    }

    companion object {
        private const val ENVIRONMENT = "environment"

        internal fun launch(context: Context, game: Ready): Intent {
            val environment = Bundle()
            game.environment(BuildConfig.DEBUG).forEach { (key, value) -> environment.putString(key, value) }
            return Intent(context, GameActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                .putExtra(ENVIRONMENT, environment)
        }
    }
}
