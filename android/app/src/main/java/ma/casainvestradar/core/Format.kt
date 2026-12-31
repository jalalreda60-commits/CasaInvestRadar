package ma.casainvestradar.core

import kotlin.math.abs
import kotlin.math.roundToLong

object Format {
    /** Format français déterministe : 1 234,50 MAD (espace insécable comme séparateur de milliers). */
    fun mad(value: Double?): String = if (value == null) "—" else number(value, 2) + " MAD"

    fun number(value: Double, decimals: Int = 2): String {
        var factor = 1L
        repeat(decimals) { factor *= 10 }
        val scaled = (abs(value) * factor).roundToLong()
        val intPart = scaled / factor
        val frac = scaled % factor
        val grouped = intPart.toString().reversed().chunked(3).joinToString("\u00A0").reversed()
        val sign = if (value < 0 && scaled != 0L) "-" else ""
        return if (decimals == 0) sign + grouped else sign + grouped + "," + frac.toString().padStart(decimals, '0')
    }

    fun pct(value: Double?): String = if (value == null) "—" else number(value, 2) + " %"

    fun score(value: Double?): String = if (value == null) "Non classé" else number(value, 2) + "/100"

    fun shortDateTime(iso: String?): String {
        if (iso.isNullOrBlank()) return "—"
        val s = iso.replace("T", " ")
        return if (s.length >= 16) s.substring(0, 16) else s
    }
}
