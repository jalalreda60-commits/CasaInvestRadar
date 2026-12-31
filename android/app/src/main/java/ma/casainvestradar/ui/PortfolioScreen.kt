package ma.casainvestradar.ui

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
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
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import ma.casainvestradar.core.Format
import ma.casainvestradar.data.Holding
import ma.casainvestradar.data.Loaded
import ma.casainvestradar.data.Parsers
import org.json.JSONObject

@Composable
fun PortfolioScreen(state: AppState) {
    val repo = state.repo
    val ctx = LocalContext.current
    var data by remember { mutableStateOf<Loaded<List<Holding>>?>(null) }
    var report by remember { mutableStateOf<JSONObject?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var info by remember { mutableStateOf<String?>(null) }
    var ticker by remember { mutableStateOf("") }
    var qty by remember { mutableStateOf("") }
    var avg by remember { mutableStateOf("") }
    var fees by remember { mutableStateOf("") }
    var amount by remember { mutableStateOf("") }
    var invalidation by remember { mutableStateOf("") }
    val scope = rememberCoroutineScope()

    fun load() {
        if (repo == null || !state.loggedIn) return
        scope.launch {
            try {
                data = repo.holdings()
                state.offline = data?.fromCache == true
                report = try { repo.paperReport() } catch (e: Exception) { null }
                error = null
            } catch (e: Exception) {
                error = errorText(e)
            }
        }
    }
    LaunchedEffect(state.refreshTick, state.loggedIn) { load() }

    val picker = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        if (uri != null && repo != null) {
            scope.launch {
                info = try {
                    val text = withContext(Dispatchers.IO) {
                        ctx.contentResolver.openInputStream(uri)?.use { it.readBytes().toString(Charsets.UTF_8) } ?: ""
                    }
                    val r = repo.importHoldings(text)
                    val errs = Parsers.strings(r.optJSONArray("errors") ?: org.json.JSONArray())
                    "Import : ${r.optInt("imported")} ligne(s)" + if (errs.isEmpty()) "" else " · erreurs : " + errs.joinToString("; ")
                } catch (e: Exception) { errorText(e) }
                load()
            }
        }
    }

    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 14.dp)) {
        item { Header("Mon portefeuille", "Saisie manuelle ou import CSV · aucun compte de courtier") }
        if (repo == null) { item { ServerNotConfigured() }; return@LazyColumn }
        if (!state.loggedIn) {
            item { InfoCard { Text("Connectez-vous dans Paramètres pour synchroniser votre portefeuille privé.") } }
            return@LazyColumn
        }
        item { StatusBanners(state) }
        error?.let { m -> item { ErrorCard(m) { load() } } }
        info?.let { m -> item { Banner(m, Palette.Info, Palette.InfoBg) } }
        val list = data?.value ?: emptyList()
        if (data != null && list.isEmpty()) item { Muted("Aucune position. Choisissez « Aucune » dans votre profil si c’est le cas.") }
        items(list) { h ->
            InfoCard(Modifier.clickable { state.stockTicker = h.ticker }) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(h.ticker, fontWeight = FontWeight.Bold, fontSize = 16.sp, modifier = Modifier.weight(1f))
                    Text(Format.mad(h.marketValue ?: h.amount), fontWeight = FontWeight.SemiBold)
                }
                KeyValue("Quantité / prix moyen", (h.quantity?.let { Format.number(it, 0) } ?: "—") + " · " + Format.mad(h.avgPrice))
                KeyValue("Frais", Format.mad(h.fees))
                KeyValue("Dernier cours", Format.mad(h.lastPrice))
                KeyValue("P&L latent", Format.mad(h.unrealized))
                KeyValue("P&L réalisé", Format.mad(h.realized))
                TextButton(onClick = {
                    scope.launch { info = try { repo.deleteHolding(h.id); "Position supprimée" } catch (e: Exception) { errorText(e) }; load() }
                }) { Text("Supprimer") }
            }
        }
        item {
            InfoCard {
                Text("Ajouter une position", fontWeight = FontWeight.SemiBold)
                val num = KeyboardOptions(keyboardType = KeyboardType.Decimal)
                OutlinedTextField(ticker, { ticker = it.uppercase().take(12) }, label = { Text("Ticker") }, modifier = Modifier.fillMaxWidth())
                OutlinedTextField(qty, { qty = it }, label = { Text("Quantité") }, keyboardOptions = num, modifier = Modifier.fillMaxWidth())
                OutlinedTextField(avg, { avg = it }, label = { Text("Prix moyen d’achat (MAD)") }, keyboardOptions = num, modifier = Modifier.fillMaxWidth())
                OutlinedTextField(fees, { fees = it }, label = { Text("Frais payés (MAD)") }, keyboardOptions = num, modifier = Modifier.fillMaxWidth())
                OutlinedTextField(amount, { amount = it }, label = { Text("Montant approximatif (MAD) si pas de détail") }, keyboardOptions = num, modifier = Modifier.fillMaxWidth())
                OutlinedTextField(invalidation, { invalidation = it }, label = { Text("Niveau d’invalidation (optionnel, MAD)") }, keyboardOptions = num, modifier = Modifier.fillMaxWidth())
                Button(onClick = {
                    val o = JSONObject().put("ticker", ticker.trim())
                    qty.replace(',', '.').toDoubleOrNull()?.let { o.put("quantity", it) }
                    avg.replace(',', '.').toDoubleOrNull()?.let { o.put("avg_price", it) }
                    fees.replace(',', '.').toDoubleOrNull()?.let { o.put("fees", it) }
                    amount.replace(',', '.').toDoubleOrNull()?.let { o.put("amount_mad", it) }
                    invalidation.replace(',', '.').toDoubleOrNull()?.let { o.put("invalidation_price", it) }
                    scope.launch {
                        info = try { repo.addHolding(o); ticker = ""; qty = ""; avg = ""; fees = ""; amount = ""; invalidation = ""; "Position ajoutée — signaux réévalués" } catch (e: Exception) { errorText(e) }
                        load()
                    }
                }, modifier = Modifier.padding(top = 6.dp)) { Text("Ajouter") }
                OutlinedButton(onClick = { picker.launch("text/*") }) { Text("Importer un CSV") }
                Muted("Colonnes CSV : ticker,quantity,avg_price,fees,amount_mad,invalidation_price,opened_at")
            }
        }
        val r = report
        if (r != null) {
            item {
                InfoCard {
                    Text("Paper trading", fontWeight = FontWeight.SemiBold)
                    Banner(r.optString("label", "Simulation — pas une performance réelle"), Palette.Info, Palette.InfoBg)
                    KeyValue("Taille de l’échantillon", r.optInt("sample_size").toString())
                    KeyValue("Rendement net simulé", Format.pct(Parsers.d(r, "return_net_pct")))
                    KeyValue("MASI (mêmes dates)", Format.pct(Parsers.d(r, "masi_return_pct")))
                    KeyValue("Baisse max. simulée", Format.pct(Parsers.d(r, "max_drawdown_pct")))
                    KeyValue("Baisse max. MASI", Format.pct(Parsers.d(r, "masi_max_drawdown_pct")))
                    Muted(r.optString("survivorship_warning"))
                    Muted(r.optString("basis"))
                }
            }
        }
        item { Spacer(Modifier.height(24.dp)) }
    }
}
