package ma.casainvestradar

import ma.casainvestradar.core.ApiConfig
import ma.casainvestradar.core.DeepLink
import ma.casainvestradar.core.Format
import ma.casainvestradar.core.OfflinePolicy
import ma.casainvestradar.core.OpenTarget
import ma.casainvestradar.core.ServerConfig
import ma.casainvestradar.data.Idea
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class CoreTest {
    @Test
    fun apiUrlValidation() {
        assertTrue(ApiConfig.parse("") is ServerConfig.NotConfigured)
        assertTrue(ApiConfig.parse(null) is ServerConfig.NotConfigured)
        assertTrue(ApiConfig.parse("http://api.casa-radar.ma") is ServerConfig.Rejected)
        assertTrue(ApiConfig.parse("https://localhost:8000") is ServerConfig.Rejected)
        assertTrue(ApiConfig.parse("https://127.0.0.1") is ServerConfig.Rejected)
        assertTrue(ApiConfig.parse("https://10.0.2.2:8000") is ServerConfig.Rejected)
        assertTrue(ApiConfig.parse("https://[::1]") is ServerConfig.Rejected)
        assertTrue(ApiConfig.parse("https://api.example.com") is ServerConfig.Rejected)
        assertTrue(ApiConfig.parse("https://your-api.onrender.com") is ServerConfig.Rejected)
        val ok = ApiConfig.parse("https://casa-radar-api.onrender.com/")
        assertEquals(ServerConfig.Configured("https://casa-radar-api.onrender.com"), ok)
    }

    @Test
    fun madFormatting() {
        assertEquals("1\u00A0234,50 MAD", Format.mad(1234.5))
        assertEquals("0,00 MAD", Format.mad(0.0))
        assertEquals("-7\u00A0000,00 MAD", Format.mad(-7000.0))
        assertEquals("—", Format.mad(null))
        assertEquals("82,50/100", Format.score(82.5))
        assertEquals("Non classé", Format.score(null))
    }

    @Test
    fun deepLinks() {
        assertEquals(OpenTarget.News(12), DeepLink.parse("news:12"))
        assertEquals(OpenTarget.Stock("ACME"), DeepLink.parse("stock:acme"))
        assertNull(DeepLink.parse("stock:../../x"))
        assertNull(DeepLink.parse("news:abc"))
        assertNull(DeepLink.parse(""))
        assertNull(DeepLink.parse("intent:whatever"))
    }

    private fun idea(label: String, actionable: Boolean) = Idea(
        "ACME", "Acme", "court", label, actionable, false, 82.5, 99.0, "2026-06-09", "cloture_officielle", "test_synthetique",
        true, "ok", 100.0, 296, 29600.0, "", "", "", "", null, emptyList(), emptyList(), emptyList(), emptyList(), emptyList(), "v", "",
    )

    @Test
    fun cachedSignalsAreNeverActionable() {
        val fresh = listOf(idea("Étudier l’entrée", true), idea("Surveiller", false))
        assertEquals(fresh, OfflinePolicy.forDisplay(fresh, false))
        val cached = OfflinePolicy.forDisplay(fresh, true)
        assertFalse(cached.any { it.actionable })
        assertTrue(cached.all { it.quantity == null && it.orderValue == null })
        assertEquals("À revalider", cached[0].label)
        assertEquals("Surveiller", cached[1].label)
        assertEquals("Hors ligne · dernière synchronisation : 09/06/2026 17:00", OfflinePolicy.banner(true, "09/06/2026 17:00"))
        assertNull(OfflinePolicy.banner(false, "x"))
    }
}
