package ma.casainvestradar.core

sealed class OpenTarget {
    data class News(val eventId: Long) : OpenTarget()
    data class Stock(val ticker: String) : OpenTarget()
}

object DeepLink {
    fun parse(raw: String?): OpenTarget? {
        if (raw.isNullOrBlank()) return null
        val parts = raw.split(":", limit = 2)
        if (parts.size != 2 || parts[1].isBlank()) return null
        return when (parts[0]) {
            "news" -> parts[1].toLongOrNull()?.let { OpenTarget.News(it) }
            "stock" -> if (parts[1].matches(Regex("[A-Za-z0-9]{1,12}"))) OpenTarget.Stock(parts[1].uppercase()) else null
            else -> null
        }
    }
}
