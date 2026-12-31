package ma.casainvestradar.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.AccountBox
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Info
import androidx.compose.material.icons.filled.Notifications
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import kotlinx.coroutines.launch
import ma.casainvestradar.data.Repository

@Composable
fun AppRoot(state: AppState) {
    val scope = rememberCoroutineScope()
    LaunchedEffect(state.refreshTick, state.loggedIn) {
        val repo = state.repo ?: return@LaunchedEffect
        try {
            val s = repo.status()
            state.status = s.value
            state.offline = s.fromCache
        } catch (e: Exception) {
            state.offline = true
        }
        if (state.loggedIn) {
            state.store.pushToken?.let { t -> scope.launch { repo.registerPush(t) } }
        }
    }
    BackHandler(enabled = state.stockTicker != null || state.showProfile) {
        if (state.showProfile) state.showProfile = false else state.stockTicker = null
    }
    Scaffold(
        containerColor = Palette.Bg,
        bottomBar = {
            NavigationBar(containerColor = Color.White) {
                Tab.values().forEach { t ->
                    NavigationBarItem(
                        selected = state.tab == t && state.stockTicker == null && !state.showProfile,
                        onClick = { state.tab = t; state.stockTicker = null; state.showProfile = false },
                        icon = {
                            Icon(
                                when (t) {
                                    Tab.TODAY -> Icons.Filled.Home
                                    Tab.NEWS -> Icons.Filled.Info
                                    Tab.PORTFOLIO -> Icons.Filled.AccountBox
                                    Tab.ALERTS -> Icons.Filled.Notifications
                                    Tab.SETTINGS -> Icons.Filled.Settings
                                },
                                contentDescription = t.label,
                            )
                        },
                        label = { Text(t.label, maxLines = 1) },
                    )
                }
            }
        },
    ) { padding ->
        Box(Modifier.fillMaxSize().padding(bottom = padding.calculateBottomPadding())) {
            when {
                state.showProfile -> ProfileScreen(state)
                state.stockTicker != null -> StockScreen(state, state.stockTicker ?: "")
                else -> when (state.tab) {
                    Tab.TODAY -> TodayScreen(state)
                    Tab.NEWS -> NewsScreen(state)
                    Tab.PORTFOLIO -> PortfolioScreen(state)
                    Tab.ALERTS -> AlertsScreen(state)
                    Tab.SETTINGS -> SettingsScreen(state)
                }
            }
        }
    }
}

/** Bandeaux d'état communs : hors ligne, mode test, surveillance désactivée. */
@Composable
fun StatusBanners(state: AppState) {
    if (state.offline) Banner("Hors ligne · dernière synchronisation : " + (state.store.lastSync ?: "jamais"), Palette.Bad, Palette.BadBg)
    val s = state.status ?: return
    if (s.dataMode == "test") Banner("Réponses de TEST : données synthétiques du serveur, pas des données de marché réelles", Palette.Bad, Palette.BadBg)
    if (s.dataMode == "manuel") Banner("Mode manuel : données importées manuellement (aucun flux de marché en direct)", Palette.Info, Palette.InfoBg)
    if (!s.monitoringActive) Banner(s.monitoringMessage ?: "Surveillance automatique désactivée : aucun worker actif")
}

fun errorText(e: Exception): String = Repository.errorMessage(e)
