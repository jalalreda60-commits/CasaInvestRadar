package ma.casainvestradar.ui

import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.launch
import ma.casainvestradar.core.Format
import ma.casainvestradar.data.Loaded
import ma.casainvestradar.data.NewsEvent

private val SCOPES = listOf("portefeuille" to "Mon portefeuille", "watchlist" to "Ma watchlist", "tout" to "Tout le marché")

@Composable
fun NewsScreen(state: AppState) {
    val repo = state.repo
    val ctx = LocalContext.current
    var scopeKey by remember { mutableStateOf("tout") }
    var data by remember { mutableStateOf<Loaded<List<NewsEvent>>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()

    fun load() {
        if (repo == null) return
        if (scopeKey != "tout" && !state.loggedIn) {
            error = "Connectez-vous pour filtrer par portefeuille ou watchlist"
            return
        }
        scope.launch {
            try {
                data = repo.news(scopeKey)
                state.offline = data?.fromCache == true
                error = null
            } catch (e: Exception) {
                error = errorText(e)
            }
        }
    }
    LaunchedEffect(scopeKey, state.refreshTick) { load() }

    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 14.dp)) {
        item { Header("Actualités", "Publication automatique ≠ vérification") }
        if (repo == null) { item { ServerNotConfigured() }; return@LazyColumn }
        item { StatusBanners(state) }
        item {
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.fillMaxWidth()) {
                SCOPES.forEach { (k, label) ->
                    if (scopeKey == k) {
                        Button(onClick = { }, contentPadding = PaddingValues(horizontal = 10.dp)) { Text(label, fontSize = 12.sp, maxLines = 1) }
                    } else {
                        OutlinedButton(onClick = { scopeKey = k }, contentPadding = PaddingValues(horizontal = 10.dp)) { Text(label, fontSize = 12.sp, maxLines = 1) }
                    }
                }
            }
        }
        item {
            Muted("Les alertes d’information ne sont jamais des alertes de transaction. Seules les affirmations « Confirmée » peuvent influencer un score.")
        }
        error?.let { m -> item { ErrorCard(m) { load() } } }
        val events = data?.value ?: emptyList()
        if (data != null && events.isEmpty()) item { Muted("Aucune actualité pour ce filtre") }
        val focus = state.focusNewsId
        val ordered = if (focus != null) events.sortedBy { if (it.id == focus) 0 else 1 } else events
        items(ordered) { e ->
            NewsCard(e, highlighted = e.id == focus, onTicker = { state.stockTicker = it }, onLink = { url ->
                try { ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url))) } catch (ex: Exception) { error = "Lien impossible à ouvrir" }
            })
        }
        item { Spacer(Modifier.height(24.dp)) }
    }
}

@Composable
fun NewsCard(e: NewsEvent, highlighted: Boolean = false, onTicker: (String) -> Unit, onLink: (String) -> Unit) {
    InfoCard {
        if (highlighted) Pill("Ouvert depuis une alerte", Palette.Navy, Palette.NeutralBg)
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
            val cls = when (e.sourceClass) { "officiel" -> "Communiqué officiel"; "presse" -> "Presse"; else -> "Non vérifié" }
            val (fg, bg) = labelColors(e.sourceClass)
            Pill(cls, fg, bg)
            LabelPill(e.verification)
        }
        Spacer(Modifier.height(6.dp))
        Text(e.headline, fontWeight = FontWeight.SemiBold, fontSize = 15.sp)
        if (e.summary != null) {
            Text(e.summary, fontSize = 13.sp, modifier = Modifier.padding(top = 4.dp))
        }
        if (e.accessNote != null) Banner(e.accessNote, Palette.Neutral, Palette.NeutralBg)
        Muted("Publié : " + Format.shortDateTime(e.published) + " · détecté : " + Format.shortDateTime(e.detected))
        Muted("Date de l’événement : " + (e.eventDate ?: "inconnue") + (e.sector?.let { " · secteur : $it" } ?: ""))
        if (e.tickers.isNotEmpty()) {
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                e.tickers.forEach { t -> Text(t, color = Palette.Brand, fontWeight = FontWeight.Bold, modifier = Modifier.clickable { onTicker(t) }) }
            }
        }
        e.links.forEach { l ->
            Text("↗ " + l.sourceName + (l.lang?.let { " ($it)" } ?: ""), color = Palette.Info, fontSize = 13.sp,
                modifier = Modifier.padding(top = 2.dp).clickable { onLink(l.url) })
        }
    }
}
