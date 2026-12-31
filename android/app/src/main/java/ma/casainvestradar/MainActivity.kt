package ma.casainvestradar

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import ma.casainvestradar.core.ApiConfig
import ma.casainvestradar.core.DeepLink
import ma.casainvestradar.core.ServerConfig
import ma.casainvestradar.data.Repository
import ma.casainvestradar.data.Store
import ma.casainvestradar.push.PushSetup
import ma.casainvestradar.ui.AppRoot
import ma.casainvestradar.ui.AppState
import ma.casainvestradar.ui.CasaTheme

class MainActivity : ComponentActivity() {
    private var appState: AppState? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val store = Store(applicationContext)
        val server = ApiConfig.parse(BuildConfig.API_BASE_URL)
        val repo = if (server is ServerConfig.Configured) Repository(server.baseUrl, store) else null
        val state = AppState(repo, server, store)
        appState = state
        state.pushActive = PushSetup.init(applicationContext) { token -> store.pushToken = token }
        handle(intent)
        setContent {
            CasaTheme {
                AppRoot(state)
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handle(intent)
    }

    private fun handle(intent: Intent?) {
        val target = DeepLink.parse(intent?.getStringExtra("open")) ?: return
        appState?.open(target)
    }
}
