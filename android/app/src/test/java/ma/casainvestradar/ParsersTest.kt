package ma.casainvestradar

import ma.casainvestradar.data.Parsers
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ParsersTest {
    @Test
    fun gateClosedResponse() {
        val r = Parsers.ideas(JSONObject("""{"gate": false, "message": "Complétez votre profil avant de voir des propositions", "conclusion": "Complétez votre profil avant de voir des propositions", "ideas": null}"""))
        assertFalse(r.gate)
        assertEquals("Complétez votre profil avant de voir des propositions", r.message)
        assertNull(r.court)
    }

    @Test
    fun ideaWithMissingValuesStaysMissing() {
        val o = JSONObject("""{"ticker":"ACME","company":"Acme","horizon":"court","label":"Non classé : données insuffisantes","actionable":false,
            "score":null,"reference_price":null,"quantity":null,"freshness":{"ok":false,"message":"Aucun cours vérifié disponible"},
            "factors":[{"name":"Momentum","input":"manquant","raw":null,"weight":25,"points":null}],"gates":[],"scenarios":{},"warnings":[]}""")
        val i = Parsers.idea(o)
        assertNull(i.score); assertNull(i.referencePrice); assertNull(i.quantity)
        assertNull(i.factors[0].raw)
        assertFalse(i.actionable)
        assertEquals("Aucun cours vérifié disponible", i.freshnessMessage)
    }

    @Test
    fun statusParsing() {
        val s = Parsers.status(JSONObject("""{"data_mode":"test","config_version":"cir-regles-1.0.0","monitoring":{"active":false,"message":"Surveillance automatique désactivée : aucun worker actif"},
            "coverage":{"quotes_fresh":false,"gaps":["Clôtures officielles de la dernière séance absentes"]},"sources":[],"push_server_configured":false}"""))
        assertEquals("test", s.dataMode)
        assertFalse(s.monitoringActive)
        assertTrue(s.gaps.isNotEmpty())
    }
}
