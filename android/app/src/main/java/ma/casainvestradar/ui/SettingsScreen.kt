package ma.casainvestradar.ui

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import ma.casainvestradar.BuildConfig
import ma.casainvestradar.core.Format
import ma.casainvestradar.core.ServerConfig
import ma.casainvestradar.data.Parsers
import ma.casainvestradar.push.PushSetup
import org.json.JSONObject

@Composable
fun SettingsScreen(state: AppState) {
    val repo = state.repo
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var email by remember { mutableStateOf(state.store.email ?: "") }
    var password by remember { mutableStateOf("") }
    var info by remember { mutableStateOf<String?>(null) }
    var sources by remember { mutableStateOf<JSONObject?>(null) }
    var rssUrl by remember { mutableStateOf("") }
    var permitted by remember {
        mutableStateOf(Build.VERSION.SDK_INT < 33 || ContextCompat.checkSelfPermission(ctx, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED)
    }
    val permLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { ok -> permitted = ok }
    val pricePicker = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        val r = repo
        if (uri != null && r != null) {
            scope.launch {
                info = try {
                    val text = withContext(Dispatchers.IO) { ctx.contentResolver.openInputStream(uri)?.use { it.readBytes().toString(Charsets.UTF_8) } ?: "" }
                    val res = r.importPrices(text)
                    "Cours importés : ${res.optInt("imported")} · erreurs : ${res.optJSONArray("errors")?.length() ?: 0}"
                } catch (e: Exception) { errorText(e) }
            }
        }
    }

    fun loadSources() {
        val r = repo ?: return
        if (!state.loggedIn) return
        scope.launch { sources = try { r.sources() } catch (e: Exception) { null } }
    }
    LaunchedEffect(state.loggedIn, state.refreshTick) { loadSources() }

    fun openUrl(url: String) {
        try { ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url))) } catch (e: Exception) { info = "Lien impossible à ouvrir" }
    }

    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 14.dp)) {
        item { Header("Paramètres") }
        info?.let { m -> item { Banner(m, Palette.Info, Palette.InfoBg) } }
        item {
            InfoCard {
                Text("Serveur et synchronisation", fontWeight = FontWeight.SemiBold)
                when (val s = state.server) {
                    is ServerConfig.Configured -> KeyValue("API (HTTPS)", s.baseUrl)
                    is ServerConfig.NotConfigured -> Text("Serveur non configuré", color = Palette.Bad, fontWeight = FontWeight.Bold)
                    is ServerConfig.Rejected -> Text("URL refusée : " + s.reason, color = Palette.Bad)
                }
                KeyValue("Connexion", if (repo == null) "aucune" else if (state.offline) "hors ligne" else "en ligne")
                KeyValue("Dernière synchronisation", state.store.lastSync ?: "jamais")
                val st = state.status
                if (st != null) {
                    KeyValue("Mode des données", when (st.dataMode) { "live" -> "direct"; "test" -> "TEST (synthétique)"; "manuel" -> "manuel"; else -> st.dataMode })
                    KeyValue("Surveillance automatique", if (st.monitoringActive) "active" else "désactivée")
                    KeyValue("Dernier passage du worker", Format.shortDateTime(st.lastHeartbeat))
                    KeyValue("Prochain scan de clôture", Format.shortDateTime(st.nextEod))
                    KeyValue("Version des règles", st.configVersion)
                    st.sources.forEach { src ->
                        Muted("• " + src.name + " — " + src.status + " · dernier succès : " + Format.shortDateTime(src.lastSuccess) +
                            " · prochain : " + Format.shortDateTime(src.nextCheck))
                    }
                    if (st.gaps.isNotEmpty()) Muted("Couverture manquante : " + st.gaps.joinToString(" · "))
                }
                Muted("Une URL configurée ne prouve pas que le serveur est joignable : l’état ci-dessus reflète la dernière réponse reçue.")
                if (repo != null && state.loggedIn) {
                    TextButton(onClick = {
                        scope.launch {
                            info = try {
                                val r = repo.refresh()
                                Parsers.s(r, "note") ?: "Rafraîchissement demandé au worker"
                            } catch (e: Exception) { errorText(e) }
                            state.refresh()
                        }
                    }) { Text("Rafraîchir maintenant") }
                }
            }
        }
        if (repo != null) {
            item {
                InfoCard {
                    Text("Compte", fontWeight = FontWeight.SemiBold)
                    if (state.loggedIn) {
                        KeyValue("Connecté", state.store.email ?: "")
                        Button(onClick = { state.showProfile = true }) { Text("Mon profil investisseur") }
                        TextButton(onClick = { scope.launch { repo.logout(); state.loggedIn = false; state.refresh() } }) { Text("Se déconnecter") }
                    } else {
                        OutlinedTextField(email, { email = it.trim() }, label = { Text("E-mail") },
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email), modifier = Modifier.fillMaxWidth())
                        OutlinedTextField(password, { password = it }, label = { Text("Mot de passe (8 caractères min.)") },
                            visualTransformation = PasswordVisualTransformation(),
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password), modifier = Modifier.fillMaxWidth())
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(top = 6.dp)) {
                            Button(onClick = {
                                scope.launch {
                                    info = try { repo.login(email, password, false); state.loggedIn = true; password = ""; "Connecté" } catch (e: Exception) { errorText(e) }
                                    state.refresh()
                                }
                            }) { Text("Se connecter") }
                            OutlinedButton(onClick = {
                                scope.launch {
                                    info = try { repo.login(email, password, true); state.loggedIn = true; password = ""; "Compte créé" } catch (e: Exception) { errorText(e) }
                                    state.refresh()
                                }
                            }) { Text("Créer un compte") }
                        }
                        Muted("Compte Casa Invest Radar uniquement. L’application ne demande jamais d’identifiants de courtier ni de réseau social.")
                    }
                }
            }
        }
        if (repo != null && state.loggedIn) {
            item {
                InfoCard {
                    Text("Sources connectées", fontWeight = FontWeight.SemiBold)
                    val src = sources
                    if (src == null) Muted("Chargement…") else {
                        val providers = src.optJSONArray("providers") ?: org.json.JSONArray()
                        for (i in 0 until providers.length()) {
                            val p = providers.getJSONObject(i)
                            Text(p.optString("name"), fontWeight = FontWeight.Medium, fontSize = 14.sp, modifier = Modifier.padding(top = 6.dp))
                            Muted("Lecture : " + p.optString("can_read"))
                            Muted("Limite : " + p.optString("refresh_limit") + (if (p.optBoolean("requires_paid")) " · accès payant possible" else ""))
                            Muted("État : " + p.optString("verified"))
                            if (p.optBoolean("oauth")) {
                                TextButton(onClick = {
                                    scope.launch {
                                        try { openUrl(repo.oauthStart(p.optString("provider")).getString("authorize_url")) } catch (e: Exception) { info = errorText(e) }
                                    }
                                }) { Text("Connecter en lecture seule (OAuth)") }
                            }
                        }
                        val accounts = src.optJSONArray("connected_accounts") ?: org.json.JSONArray()
                        for (i in 0 until accounts.length()) {
                            val a = accounts.getJSONObject(i)
                            Row {
                                Text("Compte " + a.optString("provider") + " connecté", fontSize = 13.sp, modifier = Modifier.weight(1f))
                                TextButton(onClick = { scope.launch { try { repo.deleteToken(a.optString("provider")) } catch (e: Exception) { }; loadSources() } }) { Text("Déconnecter et supprimer") }
                            }
                        }
                        val mine = src.optJSONArray("mine") ?: org.json.JSONArray()
                        for (i in 0 until mine.length()) {
                            val m = mine.getJSONObject(i)
                            Row {
                                Column(Modifier.weight(1f)) {
                                    Text(m.optString("name"), fontSize = 13.sp)
                                    Muted(m.optString("status") + " · " + m.optString("tier"))
                                }
                                TextButton(onClick = { scope.launch { try { repo.deleteSource(m.getLong("id")) } catch (e: Exception) { }; loadSources() } }) { Text("Retirer") }
                            }
                        }
                        OutlinedTextField(rssUrl, { rssUrl = it.trim() }, label = { Text("URL d’un flux RSS approuvé (https://…)") }, modifier = Modifier.fillMaxWidth())
                        TextButton(onClick = {
                            scope.launch { info = try { repo.addRss(rssUrl, false); rssUrl = ""; "Flux ajouté (Non vérifié jusqu’à la première récupération)" } catch (e: Exception) { errorText(e) }; loadSources() }
                        }) { Text("Ajouter le flux") }
                        Muted("Une source connectée ne rend pas ses publications vérifiées. Jamais de mot de passe, cookie ou code 2FA.")
                    }
                }
            }
        }
        item {
            InfoCard {
                Text("Notifications push (optionnel)", fontWeight = FontWeight.SemiBold)
                KeyValue("Firebase dans cet APK", if (PushSetup.configuredInBuild) "configuré" else "non configuré")
                KeyValue("Initialisation", if (state.pushActive) "réussie" else "inactive")
                KeyValue("Serveur d’envoi", if (state.status?.pushServerConfigured == true) "configuré" else "non configuré")
                KeyValue("Permission Android", if (permitted) "accordée" else "non accordée")
                if (!permitted && Build.VERSION.SDK_INT >= 33) {
                    TextButton(onClick = { permLauncher.launch(Manifest.permission.POST_NOTIFICATIONS) }) { Text("Autoriser les notifications") }
                }
                Muted("Sans push, les alertes restent disponibles dans l’onglet Alertes. Aucune livraison n’est garantie si l’appareil est hors ligne ou l’application arrêtée de force. Statut push : Non vérifié.")
            }
        }
        if (repo != null && state.loggedIn && state.store.isAdmin) {
            item {
                InfoCard {
                    Text("Flux manuel (administrateur des données)", fontWeight = FontWeight.SemiBold)
                    Muted("CSV : ticker,date,close,volume,traded_value[,open][,kind][,observed_at]")
                    OutlinedButton(onClick = { pricePicker.launch("text/*") }) { Text("Importer des cours (CSV)") }
                    Muted("Les affirmations sourcées se saisissent via l’API /v1/admin/claims (voir README). Une URL seule ne vérifie jamais une affirmation.")
                }
            }
        }
        item {
            InfoCard {
                Text("À propos", fontWeight = FontWeight.SemiBold)
                KeyValue("Version", BuildConfig.VERSION_NAME + " (" + BuildConfig.BUILD_TYPE + ")")
                Muted("Outil de recherche et d’aide à la décision. Il n’exécute aucun ordre, ne demande aucun identifiant de courtier, n’utilise pas d’effet de levier et ne garantit aucun rendement.")
            }
        }
        item { Spacer(Modifier.height(24.dp)) }
    }
}
