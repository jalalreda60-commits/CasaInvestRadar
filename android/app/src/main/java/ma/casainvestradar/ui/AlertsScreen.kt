package ma.casainvestradar.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.launch
import ma.casainvestradar.core.DeepLink
import ma.casainvestradar.core.Format
import ma.casainvestradar.data.AlertItem
import ma.casainvestradar.data.Loaded
import org.json.JSONObject

@Composable
fun AlertsScreen(state: AppState) {
    val repo = state.repo
    var data by remember { mutableStateOf<Loaded<List<AlertItem>>?>(null) }
    var settings by remember { mutableStateOf<JSONObject?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()

    fun load() {
        if (repo == null || !state.loggedIn) return
        scope.launch {
            try {
                data = repo.alerts()
                state.offline = data?.fromCache == true
                settings = try { repo.alertSettings() } catch (e: Exception) { settings }
                error = null
            } catch (e: Exception) {
                error = errorText(e)
            }
        }
    }
    LaunchedEffect(state.refreshTick, state.loggedIn) { load() }

    fun toggle(key: String, value: Boolean) {
        val r = repo ?: return
        scope.launch {
            try { settings = r.saveAlertSettings(JSONObject().put(key, value)) } catch (e: Exception) { error = errorText(e) }
        }
    }

    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 14.dp)) {
        item { Header("Alertes", "Persistantes dans l’application · push optionnel") }
        if (repo == null) { item { ServerNotConfigured() }; return@LazyColumn }
        if (!state.loggedIn) { item { InfoCard { Text("Connectez-vous dans Paramètres pour recevoir des alertes.") } }; return@LazyColumn }
        item { StatusBanners(state) }
        error?.let { m -> item { ErrorCard(m) { load() } } }
        val s = settings
        item {
            InfoCard {
                Text("Réglages", fontWeight = FontWeight.SemiBold)
                SettingRow("Alertes d’information (événements importants)", s?.optBoolean("factual_news", true) ?: true) { toggle("factual_news", it) }
                SettingRow("Alertes de transaction (entrée à étudier, révisions)", s?.optBoolean("trade_alerts", true) ?: true) { toggle("trade_alerts", it) }
                SettingRow("Niveaux de prix et d’invalidation", s?.optBoolean("price_levels", true) ?: true) { toggle("price_levels", it) }
                Muted(s?.optString("note") ?: "La livraison est dédupliquée côté serveur.")
            }
        }
        val list = data?.value ?: emptyList()
        if (data != null && list.isEmpty()) item { Muted("Aucune alerte pour le moment") }
        items(list) { a ->
            InfoCard(Modifier.clickable {
                scope.launch { try { repo.markRead(a.id) } catch (e: Exception) { } }
                DeepLink.parse(a.openTarget)?.let { state.open(it) }
            }) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    val kind = when (a.kind) {
                        "information" -> "Information (pas une alerte de transaction)"
                        "entree" -> "Transaction : entrée à étudier"
                        "revision" -> "Révision de signal"
                        else -> "Niveau de prix"
                    }
                    Text(kind, fontSize = 12.sp, color = Palette.Muted, modifier = Modifier.weight(1f))
                    if (a.status == "annulee") LabelPill("Annulée") else if (!a.read) Pill("Nouveau", Palette.Brand, Palette.BrandSoft)
                }
                Text(a.title, fontWeight = FontWeight.SemiBold)
                Text(a.body, fontSize = 13.sp)
                a.cancelReason?.let { Muted("Annulée : $it") }
                Muted(Format.shortDateTime(a.createdAt))
            }
        }
        item { Spacer(Modifier.height(24.dp)) }
    }
}

@Composable
fun SettingRow(label: String, checked: Boolean, onChange: (Boolean) -> Unit) {
    Row(Modifier.fillMaxWidth().padding(vertical = 2.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(label, fontSize = 14.sp, modifier = Modifier.weight(1f))
        Switch(checked = checked, onCheckedChange = onChange)
    }
}
