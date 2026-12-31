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
import ma.casainvestradar.core.Format
import ma.casainvestradar.core.OfflinePolicy
import ma.casainvestradar.data.HorizonBlock
import ma.casainvestradar.data.Idea
import ma.casainvestradar.data.IdeasResponse
import ma.casainvestradar.data.InstrumentRow
import ma.casainvestradar.data.Loaded

@Composable
fun TodayScreen(state: AppState) {
    val repo = state.repo
    var ideas by remember { mutableStateOf<Loaded<IdeasResponse>?>(null) }
    var market by remember { mutableStateOf<Loaded<List<InstrumentRow>>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var loading by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()

    fun load() {
        if (repo == null) return
        scope.launch {
            loading = true
            try {
                market = repo.instruments()
                ideas = if (state.loggedIn) repo.ideas() else null
                state.offline = (market?.fromCache == true) || (ideas?.fromCache == true)
                error = null
            } catch (e: Exception) {
                error = errorText(e)
            } finally {
                loading = false
            }
        }
    }
    LaunchedEffect(state.refreshTick, state.loggedIn) { load() }

    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 14.dp)) {
        item { Header("Aujourd’hui", "Recherche et aide à la décision · aucune exécution d’ordre") }
        if (repo == null) {
            item { ServerNotConfigured() }
            return@LazyColumn
        }
        item { StatusBanners(state) }
        item {
            Row(verticalAlignment = Alignment.CenterVertically) {
                OutlinedButton(onClick = { state.refresh() }) { Text("Actualiser") }
                Spacer(Modifier.width(10.dp))
                if (loading) CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp)
            }
        }
        error?.let { msg -> item { ErrorCard(msg) { load() } } }
        val st = state.status
        if (st != null) {
            item {
                InfoCard {
                    Text("Couverture et fraîcheur", fontWeight = FontWeight.SemiBold)
                    KeyValue("Dernière clôture officielle", st.lastOfficialClose ?: "aucune")
                    KeyValue("Séance attendue", st.expectedSession ?: "—")
                    KeyValue("Type de cours", "Clôture officielle (référence, pas un prix d’exécution)")
                    KeyValue("Cours à jour", if (st.quotesFresh) "Oui" else "Non — propositions d’entrée suspendues")
                    KeyValue("Règles de score", st.configVersion)
                    if (st.gaps.isNotEmpty()) Muted("Lacunes : " + st.gaps.joinToString(" · "))
                }
            }
        }
        if (!state.loggedIn) {
            item {
                InfoCard {
                    Text("Propositions personnalisées", fontWeight = FontWeight.SemiBold)
                    Text("Connectez-vous dans Paramètres puis complétez votre profil investisseur. Les actualités et cours factuels restent accessibles sans compte.", fontSize = 14.sp)
                    TextButton(onClick = { state.tab = Tab.SETTINGS }) { Text("Aller aux paramètres") }
                }
            }
        }
        val data = ideas
        if (data != null) {
            val r = data.value
            item {
                InfoCard {
                    Text("Conclusion du jour", color = Palette.Muted, fontSize = 13.sp)
                    Text(if (data.fromCache) "Vue en cache : à revalider après reconnexion" else r.conclusion,
                        fontSize = 18.sp, fontWeight = FontWeight.Bold, color = Palette.Navy)
                    if (!r.gate) {
                        Spacer(Modifier.height(6.dp))
                        Button(onClick = { state.showProfile = true }) { Text("Compléter mon profil") }
                    }
                }
            }
            if (r.gate) {
                r.court?.let { block -> horizonSection("Court terme (2 à 8 semaines)", block, data.fromCache, state) }
                r.long?.let { block -> horizonSection("Long terme (1 à 3 ans)", block, data.fromCache, state) }
                r.planNote?.let { note -> item { Banner(note, Palette.Info, Palette.InfoBg) } }
                if (r.revalidate.isNotEmpty()) {
                    item { SectionTitle("À revalider") }
                    items(r.revalidate) { t -> InfoCard { LabelPill("À revalider"); Text(t, fontSize = 13.sp) } }
                }
                if (r.holdings.isNotEmpty()) {
                    item { SectionTitle("Mes positions") }
                    items(r.holdings) { a ->
                        InfoCard(Modifier.clickable { state.stockTicker = a.ticker }) {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Text(a.ticker, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
                                LabelPill(a.label)
                            }
                            Muted(a.reason)
                        }
                    }
                }
            }
        }
        val m = market
        if (m != null && (data == null || !data.value.gate)) {
            item { SectionTitle("Marché (données factuelles)") }
            if (m.value.isEmpty()) item { Muted("Aucune valeur disponible sur le serveur") }
            items(m.value) { row ->
                InfoCard(Modifier.clickable { state.stockTicker = row.ticker }) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text(row.ticker, fontWeight = FontWeight.Bold)
                            Muted(row.name + " · " + row.sector)
                        }
                        Column(horizontalAlignment = Alignment.End) {
                            Text(Format.mad(row.price), fontWeight = FontWeight.SemiBold)
                            Muted((row.date ?: "—") + if (row.freshnessOk) " · à jour" else " · non à jour")
                        }
                    }
                }
            }
        }
        item { Spacer(Modifier.height(24.dp)) }
    }
}

private fun androidx.compose.foundation.lazy.LazyListScope.horizonSection(title: String, block: HorizonBlock, fromCache: Boolean, state: AppState) {
    item { SectionTitle(title) }
    val shown = OfflinePolicy.forDisplay(block.ideas, fromCache)
    if (shown.isEmpty()) item { Banner(block.message ?: "Données insuffisantes", Palette.Neutral, Palette.NeutralBg) }
    items(shown) { idea -> IdeaCard(idea) { state.stockTicker = idea.ticker } }
    if (block.waiting.isNotEmpty()) {
        item {
            InfoCard {
                Text("Raisons d’attendre", fontWeight = FontWeight.SemiBold, fontSize = 14.sp)
                block.waiting.take(8).forEach { w ->
                    Text(w.ticker + " · " + w.label, fontSize = 13.sp, fontWeight = FontWeight.Medium)
                    w.reasons.take(3).forEach { Muted("• $it") }
                }
            }
        }
    }
}

@Composable
fun IdeaCard(idea: Idea, onClick: () -> Unit) {
    InfoCard(Modifier.clickable { onClick() }) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(idea.ticker, fontWeight = FontWeight.Bold, fontSize = 17.sp)
                Muted(idea.company)
            }
            LabelPill(idea.label)
        }
        Spacer(Modifier.height(6.dp))
        KeyValue("Score", Format.score(idea.score) + " (pas une probabilité de gain)")
        KeyValue("Cours de référence", Format.mad(idea.referencePrice) + " · " + (idea.referenceDate ?: "—"))
        KeyValue("Entrée maximale", Format.mad(idea.maxEntry))
        if (idea.actionable && idea.quantity != null) KeyValue("Quantité modélisée", "${idea.quantity} actions · " + Format.mad(idea.orderValue))
        if (idea.provisional) Muted("Idée provisoire : frais estimés, aucune quantité finale ni alerte d’entrée")
        idea.warnings.forEach { Banner(it) }
        Muted("Prochaine revue : " + (idea.nextReview ?: "—") + " · confiance des preuves : " + idea.confidence)
    }
}
