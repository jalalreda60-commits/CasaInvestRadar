package ma.casainvestradar.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.BufferedReader
import java.io.InputStreamReader
import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.URL
import javax.net.ssl.HttpsURLConnection

class ApiException(val code: Int, message: String) : Exception(message)

/** Client HTTPS minimal. Aucune clé secrète dans l'APK : seul le jeton de session de l'utilisateur est envoyé. */
class ApiClient(private val baseUrl: String, private val token: () -> String?) {

    suspend fun get(path: String, auth: Boolean = false): String = request("GET", path, null, "application/json", auth)

    suspend fun post(path: String, body: String? = "{}", contentType: String = "application/json", auth: Boolean = true): String =
        request("POST", path, body, contentType, auth)

    suspend fun put(path: String, body: String, auth: Boolean = true): String = request("PUT", path, body, "application/json", auth)

    suspend fun delete(path: String, auth: Boolean = true): String = request("DELETE", path, null, "application/json", auth)

    private suspend fun request(method: String, path: String, body: String?, contentType: String, auth: Boolean): String =
        withContext(Dispatchers.IO) {
            val conn = URL(baseUrl + path).openConnection()
            if (conn !is HttpsURLConnection) throw ApiException(0, "Connexion non HTTPS refusée")
            val c: HttpURLConnection = conn
            try {
                c.requestMethod = method
                c.connectTimeout = 15000
                c.readTimeout = 20000
                c.setRequestProperty("Accept", "application/json")
                val t = token()
                if (auth && !t.isNullOrBlank()) c.setRequestProperty("Authorization", "Bearer $t")
                if (body != null && method != "GET" && method != "DELETE") {
                    c.doOutput = true
                    c.setRequestProperty("Content-Type", "$contentType; charset=utf-8")
                    OutputStreamWriter(c.outputStream, Charsets.UTF_8).use { it.write(body) }
                }
                val code = c.responseCode
                val stream = if (code in 200..299) c.inputStream else c.errorStream
                val text = stream?.let { s -> BufferedReader(InputStreamReader(s, Charsets.UTF_8)).use { it.readText() } } ?: ""
                if (code !in 200..299) throw ApiException(code, text.ifBlank { "Erreur HTTP $code" })
                text
            } finally {
                c.disconnect()
            }
        }
}
