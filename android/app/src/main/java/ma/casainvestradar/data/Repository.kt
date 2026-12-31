package ma.casainvestradar.data

import org.json.JSONArray
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** Résultat avec provenance : réseau (frais) ou cache (lecture seule, jamais actionnable). */
data class Loaded<T>(val value: T, val fromCache: Boolean)

class Repository(baseUrl: String, val store: Store) {
    private val api = ApiClient(baseUrl, { store.token })

    private fun now(): String = SimpleDateFormat("dd/MM/yyyy HH:mm", Locale.FRANCE).format(Date())

    private suspend fun <T> cachedGet(key: String, path: String, auth: Boolean, parse: (String) -> T): Loaded<T> {
        return try {
            val text = api.get(path, auth)
            val v = parse(text)
            store.cache(key, text)
            store.lastSync = now()
            Loaded(v, false)
        } catch (e: ApiException) {
            if (e.code in 1..499) throw e
            val c = store.cached(key) ?: throw e
            Loaded(parse(c), true)
        } catch (e: java.io.IOException) {
            val c = store.cached(key) ?: throw e
            Loaded(parse(c), true)
        }
    }

    suspend fun status() = cachedGet("status", "/v1/status", false) { Parsers.status(JSONObject(it)) }
    suspend fun ideas() = cachedGet("me_ideas", "/v1/me/ideas", true) { Parsers.ideas(JSONObject(it)) }
    suspend fun instruments() = cachedGet("instruments", "/v1/instruments", false) { Parsers.instruments(JSONArray(it)) }
    suspend fun news(scope: String) = cachedGet("news_$scope", "/v1/news?scope=$scope", scope != "tout") { Parsers.news(JSONObject(it)) }
    suspend fun stock(ticker: String, loggedIn: Boolean) = cachedGet(
        "stock_$ticker", if (loggedIn) "/v1/me/stock/$ticker" else "/v1/instruments/$ticker", loggedIn,
    ) { Parsers.stock(JSONObject(it)) }
    suspend fun holdings() = cachedGet("me_holdings", "/v1/me/holdings", true) { Parsers.holdings(JSONArray(it)) }
    suspend fun alerts() = cachedGet("me_alerts", "/v1/me/alerts", true) { Parsers.alerts(JSONArray(it)) }

    suspend fun login(email: String, password: String, register: Boolean) {
        val body = JSONObject().put("email", email).put("password", password).toString()
        val r = JSONObject(api.post(if (register) "/v1/auth/register" else "/v1/auth/login", body, auth = false))
        store.token = r.getString("token")
        store.email = email
        store.isAdmin = r.optBoolean("is_admin")
        store.pushToken?.let { registerPush(it) }
    }

    suspend fun logout() {
        try { api.post("/v1/auth/logout", "{}") } catch (ignored: Exception) { }
        store.clearSession()
    }

    suspend fun profile(): JSONObject = JSONObject(api.get("/v1/me/profile", true))
    suspend fun saveProfile(data: JSONObject, confirm: Boolean): JSONObject =
        JSONObject(api.put("/v1/me/profile", JSONObject().put("data", data).put("confirm", confirm).toString()))

    suspend fun addHolding(h: JSONObject) = api.post("/v1/me/holdings", h.toString())
    suspend fun deleteHolding(id: Long) = api.delete("/v1/me/holdings/$id")
    suspend fun importHoldings(csv: String): JSONObject = JSONObject(api.post("/v1/me/holdings/import", csv, "text/csv"))
    suspend fun addWatch(t: String) = api.post("/v1/me/watchlist/$t")
    suspend fun addThesis(t: String, note: String) = api.post("/v1/me/thesis", JSONObject().put("ticker", t).put("note", note).toString())
    suspend fun paperDecision(t: String, qty: Int) =
        api.post("/v1/me/paper/decisions", JSONObject().put("ticker", t).put("side", "achat").put("quantity", qty).toString())
    suspend fun paperReport(): JSONObject = JSONObject(api.get("/v1/me/paper/report", true))
    suspend fun alertSettings(): JSONObject = JSONObject(api.get("/v1/me/alert-settings", true))
    suspend fun saveAlertSettings(o: JSONObject): JSONObject = JSONObject(api.put("/v1/me/alert-settings", o.toString()))
    suspend fun markRead(id: Long) = api.post("/v1/me/alerts/$id/read")
    suspend fun sources(): JSONObject = JSONObject(api.get("/v1/me/sources", true))
    suspend fun addRss(url: String, priority: Boolean) =
        api.post("/v1/me/sources/rss", JSONObject().put("url", url).put("tier", if (priority) "prioritaire" else "large").toString())
    suspend fun deleteSource(id: Long) = api.delete("/v1/me/sources/$id")
    suspend fun oauthStart(provider: String): JSONObject = JSONObject(api.post("/v1/me/sources/oauth/$provider/start"))
    suspend fun deleteToken(provider: String) = api.delete("/v1/me/sources/tokens/$provider")
    suspend fun refresh(): JSONObject = JSONObject(api.post("/v1/me/refresh"))
    suspend fun importPrices(csv: String): JSONObject = JSONObject(api.post("/v1/admin/prices/import?source_type=manuel", csv, "text/csv"))

    suspend fun registerPush(token: String) {
        store.pushToken = token
        if (store.token != null) {
            try { api.post("/v1/me/push-token", JSONObject().put("token", token).toString()) } catch (ignored: Exception) { }
        }
    }

    companion object {
        fun errorMessage(e: Throwable): String {
            if (e is ApiException) {
                val detail = try { JSONObject(e.message ?: "").opt("detail") } catch (ignored: Exception) { null }
                return when (detail) {
                    is String -> detail
                    is JSONObject -> {
                        val errs = detail.optJSONArray("errors")
                        if (errs != null) Parsers.strings(errs).joinToString("\n") else detail.toString()
                    }
                    is JSONArray -> "Requête invalide"
                    else -> {
                        val raw = e.message ?: "Erreur"
                        if (e.code == 0) raw else "Erreur serveur (code " + e.code + ")"
                    }
                }
            }
            return "Serveur injoignable : vérifiez la connexion ou l’URL configurée (${e.javaClass.simpleName})"
        }
    }
}
