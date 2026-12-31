package ma.casainvestradar.ui

import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.launch
import ma.casainvestradar.core.Format
import ma.casainvestradar.core.OfflinePolicy
import ma.casainvestradar.data.Idea
import ma.casainvestradar.data.Loaded
import ma.casainvestradar.data.StockDetail

@Composable
fun StockScreen(state: AppState, ticker: String) {
    val repo = state.repo
    val ctx = LocalContext.current
    var data by remember(ticker) { mutableStateOf<Loaded<StockDetail>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var info by remember { mutableStateOf<String?>(null) }
    var note by remember { mutableStateOf("") }
    var qty by remember { mutableStateOf("") }
    val scope = rememberCoroutineScope()

    fun load() {
        if (repo == null) return
        scope.launch {
            try {
                data = repo.stock(ticker, state.loggedIn)
                state.offline = data?.fromCache == true
                error = null
            } catch (e: Exception) {
                error = errorText(e)
            }
        }
    }
    LaunchedEffect(ticker, state.refreshTick) { load() }

    fun openUrl(url: String) {
        try { ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url))) } catch (e: Exception) { info = "Lien impossible à ouvrir" }
    }

    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 14.dp)) {
        item { Header(ticker, "Fiche action", onBack = { state.stockTicker = null }) }
        if (repo == null) { item { ServerNotConfigured() }; return@LazyColumn }
        item { StatusBanners(state) }
        error?.let { m -> item { ErrorCard(m) { load() } } }
        info?.let { m -> item { Banner(m, Palette.Info, Palette.InfoBg) } }
        val loaded = data ?: run { item { LoadingRow() }; return@LazyColumn }
        val d = loaded.value
        item {
            InfoCard {
                Text(d.name, fontWeight = FontWeight.Bold, fontSize = 17.sp)
                Muted(d.sector)
                Spacer(Modifier.height(6.dp))
                KeyValue("Dernier cours vérifié", Format.mad(d.price))
                KeyValue("Date / type", (d.priceDate ?: "—") + " · " + when (d.quoteKind) {
                    "cloture_officielle" -> "clôture officielle"
                    "intraday" -> "observation intraday"
                    else -> "—"
                })
                KeyValue("Source des données", when (d.sourceType) {
                    "officiel" -> "officielle"
                    "manuel" -> "import manuel"
                    "test_synthetique" -> "TEST synthétique"
                    else -> "—"
                })
                KeyValue("Fraîcheur", d.freshnessMessage)
                Spacer(Modifier.height(8.dp))
                LineChart(d.chart.map { it.close })
                Muted(d.chartBasis)
            }
        }
        if (d.personalGate == false) item { Banner(d.personalMessage ?: "Complétez votre profil avant de voir des propositions", Palette.Info, Palette.InfoBg) }
        val signals = OfflinePolicy.forDisplay(d.signals, loaded.fromCache)
        items(signals) { s -> SignalDetail(s) { url -> openUrl(url) } }
        if (d.claims.isNotEmpty()) {
            item { SectionTitle("Affirmations et vérification") }
            items(d.claims) { c ->
                InfoCard {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(c.type + (c.stage?.let { " · $it" } ?: ""), fontWeight = FontWeight.Medium, modifier = Modifier.weight(1f))
                        LabelPill(c.status)
                    }
                    Muted((c.eventDate ?: "date inconnue") + " — " + c.reason)
                }
            }
        }
        if (d.news.isNotEmpty()) {
            item { SectionTitle("Actualités liées") }
            items(d.news) { n -> NewsCard(n, onTicker = { state.stockTicker = it }, onLink = { openUrl(it) }) }
        }
        if (state.loggedIn && !loaded.fromCache) {
            item {
                InfoCard {
                    Text("Actions de suivi", fontWeight = FontWeight.SemiBold)
                    TextButton(onClick = { scope.launch { info = try { repo.addWatch(ticker); "Ajouté à la watchlist" } catch (e: Exception) { errorText(e) } } }) {
                        Text("Ajouter à ma watchlist")
                    }
                    OutlinedTextField(value = note, onValueChange = { note = it }, label = { Text("Note de thèse datée") }, modifier = Modifier.fillMaxWidth())
                    TextButton(onClick = {
                        val n = note.trim()
                        if (n.isNotEmpty()) scope.launch { info = try { repo.addThesis(ticker, n); note = ""; "Note enregistrée" } catch (e: Exception) { errorText(e) }; load() }
                    }) { Text("Enregistrer la note") }
                    d.thesisNotes.forEach { Muted(it) }
                    HorizontalDivider(Modifier.padding(vertical = 8.dp))
                    Text("Paper trading (simulation)", fontWeight = FontWeight.Medium)
                    OutlinedTextField(value = qty, onValueChange = { qty = it.filter { ch -> ch.isDigit() } }, label = { Text("Quantité simulée") },
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number), modifier = Modifier.fillMaxWidth())
                    TextButton(onClick = {
                        val q = qty.toIntOrNull()
                        if (q != null && q > 0) scope.launch { info = try { repo.paperDecision(ticker, q); "Décision simulée enregistrée (exécution au prochain prix négociable)" } catch (e: Exception) { errorText(e) } }
                    }) { Text("Simuler un achat") }
                    Muted("Simulation uniquement : aucune transaction réelle n’est jamais passée.")
                }
            }
        }
        item { Spacer(Modifier.height(24.dp)) }
    }
}

@Composable
fun SignalDetail(s: Idea, onLink: (String) -> Unit) {
    var showScenarios by remember { mutableStateOf(false) }
    InfoCard {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(if (s.horizon == "court") "Court terme (2–8 semaines)" else "Long terme (1–3 ans)", fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
            LabelPill(s.label)
        }
        KeyValue("Score", Format.score(s.score))
        KeyValue("Entrée maximale", Format.mad(s.maxEntry))
        if (s.actionable && s.quantity != null) KeyValue("Quantité (actions entières)", "${s.quantity} · " + Format.mad(s.orderValue))
        s.warnings.forEach { Banner(it) }
        Spacer(Modifier.height(6.dp))
        Text("Thèse", fontWeight = FontWeight.Medium); Text(s.thesis, fontSize = 13.sp)
        if (s.strongestEvidence.isNotBlank()) {
            Text("Preuve la plus solide", fontWeight = FontWeight.Medium)
            Text(s.strongestEvidence, fontSize = 13.sp, color = Palette.Info, modifier = Modifier.clickable { onLink(s.strongestEvidence) })
        }
        Text("Contre-argument", fontWeight = FontWeight.Medium); Text(s.counterargument, fontSize = 13.sp)
        KeyValue("Confiance des preuves", s.confidence)
        KeyValue("Prochaine revue", s.nextReview ?: "—")
        Spacer(Modifier.height(6.dp))
        Text("Détail du score (version ${s.configVersion})", fontWeight = FontWeight.Medium)
        s.factors.forEach { f ->
            Text(f.name, fontSize = 13.sp, fontWeight = FontWeight.Medium)
            Muted("Entrée : ${f.input} · date : ${f.sourceDate ?: "—"} · brut : ${f.raw?.let { Format.number(it, 0) } ?: "manquant"} · poids ${Format.number(f.weight, 0)} % · points : ${f.points?.let { Format.number(it, 2) } ?: "—"}")
        }
        Spacer(Modifier.height(6.dp))
        Text("Conditions d’entrée et contrôles", fontWeight = FontWeight.Medium)
        s.gates.forEach { g -> Text((if (g.ok) "✓ " else "✗ ") + g.name + " — " + g.detail, fontSize = 12.sp, color = if (g.ok) Palette.Good else Palette.Bad) }
        TextButton(onClick = { showScenarios = !showScenarios }) { Text(if (showScenarios) "Masquer les scénarios" else "Voir les scénarios") }
        if (showScenarios) {
            s.scenarios.forEach { sc ->
                val name = when (sc.key) { "bear" -> "Défavorable"; "base" -> "Base"; "bull" -> "Favorable"; else -> "Seuil d’invalidation" }
                KeyValue(name, Format.mad(sc.price) + " · net/action " + Format.mad(sc.netPerShare))
            }
            s.assumptions.forEach { Muted("• $it") }
        }
        Muted(s.disclaimer)
    }
}
