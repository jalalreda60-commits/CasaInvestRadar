package ma.casainvestradar.core

import ma.casainvestradar.data.Idea

/** Une vue en cache n'est jamais présentée comme actionnable. */
object OfflinePolicy {
    const val REVALIDATE = "À revalider"

    fun banner(offline: Boolean, lastSync: String?): String? =
        if (offline) "Hors ligne · dernière synchronisation : " + (lastSync ?: "jamais") else null

    fun forDisplay(ideas: List<Idea>, fromCache: Boolean): List<Idea> =
        if (!fromCache) ideas else ideas.map {
            it.copy(actionable = false, quantity = null, orderValue = null,
                label = if (it.actionable || it.label == "Étudier l’entrée") REVALIDATE else it.label)
        }
}
