package ma.casainvestradar.data

import org.json.JSONArray
import org.json.JSONObject

/** Analyse JSON tolérante : une valeur absente reste absente (jamais remplacée par une donnée inventée). */
object Parsers {
    fun s(o: JSONObject?, k: String): String? = if (o == null || !o.has(k) || o.isNull(k)) null else o.optString(k)
    fun d(o: JSONObject?, k: String): Double? {
        if (o == null || !o.has(k) || o.isNull(k)) return null
        val v = o.optDouble(k)
        return if (v.isNaN()) null else v
    }
    fun b(o: JSONObject?, k: String): Boolean = o != null && o.has(k) && !o.isNull(k) && o.optBoolean(k)
    fun l(o: JSONObject?, k: String): Long = if (o == null || o.isNull(k)) 0L else o.optLong(k)
    fun obj(o: JSONObject?, k: String): JSONObject? = if (o == null || !o.has(k) || o.isNull(k)) null else o.optJSONObject(k)
    fun arr(o: JSONObject?, k: String): JSONArray = if (o == null || !o.has(k) || o.isNull(k)) JSONArray() else (o.optJSONArray(k) ?: JSONArray())

    fun <T> list(a: JSONArray, f: (JSONObject) -> T): List<T> {
        val out = ArrayList<T>()
        for (i in 0 until a.length()) {
            val x = a.optJSONObject(i) ?: continue
            out.add(f(x))
        }
        return out
    }

    fun strings(a: JSONArray): List<String> {
        val out = ArrayList<String>()
        for (i in 0 until a.length()) {
            if (!a.isNull(i)) out.add(a.optString(i))
        }
        return out
    }

    fun idea(o: JSONObject): Idea {
        val fr = obj(o, "freshness")
        val sc = obj(o, "scenarios")
        val scenarios = listOf("bear", "base", "bull", "stop").map { k ->
            val x = obj(sc, k)
            ScenarioInfo(k, d(x, "price"), d(x, "net_per_share_mad"))
        }
        return Idea(
            ticker = s(o, "ticker") ?: "",
            company = s(o, "company") ?: "",
            horizon = s(o, "horizon") ?: "",
            label = s(o, "label") ?: "",
            actionable = b(o, "actionable"),
            provisional = b(o, "provisional"),
            score = d(o, "score"),
            referencePrice = d(o, "reference_price"),
            referenceDate = s(o, "reference_date"),
            quoteType = s(o, "quote_type"),
            quoteSourceType = s(o, "quote_source_type"),
            freshnessOk = b(fr, "ok"),
            freshnessMessage = s(fr, "message") ?: "Fraîcheur inconnue",
            maxEntry = d(o, "max_entry"),
            quantity = if (o.isNull("quantity")) null else o.optInt("quantity"),
            orderValue = d(o, "order_value_mad"),
            thesis = s(o, "thesis") ?: "",
            strongestEvidence = s(o, "strongest_evidence") ?: "",
            counterargument = s(o, "counterargument") ?: "",
            confidence = s(o, "evidence_confidence") ?: "",
            nextReview = s(o, "next_review"),
            warnings = strings(arr(o, "warnings")),
            factors = list(arr(o, "factors")) { f ->
                FactorInfo(s(f, "name") ?: "", s(f, "input") ?: "", s(f, "source_date"), d(f, "raw"), d(f, "weight") ?: 0.0, d(f, "points"))
            },
            gates = list(arr(o, "gates")) { g -> GateInfo(s(g, "name") ?: "", b(g, "ok"), s(g, "detail") ?: "") },
            scenarios = scenarios,
            assumptions = strings(arr(o, "assumptions")),
            configVersion = s(o, "config_version") ?: "",
            disclaimer = s(o, "disclaimer") ?: "",
        )
    }

    fun source(o: JSONObject) = SourceInfo(
        l(o, "id"), s(o, "name") ?: "", s(o, "kind") ?: "", s(o, "availability") ?: "", s(o, "status") ?: "",
        b(o, "enabled"), s(o, "can_read") ?: "", s(o, "refresh_limit") ?: "", s(o, "last_success_at"),
        s(o, "next_check_at"), s(o, "last_error"),
    )

    fun status(o: JSONObject): StatusInfo {
        val m = obj(o, "monitoring")
        val cov = obj(o, "coverage")
        return StatusInfo(
            dataMode = s(o, "data_mode") ?: "inconnu",
            configVersion = s(o, "config_version") ?: "",
            monitoringActive = b(m, "active"),
            monitoringMessage = s(m, "message"),
            lastHeartbeat = s(m, "last_heartbeat"),
            lastEod = s(m, "last_eod_at"),
            nextEod = s(m, "next_eod_at"),
            lastOfficialClose = s(cov, "last_official_close"),
            expectedSession = s(cov, "expected_session"),
            quotesFresh = b(cov, "quotes_fresh"),
            gaps = strings(arr(cov, "gaps")),
            sources = list(arr(o, "sources")) { source(it) },
            pushServerConfigured = b(o, "push_server_configured"),
        )
    }

    private fun horizon(o: JSONObject?): HorizonBlock? {
        if (o == null) return null
        return HorizonBlock(
            ideas = list(arr(o, "ideas")) { idea(it) },
            message = s(o, "message"),
            waiting = list(arr(o, "waiting")) { w -> Waiting(s(w, "ticker") ?: "", s(w, "label") ?: "", strings(arr(w, "reasons"))) },
        )
    }

    fun ideas(o: JSONObject): IdeasResponse {
        val plan = obj(o, "plan")
        return IdeasResponse(
            gate = b(o, "gate"),
            message = s(o, "message"),
            conclusion = s(o, "conclusion") ?: "",
            court = horizon(obj(o, "court")),
            long = horizon(obj(o, "long")),
            planMode = s(plan, "mode"),
            planNote = s(plan, "note"),
            revalidate = list(arr(o, "a_revalider")) { r -> (s(r, "ticker") ?: "") + " (" + (s(r, "horizon") ?: "") + ") : " + (s(r, "reason") ?: "") },
            holdings = list(arr(o, "holdings_advice")) { h -> Advice(s(h, "ticker") ?: "", s(h, "label") ?: "", s(h, "reason") ?: "") },
            status = obj(o, "status")?.let { status(it) },
        )
    }

    fun newsEvent(o: JSONObject) = NewsEvent(
        id = l(o, "id"),
        headline = s(o, "headline") ?: "",
        summary = s(o, "summary_fr"),
        accessNote = s(o, "access_note"),
        sourceClass = s(o, "source_class") ?: "non_verifie",
        eventType = s(o, "event_type"),
        eventDate = s(o, "event_date"),
        published = s(o, "current_published_at") ?: s(o, "first_published_at"),
        detected = s(o, "detected_at"),
        tickers = strings(arr(o, "tickers")),
        sector = s(o, "sector"),
        verification = s(o, "verification") ?: "À confirmer",
        links = list(arr(o, "links")) { k -> LinkInfo(s(k, "url") ?: "", s(k, "source_name") ?: "", s(k, "source_class") ?: "", s(k, "lang"), s(k, "published_at")) },
    )

    fun news(o: JSONObject): List<NewsEvent> = list(arr(o, "events")) { newsEvent(it) }

    fun stock(o: JSONObject): StockDetail {
        val ins = obj(o, "instrument")
        val q = obj(o, "quote")
        val fr = obj(q, "freshness")
        val personal = obj(o, "personal")
        return StockDetail(
            ticker = s(ins, "ticker") ?: "",
            name = s(ins, "name") ?: "",
            sector = s(ins, "sector") ?: "",
            price = d(q, "price"),
            priceDate = s(q, "session_date"),
            quoteKind = s(q, "kind"),
            sourceType = s(q, "source_type"),
            freshnessOk = b(fr, "ok"),
            freshnessMessage = s(fr, "message") ?: "Aucun cours vérifié disponible",
            chart = list(arr(o, "chart")) { p -> ChartPoint(s(p, "date") ?: "", d(p, "close") ?: 0.0) },
            chartBasis = s(o, "chart_basis") ?: "",
            claims = list(arr(o, "claims")) { c -> ClaimInfo(l(c, "id"), s(c, "claim_type") ?: "", s(c, "stage"), s(c, "event_date"), s(c, "status") ?: "", s(c, "reason") ?: "") },
            news = list(arr(o, "news")) { newsEvent(it) },
            personalGate = if (personal == null) null else b(personal, "gate"),
            personalMessage = s(personal, "message"),
            signals = list(arr(personal, "signals")) { idea(it) },
            thesisNotes = list(arr(personal, "thesis_notes")) { n -> (s(n, "at") ?: "").take(10) + " — " + (s(n, "note") ?: "") },
        )
    }

    fun holdings(a: JSONArray): List<Holding> = list(a) { h ->
        Holding(l(h, "id"), s(h, "ticker") ?: "", d(h, "quantity"), d(h, "avg_price"), d(h, "fees") ?: 0.0, d(h, "amount_mad") ?: 0.0,
            d(h, "last_price"), d(h, "market_value"), d(h, "unrealized_pnl"), d(h, "realized_pnl") ?: 0.0, d(h, "cost_basis"))
    }

    fun alerts(a: JSONArray): List<AlertItem> = list(a) { x ->
        AlertItem(l(x, "id"), s(x, "kind") ?: "", s(x, "status") ?: "", s(x, "title") ?: "", s(x, "body") ?: "",
            s(x, "open_target"), s(x, "created_at"), s(x, "cancel_reason"), s(x, "read_at") != null)
    }

    fun instruments(a: JSONArray): List<InstrumentRow> = list(a) { i ->
        val q = obj(i, "quote")
        InstrumentRow(s(i, "ticker") ?: "", s(i, "name") ?: "", s(i, "sector") ?: "", d(q, "price"), s(q, "session_date"),
            s(q, "kind"), s(q, "source_type"), b(obj(q, "freshness"), "ok"))
    }
}
