package ma.casainvestradar.data

data class FactorInfo(val name: String, val input: String, val sourceDate: String?, val raw: Double?, val weight: Double, val points: Double?)
data class GateInfo(val name: String, val ok: Boolean, val detail: String)
data class ScenarioInfo(val key: String, val price: Double?, val netPerShare: Double?)

data class Idea(
    val ticker: String,
    val company: String,
    val horizon: String,
    val label: String,
    val actionable: Boolean,
    val provisional: Boolean,
    val score: Double?,
    val referencePrice: Double?,
    val referenceDate: String?,
    val quoteType: String?,
    val quoteSourceType: String?,
    val freshnessOk: Boolean,
    val freshnessMessage: String,
    val maxEntry: Double?,
    val quantity: Int?,
    val orderValue: Double?,
    val thesis: String,
    val strongestEvidence: String,
    val counterargument: String,
    val confidence: String,
    val nextReview: String?,
    val warnings: List<String>,
    val factors: List<FactorInfo>,
    val gates: List<GateInfo>,
    val scenarios: List<ScenarioInfo>,
    val assumptions: List<String>,
    val configVersion: String,
    val disclaimer: String,
)

data class Waiting(val ticker: String, val label: String, val reasons: List<String>)
data class HorizonBlock(val ideas: List<Idea>, val message: String?, val waiting: List<Waiting>)
data class Advice(val ticker: String, val label: String, val reason: String)

data class SourceInfo(val id: Long, val name: String, val kind: String, val availability: String, val status: String,
                      val enabled: Boolean, val canRead: String, val refreshLimit: String, val lastSuccess: String?,
                      val nextCheck: String?, val lastError: String?)

data class StatusInfo(
    val dataMode: String,
    val configVersion: String,
    val monitoringActive: Boolean,
    val monitoringMessage: String?,
    val lastHeartbeat: String?,
    val lastEod: String?,
    val nextEod: String?,
    val lastOfficialClose: String?,
    val expectedSession: String?,
    val quotesFresh: Boolean,
    val gaps: List<String>,
    val sources: List<SourceInfo>,
    val pushServerConfigured: Boolean,
)

data class IdeasResponse(
    val gate: Boolean,
    val message: String?,
    val conclusion: String,
    val court: HorizonBlock?,
    val long: HorizonBlock?,
    val planMode: String?,
    val planNote: String?,
    val revalidate: List<String>,
    val holdings: List<Advice>,
    val status: StatusInfo?,
)

data class LinkInfo(val url: String, val sourceName: String, val sourceClass: String, val lang: String?, val published: String?)
data class NewsEvent(
    val id: Long, val headline: String, val summary: String?, val accessNote: String?, val sourceClass: String,
    val eventType: String?, val eventDate: String?, val published: String?, val detected: String?,
    val tickers: List<String>, val sector: String?, val verification: String, val links: List<LinkInfo>,
)

data class ClaimInfo(val id: Long, val type: String, val stage: String?, val eventDate: String?, val status: String, val reason: String)
data class ChartPoint(val date: String, val close: Double)

data class StockDetail(
    val ticker: String, val name: String, val sector: String,
    val price: Double?, val priceDate: String?, val quoteKind: String?, val sourceType: String?,
    val freshnessOk: Boolean, val freshnessMessage: String,
    val chart: List<ChartPoint>, val chartBasis: String, val claims: List<ClaimInfo>, val news: List<NewsEvent>,
    val personalGate: Boolean?, val personalMessage: String?, val signals: List<Idea>, val thesisNotes: List<String>,
)

data class Holding(val id: Long, val ticker: String, val quantity: Double?, val avgPrice: Double?, val fees: Double,
                   val amount: Double, val lastPrice: Double?, val marketValue: Double?, val unrealized: Double?,
                   val realized: Double, val costBasis: Double?)

data class AlertItem(val id: Long, val kind: String, val status: String, val title: String, val body: String,
                     val openTarget: String?, val createdAt: String?, val cancelReason: String?, val read: Boolean)

data class InstrumentRow(val ticker: String, val name: String, val sector: String, val price: Double?, val date: String?,
                         val kind: String?, val sourceType: String?, val freshnessOk: Boolean)
