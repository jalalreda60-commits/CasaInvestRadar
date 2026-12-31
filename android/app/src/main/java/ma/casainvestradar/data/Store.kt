package ma.casainvestradar.data

import android.content.Context

/** Cache local de la dernière vue réussie (lecture hors ligne) et session. */
class Store(context: Context) {
    private val prefs = context.getSharedPreferences("casa_invest_radar", Context.MODE_PRIVATE)

    var token: String?
        get() = prefs.getString("token", null)
        set(v) = prefs.edit().putString("token", v).apply()

    var email: String?
        get() = prefs.getString("email", null)
        set(v) = prefs.edit().putString("email", v).apply()

    var isAdmin: Boolean
        get() = prefs.getBoolean("is_admin", false)
        set(v) = prefs.edit().putBoolean("is_admin", v).apply()

    var pushToken: String?
        get() = prefs.getString("push_token", null)
        set(v) = prefs.edit().putString("push_token", v).apply()

    var lastSync: String?
        get() = prefs.getString("last_sync", null)
        set(v) = prefs.edit().putString("last_sync", v).apply()

    fun cache(key: String, json: String) = prefs.edit().putString("cache_$key", json).apply()
    fun cached(key: String): String? = prefs.getString("cache_$key", null)

    fun clearSession() {
        val e = prefs.edit()
        e.remove("token"); e.remove("email"); e.remove("is_admin")
        for (k in prefs.all.keys) if (k.startsWith("cache_me_")) e.remove(k)
        e.apply()
    }
}
