package ma.casainvestradar.ui

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.launch
import ma.casainvestradar.core.Format
import ma.casainvestradar.data.Parsers
import org.json.JSONObject

@Composable
private fun Question(n: Int, title: String, text: String) {
    Text("$n. $title", fontWeight = FontWeight.SemiBold, color = Palette.Navy, modifier = Modifier.padding(top = 8.dp))
    Text(text, fontSize = 14.sp)
}

@Composable
private fun Choice(options: List<Pair<String, String>>, selected: String?, onSelect: (String) -> Unit) {
    Row(horizontalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.padding(vertical = 4.dp)) {
        options.forEach { (k, label) ->
            if (selected == k) Button(onClick = { onSelect(k) }, contentPadding = PaddingValues(horizontal = 10.dp)) { Text(label, fontSize = 12.sp) }
            else OutlinedButton(onClick = { onSelect(k) }, contentPadding = PaddingValues(horizontal = 10.dp)) { Text(label, fontSize = 12.sp) }
        }
    }
}

private fun num(s: String): Double? = s.replace(',', '.').replace(" ", "").toDoubleOrNull()

@Composable
fun ProfileScreen(state: AppState) {
    val repo = state.repo
    val scope = rememberCoroutineScope()
    var loaded by remember { mutableStateOf<JSONObject?>(null) }
    var errors by remember { mutableStateOf<String?>(null) }
    var info by remember { mutableStateOf<String?>(null) }
    var budget by remember { mutableStateOf("") }
    var horizon by remember { mutableStateOf<String?>(null) }
    var fundsDate by remember { mutableStateOf("") }
    var allocShort by remember { mutableStateOf("") }
    var allocLong by remember { mutableStateOf("") }
    var posLoss by remember { mutableStateOf("") }
    var posUnit by remember { mutableStateOf("MAD") }
    var ddPause by remember { mutableStateOf("") }
    var maxLoss by remember { mutableStateOf("") }
    var maxUnit by remember { mutableStateOf("MAD") }
    var holdings by remember { mutableStateOf("non_renseigne") }
    var sectorMax by remember { mutableStateOf("") }
    var feeKind by remember { mutableStateOf<String?>(null) }
    var feePct by remember { mutableStateOf("") }

    fun fmt(d: Double?): String = d?.let { if (it == Math.floor(it)) it.toLong().toString() else it.toString() } ?: ""

    LaunchedEffect(Unit) {
        val r = repo ?: return@LaunchedEffect
        try {
            val p = r.profile()
            loaded = p
            budget = fmt(Parsers.d(p, "budget_mad")); horizon = Parsers.s(p, "horizon")
            fundsDate = Parsers.s(p, "funds_needed_date") ?: ""
            allocShort = fmt(Parsers.d(p, "alloc_short_mad")); allocLong = fmt(Parsers.d(p, "alloc_long_mad"))
            posLoss = fmt(Parsers.d(p, "position_loss_value")); posUnit = Parsers.s(p, "position_loss_unit") ?: "MAD"
            ddPause = fmt(Parsers.d(p, "drawdown_pause_pct"))
            maxLoss = fmt(Parsers.d(p, "max_modeled_loss_value")); maxUnit = Parsers.s(p, "max_modeled_loss_unit") ?: "MAD"
            holdings = Parsers.s(p, "holdings_status") ?: "non_renseigne"
            sectorMax = fmt(Parsers.d(p, "sector_max_pct"))
            feeKind = Parsers.s(p, "broker_fee_kind"); feePct = fmt(Parsers.d(p, "broker_fee_pct"))
        } catch (e: Exception) {
            errors = errorText(e)
        }
    }

    fun payload(): JSONObject {
        val o = JSONObject()
        num(budget)?.let { o.put("budget_mad", it) }
        horizon?.let { o.put("horizon", it) }
        if (fundsDate.isNotBlank()) o.put("funds_needed_date", fundsDate.trim())
        if (horizon == "les_deux") {
            num(allocShort)?.let { o.put("alloc_short_mad", it) }
            num(allocLong)?.let { o.put("alloc_long_mad", it) }
        }
        num(posLoss)?.let { o.put("position_loss_value", it) }
        o.put("position_loss_unit", posUnit)
        num(ddPause)?.let { o.put("drawdown_pause_pct", it) }
        num(maxLoss)?.let { o.put("max_modeled_loss_value", it) }
        o.put("max_modeled_loss_unit", maxUnit)
        o.put("holdings_status", holdings)
        num(sectorMax)?.let { o.put("sector_max_pct", it) }
        feeKind?.let { o.put("broker_fee_kind", it) }
        if (feeKind != null) num(feePct)?.let { o.put("broker_fee_pct", it) }
        return o
    }

    fun save(confirm: Boolean) {
        val r = repo ?: return
        scope.launch {
            try {
                loaded = r.saveProfile(payload(), confirm)
                errors = null
                info = if (confirm) "Profil confirmé — signaux réévalués" else "Brouillon enregistré (profil non confirmé : aucune proposition)"
                state.refresh()
            } catch (e: Exception) {
                errors = errorText(e)
                info = null
            }
        }
    }

    val b = num(budget)
    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 14.dp)) {
        item { Header("Profil investisseur", "Obligatoire avant toute proposition personnalisée", onBack = { state.showProfile = false }) }
        if (repo == null) { item { ServerNotConfigured() }; return@LazyColumn }
        item {
            val p = loaded
            if (p != null && !Parsers.b(p, "complete")) Banner("Complétez votre profil avant de voir des propositions", Palette.Info, Palette.InfoBg)
            if (p != null && Parsers.b(p, "complete")) Banner("Profil complet et confirmé (version ${p.optInt("version")})", Palette.Good, Palette.GoodBg)
            errors?.let { Banner(it, Palette.Bad, Palette.BadBg) }
            info?.let { Banner(it, Palette.Info, Palette.InfoBg) }
        }
        item {
            InfoCard {
                val dec = KeyboardOptions(keyboardType = KeyboardType.Decimal)
                Question(1, "Budget disponible", "Quel montant pouvez-vous investir en MAD sans utiliser votre épargne de précaution ni l’argent nécessaire à vos dépenses prévues ?")
                OutlinedTextField(budget, { budget = it }, label = { Text("Montant (MAD)") }, keyboardOptions = dec, modifier = Modifier.fillMaxWidth())

                Question(2, "Horizon et disponibilité", "Souhaitez-vous investir sur 2 à 8 semaines, sur 1 à 3 ans, ou les deux ? Quand pourriez-vous avoir besoin de récupérer cet argent ?")
                Choice(listOf("court" to "2 à 8 semaines", "long" to "1 à 3 ans", "les_deux" to "Les deux"), horizon) { horizon = it }
                OutlinedTextField(fundsDate, { fundsDate = it }, label = { Text("Date de besoin des fonds (AAAA-MM-JJ)") }, modifier = Modifier.fillMaxWidth())
                if (horizon == "les_deux") {
                    Text("Répartition du budget entre les horizons :", fontSize = 13.sp)
                    OutlinedTextField(allocShort, { allocShort = it }, label = { Text("Court terme (MAD)") }, keyboardOptions = dec, modifier = Modifier.fillMaxWidth())
                    OutlinedTextField(allocLong, { allocLong = it }, label = { Text("Long terme (MAD)") }, keyboardOptions = dec, modifier = Modifier.fillMaxWidth())
                }

                Question(3, "Risque par position", "Quelle perte maximale acceptez-vous sur une seule position ?")
                Choice(listOf("MAD" to "En MAD", "PCT" to "En % du budget"), posUnit) { posUnit = it }
                OutlinedTextField(posLoss, { posLoss = it }, label = { Text(if (posUnit == "MAD") "Perte max. (MAD)" else "Perte max. (%)") }, keyboardOptions = dec, modifier = Modifier.fillMaxWidth())
                val posMad = num(posLoss)?.let { v -> if (posUnit == "MAD") v else b?.let { it * v / 100 } }
                Muted("Équivalent : " + Format.mad(posMad))

                Question(4, "Risque portefeuille", "Deux limites distinctes :")
                Text("a) Baisse réelle du portefeuille qui suspend les nouveaux achats", fontSize = 13.sp, fontWeight = FontWeight.Medium)
                OutlinedTextField(ddPause, { ddPause = it }, label = { Text("Seuil de baisse réelle (%)") }, keyboardOptions = dec, modifier = Modifier.fillMaxWidth())
                Muted("Référence : plus haut de (budget + valeur des positions) depuis la confirmation. Calcul : (plus haut − valeur actuelle) ÷ plus haut × 100.")
                Text("b) Perte maximale modélisée du portefeuille que vous acceptez", fontSize = 13.sp, fontWeight = FontWeight.Medium)
                Choice(listOf("MAD" to "En MAD", "PCT" to "En % du budget"), maxUnit) { maxUnit = it }
                OutlinedTextField(maxLoss, { maxLoss = it }, label = { Text(if (maxUnit == "MAD") "Perte modélisée max. (MAD)" else "Perte modélisée max. (%)") }, keyboardOptions = dec, modifier = Modifier.fillMaxWidth())
                val maxMad = num(maxLoss)?.let { v -> if (maxUnit == "MAD") v else b?.let { it * v / 100 } }
                Muted("Équivalent : " + Format.mad(maxMad) + ". Référence : budget confirmé. Calcul : somme de (entrée − invalidation) × quantité + frais et glissement modélisés.")

                Question(5, "Positions existantes", "Quelles actions détenez-vous déjà et pour quel montant approximatif ?")
                Choice(listOf("aucune" to "Aucune", "renseigne" to "J’en détiens", "non_renseigne" to "Non renseigné"), holdings) { holdings = it }
                if (holdings == "renseigne") Muted("Saisissez vos positions dans l’onglet Portefeuille (ticker et montant approximatif).")
                if (holdings == "non_renseigne") Muted("« Non renseigné » laisse le profil incomplet.")

                Question(6, "Concentration sectorielle", "Exposition actuelle par secteur :")
                val exp = loaded?.optJSONObject("sector_exposure")
                val secs = exp?.optJSONArray("sectors")
                if (secs == null || secs.length() == 0) Muted("Aucune position déclarée.") else {
                    for (i in 0 until secs.length()) {
                        val s = secs.getJSONObject(i)
                        KeyValue(s.optString("sector"), Format.mad(Parsers.d(s, "amount_mad")) + " · " + Format.pct(Parsers.d(s, "pct")))
                    }
                }
                exp?.let { e -> Parsers.s(e, "warning")?.let { Banner(it) } }
                OutlinedTextField(sectorMax, { sectorMax = it }, label = { Text("Exposition maximale confirmée par secteur (%)") }, keyboardOptions = dec, modifier = Modifier.fillMaxWidth())

                Question(7, "Frais de courtage", "Connaissez-vous vos frais de courtage (commission + taxes, par ordre) ?")
                Choice(listOf("connu" to "Connus", "estime" to "Estimation prudente"), feeKind) { feeKind = it }
                TextButton(onClick = { feeKind = null; feePct = "" }) { Text("Je ne sais pas") }
                if (feeKind != null) OutlinedTextField(feePct, { feePct = it }, label = { Text("Frais par ordre (%)") }, keyboardOptions = dec, modifier = Modifier.fillMaxWidth())
                Muted("Frais estimés : idées provisoires uniquement (pas de quantité finale). Frais inconnus : aucune proposition d’entrée.")

                Spacer(Modifier.height(10.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = { save(false) }) { Text("Enregistrer le brouillon") }
                    Button(onClick = { save(true) }) { Text("Confirmer mon profil") }
                }
                Muted("Aucune réponse n’est inventée ni pré-remplie. Toute modification confirmée réévalue les signaux actifs.")
            }
        }
        item { Spacer(Modifier.height(24.dp)) }
    }
}
