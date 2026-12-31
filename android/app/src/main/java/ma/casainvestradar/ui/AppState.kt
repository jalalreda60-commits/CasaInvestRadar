package ma.casainvestradar.ui

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import ma.casainvestradar.core.OpenTarget
import ma.casainvestradar.core.ServerConfig
import ma.casainvestradar.data.Repository
import ma.casainvestradar.data.StatusInfo
import ma.casainvestradar.data.Store

enum class Tab(val label: String) {
    TODAY("Aujourd’hui"), NEWS("Actualités"), PORTFOLIO("Portefeuille"), ALERTS("Alertes"), SETTINGS("Paramètres")
}

class AppState(val repo: Repository?, val server: ServerConfig, val store: Store) {
    var tab by mutableStateOf(Tab.TODAY)
    var stockTicker by mutableStateOf<String?>(null)
    var focusNewsId by mutableStateOf<Long?>(null)
    var showProfile by mutableStateOf(false)
    var loggedIn by mutableStateOf(store.token != null)
    var status by mutableStateOf<StatusInfo?>(null)
    var offline by mutableStateOf(false)
    var refreshTick by mutableIntStateOf(0)
    var pushActive by mutableStateOf(false)

    fun open(target: OpenTarget) {
        when (target) {
            is OpenTarget.News -> { focusNewsId = target.eventId; stockTicker = null; tab = Tab.NEWS }
            is OpenTarget.Stock -> stockTicker = target.ticker
        }
    }

    fun refresh() { refreshTick += 1 }
}
