package ma.casainvestradar.core

/** Validation de l'URL du serveur (même règle que le workflow GitHub et le build Gradle). */
sealed class ServerConfig {
    data class Configured(val baseUrl: String) : ServerConfig()
    object NotConfigured : ServerConfig()
    data class Rejected(val reason: String) : ServerConfig()
}

object ApiConfig {
    private val loopback = Regex("(?i)^https://(localhost|127\\.|0\\.0\\.0\\.0|\\[::1]|10\\.0\\.2\\.2)")
    private val placeholder = Regex("(?i)(example\\.(com|org|net)|your[-_]?(api|server|domain)|changeme|placeholder|<|>|xxx)")

    fun parse(raw: String?): ServerConfig {
        val url = (raw ?: "").trim().trimEnd('/')
        if (url.isEmpty()) return ServerConfig.NotConfigured
        if (!url.startsWith("https://")) return ServerConfig.Rejected("HTTPS obligatoire")
        if (loopback.containsMatchIn(url)) return ServerConfig.Rejected("Adresse locale ou loopback refusée")
        if (placeholder.containsMatchIn(url)) return ServerConfig.Rejected("Valeur d'exemple refusée")
        return ServerConfig.Configured(url)
    }
}
