package com.kenan.trader

import android.Manifest
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.content.SharedPreferences
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.text.InputType
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.HorizontalScrollView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import org.json.JSONObject
import java.io.File
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale

/**
 * Three pages (Home, Signals, Settings) in a dark green style. Every number on screen comes from the bot itself (its feeds and its journal);
 * nothing is invented, and a small journal is labelled as too small to judge. The app only shows signals: it never places an order.
 */
class MainActivity : Activity() {
    private var BG: Int = 0xFF0B1220.toInt()
    private var CARD: Int = 0xFF111A2B.toInt()
    private var LINE: Int = 0xFF1F3A33.toInt()
    private var GREEN: Int = 0xFF19C37D.toInt()      // the accent colour of the chosen theme
    private var RED: Int = 0xFFE05C5C.toInt()
    private var GOLD: Int = 0xFFE0B04C.toInt()
    private var TEXT: Int = 0xFFFFFFFF.toInt()
    private var MUTED: Int = 0xFF8A94A6.toInt()
    private var ONACC: Int = 0xFF04140D.toInt()      // text on an accent-coloured button
    private var NAVSEL: Int = 0xFF123127.toInt()     // selected tab background
    private var FIELD: Int = 0xFF0E1626.toInt()      // input field background
    private var radiusScale: Float = 1.0f              // corner style: round / medium / sharp
    private var themeName: String = "green"

    /** Colour themes: [bg, card, line, accent, gold, red, text, muted, onAccent, navSelected, field]. */
    private val themes: LinkedHashMap<String, LongArray> = linkedMapOf(
        "green" to longArrayOf(0xFF0B1220, 0xFF131D31, 0xFF1F3A33, 0xFF10B981, 0xFFE0B04C, 0xFFEF4444, 0xFFFFFFFF, 0xFF8A94A6, 0xFF04140D, 0xFF123127, 0xFF0E1626),
        "blue" to longArrayOf(0xFF0A1020, 0xFF111B33, 0xFF1E3A6B, 0xFF4C8DFF, 0xFFE0B04C, 0xFFE05C5C, 0xFFFFFFFF, 0xFF8A94A6, 0xFF04101F, 0xFF14284D, 0xFF0D1730),
        "gold" to longArrayOf(0xFF0F0D08, 0xFF1A160C, 0xFF3D3318, 0xFFE0B04C, 0xFF19C37D, 0xFFE05C5C, 0xFFFFFFFF, 0xFF9A927F, 0xFF1A1405, 0xFF2E2610, 0xFF140F06),
        "light" to longArrayOf(0xFFF4F6FA, 0xFFFFFFFF, 0xFFD9E0EA, 0xFF0F9D65, 0xFFB7791F, 0xFFD64545, 0xFF101828, 0xFF667085, 0xFFFFFFFF, 0xFFE3F4EC, 0xFFF1F4F9)
    )
    private val themeLabels: LinkedHashMap<String, String> = linkedMapOf("green" to "أخضر داكن", "blue" to "أزرق ليلي", "gold" to "ذهبي", "light" to "فاتح")
    private val shapeLabels: LinkedHashMap<Float, String> = linkedMapOf(1.0f to "دائري", 0.5f to "متوسط", 0.15f to "حاد")

    private fun applyTheme() {
        val t = themes[themeName] ?: themes.getValue("green")
        BG = t[0].toInt(); CARD = t[1].toInt(); LINE = t[2].toInt(); GREEN = t[3].toInt(); GOLD = t[4].toInt(); RED = t[5].toInt()
        TEXT = t[6].toInt(); MUTED = t[7].toInt(); ONACC = t[8].toInt(); NAVSEL = t[9].toInt(); FIELD = t[10].toInt()
    }

    private lateinit var prefs: SharedPreferences
    private val handler: Handler = Handler(Looper.getMainLooper())
    private val pages = ArrayList<View>()
    private val navs = ArrayList<TextView>()
    private val fields = LinkedHashMap<String, EditText>()

    private lateinit var greeting: TextView
    private lateinit var statusPill: TextView
    private lateinit var toggle: Button
    private lateinit var perf: LinearLayout
    private lateinit var marketsRow: LinearLayout
    private lateinit var signalsBox: LinearLayout
    private lateinit var weekly: LinearLayout
    private lateinit var chartTitle: TextView
    private lateinit var chartChips: LinearLayout
    private lateinit var chartView: ChartView
    private lateinit var chartNote: TextView
    private var chartMarket: String? = null
    private lateinit var protoCard: LinearLayout
    private lateinit var verdictCard: LinearLayout
    private var highOnly = false                              // trades list filter: high confluence only (80+/100 and R:R >= 1:2)
    private var tradesTab: String = "alerts"               // alerts | open | closed
    private lateinit var tradesChips: LinearLayout

    private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()

    private fun shape(color: Int, radius: Int, stroke: Int? = null) = GradientDrawable().apply {
        setColor(color)
        cornerRadius = dp(radius).toFloat() * radiusScale
        if (stroke != null) setStroke(dp(1), stroke)
    }

    private fun tv(text: String, size: Float, color: Int = TEXT, bold: Boolean = false) = TextView(this).apply {
        this.text = text
        textSize = size
        setTextColor(color)
        if (bold) setTypeface(typeface, Typeface.BOLD)
    }

    private fun card(stroke: Int = LINE): LinearLayout = LinearLayout(this).apply {
        orientation = LinearLayout.VERTICAL
        background = shape(CARD, 20, stroke)
        setPadding(dp(16), dp(14), dp(16), dp(14))
        layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { setMargins(0, dp(8), 0, dp(8)) }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        prefs = getSharedPreferences("kenan", Context.MODE_PRIVATE)
        themeName = prefs.getString("theme", "green") ?: "green"
        radiusScale = prefs.getFloat("radius", 1.0f)
        applyTheme()
        window.statusBarColor = BG
        window.navigationBarColor = BG
        if (themeName == "light" && Build.VERSION.SDK_INT >= 23) window.decorView.systemUiVisibility = View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR

        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(BG)
            layoutDirection = View.LAYOUT_DIRECTION_RTL
        }
        val header = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(20), dp(18), dp(20), dp(10))
        }
        val avatar = TextView(this).apply {
            text = "K"
            textSize = 20f
            setTextColor(GREEN)
            setTypeface(typeface, Typeface.BOLD)
            gravity = Gravity.CENTER
            background = GradientDrawable().apply { shape = GradientDrawable.OVAL; setColor(CARD); setStroke(dp(1), GREEN) }
            layoutParams = LinearLayout.LayoutParams(dp(54), dp(54)).apply { marginEnd = dp(14) }
        }
        header.addView(avatar)
        val titles = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        titles.addView(tv("Kenan Trader AI", 22f, TEXT, true))
        titles.addView(tv("أفكار إشارات للذهب والمؤشرات والعملات الرقمية", 12f, MUTED))
        header.addView(titles)
        root.addView(header)

        val body = FrameLayout(this)
        pages.add(buildHome())
        pages.add(buildSignals())
        pages.add(buildChart())
        pages.add(buildOffice())
        pages.add(buildSettings())
        pages.forEach { body.addView(it) }
        root.addView(body, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))

        val nav = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            setBackgroundColor(CARD)
            setPadding(dp(8), dp(8), dp(8), dp(8))
        }
        listOf("🏠\nالرئيسية", "🔔\nالصفقات", "📈\nالشارت", "🧰\nالمكتب", "⚙️\nالإعدادات").forEachIndexed { i, label ->
            val t = tv(label, 12f, MUTED).apply {
                gravity = Gravity.CENTER
                setPadding(dp(4), dp(8), dp(4), dp(8))
                setOnClickListener { show(i) }
            }
            navs.add(t)
            nav.addView(t, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { setMargins(dp(4), 0, dp(4), 0) })
        }
        root.addView(nav)
        setContentView(root)
        show(0)
        openFromIntent(intent)
        if (Build.VERSION.SDK_INT >= 33) requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1)
    }

    /** A tap on a CONFIRMED notification opens the Trades page on «مفتوحة» (the trade the bot now follows). */
    private fun openFromIntent(it: Intent?) {
        val tab = it?.getStringExtra("open_tab")
        if (tab == "open" || tab == "opps") {
            tradesTab = tab
            val target = it.getStringExtra("target_id")
            if (tab == "open" && !target.isNullOrEmpty()) highlightId = target       // the notified trade is framed and blinked once
            show(1)
            refresh()                                                                 // re-read the snapshot now (it also redraws the trade cards), not on the next 5 s tick
            it.removeExtra("open_tab")
            it.removeExtra("target_id")
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        openFromIntent(intent)
    }

    private fun show(i: Int) {
        pages.forEachIndexed { k, p -> p.visibility = if (k == i) View.VISIBLE else View.GONE }
        navs.forEachIndexed { k, t ->
            t.setTextColor(if (k == i) GREEN else MUTED)
            t.background = if (k == i) shape(NAVSEL, 18) else null
        }
    }

    private fun scroll(content: View): ScrollView = ScrollView(this).apply {
        isFillViewport = true
        setPadding(dp(16), 0, dp(16), dp(8))
        addView(content)
    }

    // ------------------------------------------------------------------------------ Home
    private fun buildHome(): View {
        val col = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }

        val top = card(GREEN)
        greeting = tv("", 20f, TEXT, true)
        top.addView(greeting)
        top.addView(tv("إشارات فقط. لا ينفّذ التطبيق أي صفقة ولا يضع أوامر. الدخول عند [UNIFIED CONFIRMED] فقط وبقرارك في MT5.", 12f, MUTED))
        statusPill = tv("", 13f, GREEN, true).apply { setPadding(0, dp(10), 0, dp(6)) }
        top.addView(statusPill)
        toggle = Button(this).apply {
            setTextColor(ONACC)
            background = shape(GREEN, 14)
            setOnClickListener { onToggle() }
        }
        top.addView(toggle)
        col.addView(top)

        verdictCard = card(GOLD)
        col.addView(verdictCard)
        perf = card(GREEN)
        col.addView(perf)
        weekly = card(GOLD)
        col.addView(weekly)
        protoCard = card(LINE)
        col.addView(protoCard)

        col.addView(tv("نظرة عامة على السوق", 18f, TEXT, true).apply { setPadding(dp(4), dp(10), 0, dp(2)) })
        marketsRow = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        col.addView(HorizontalScrollView(this).apply { isHorizontalScrollBarEnabled = false; addView(marketsRow) })
        return scroll(col)
    }

    private fun stat(value: String, label: String, color: Int = TEXT): View = LinearLayout(this).apply {
        orientation = LinearLayout.VERTICAL
        gravity = Gravity.CENTER
        addView(tv(value, 22f, color, true).apply { gravity = Gravity.CENTER })
        addView(tv(label, 11f, MUTED).apply { gravity = Gravity.CENTER })
        layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
    }

    private fun snapshot(): JSONObject? = try {
        JSONObject(File(File(filesDir, "bot"), "app_snapshot.json").readText())
    } catch (e: Exception) {
        null
    }

    private fun renderPerf(s: JSONObject?) {
        perf.removeAllViews()
        perf.addView(tv("الأداء المقاس من سجل البوت", 16f, TEXT, true))
        val st = s?.optJSONObject("stats")
        if (st == null || st.optInt("trades") == 0) {
            perf.addView(tv("لا توجد صفقات مسجلة بعد. لن تظهر نسبة نجاح قبل أن يسجّل البوت صفقات حقيقية.", 13f, MUTED).apply { setPadding(0, dp(8), 0, 0) })
            perf.addView(chip("افتح الصفقات المغلقة ◂", false) { tradesTab = "closed"; show(1); renderSignals() })
            return
        }
        val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; setPadding(0, dp(10), 0, dp(6)) }
        row.addView(stat("${st.optInt("wins")}W / ${st.optInt("losses")}L", "السجل", GOLD))
        row.addView(stat(String.format(Locale.US, "%+.1fR", st.optDouble("total_r")), "إجمالي R", if (st.optDouble("total_r") >= 0) GREEN else RED))
        row.addView(stat(String.format(Locale.US, "%.0f%%", st.optDouble("win_rate")), "نسبة الربح", GREEN))
        perf.addView(row)
        if (!st.optBoolean("enough")) {
            perf.addView(tv("العينة صغيرة (${st.optInt("trades")} من ${st.optInt("min_sample")} صفقة): الأرقام لا تصلح للحكم على الاستراتيجية.", 12f, GOLD))
        }
    }

    /** The merged reading of all alerts / modules per market and the plain result: ENTER (with the plan), WAIT (with what is missing) or IGNORE. */
    private fun renderVerdicts(s: JSONObject?) {
        verdictCard.removeAllViews()
        val vh = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL }
        vh.addView(tv("الحكم الآن", 16f, TEXT, true).apply { layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f) })
        vh.addView(chip("🔄 تحديث الآن", true) {
            refresh()
            android.widget.Toast.makeText(this, "قُرئت أحدث لقطة من البوت", android.widget.Toast.LENGTH_SHORT).show()
        })
        verdictCard.addView(vh)
        val scan = s?.optJSONObject("market_state")?.optLong("scan_ts", 0L) ?: 0L
        val upd = if (scan > 0) scan else (s?.optLong("updated", 0L) ?: 0L)
        verdictCard.addView(tv(if (upd > 0) "آخر فحص ناجح: " + SimpleDateFormat("dd/MM HH:mm", Locale.US).format(Date(upd * 1000)) + " (دمج كل التنبيهات)" else "لا يوجد فحص ناجح بعد: فعّل البوت من الأعلى.", 11f, MUTED))
        val v = s?.optJSONObject("verdicts")
        if (v == null || v.length() == 0) {
            verdictCard.addView(tv("بانتظار أول فحص للأسواق بعد التفعيل.", 13f, MUTED).apply { setPadding(0, dp(6), 0, 0) })
            return
        }
        for (k in v.keys().asSequence().toList().sorted()) {
            val o = v.getJSONObject(k)
            val res = o.optString("result")
            val col = when (res) { "ENTER" -> GREEN; "WAIT" -> GOLD; else -> MUTED }
            val word = when (res) { "ENTER" -> "ادخل حسب الخطة"; "WAIT" -> "انتظر"; else -> "تجاهل" }
            val side = o.optString("side").uppercase().let { if (it.isEmpty() || it == "NULL") "" else " $it" }
            verdictCard.addView(tv("$k$side  —  $word", 15f, col, true).apply { setPadding(0, dp(10), 0, dp(2)) })
            val score = if (o.isNull("score")) "-" else String.format(Locale.US, "%.0f", o.optDouble("score"))
            val mods = o.optJSONObject("modules")
            val ml = StringBuilder()
            if (mods != null) for (n in mods.keys()) ml.append(n + " " + mods.optString(n) + "  ")
            verdictCard.addView(tv("النقاط $score من ${o.optInt("threshold")}  |  $ml", 11f, MUTED))
            val plan = o.optJSONObject("plan")
            if (plan != null) {
                verdictCard.addView(tv("Entry ${num(plan.optDouble("entry", Double.NaN))} | SL ${num(plan.optDouble("sl", Double.NaN))}\nTP1 ${num(plan.optDouble("tp1", Double.NaN))} | TP2 ${num(plan.optDouble("tp2", Double.NaN))}", 13f, TEXT, true))
            }
            val rs = o.optJSONArray("reasons")
            if (res != "ENTER" && rs != null) for (i in 0 until rs.length()) verdictCard.addView(tv("• " + rs.optString(i), 11f, MUTED))
            val ms = o.optJSONArray("missing")
            if (res != "ENTER" && ms != null && ms.length() > 0) {
                val names = (0 until ms.length()).joinToString("، ") { ms.optString(it) }
                verdictCard.addView(tv("ناقص في السلسلة الأساسية: $names", 11f, GOLD))
            }
            if (o.optBoolean("stale")) verdictCard.addView(tv("آخر قراءة قديمة (أكثر من 30 دقيقة)", 11f, RED))
        }
        verdictCard.addView(tv("نتيجة تجميعية للمعلومة. القرار والتنفيذ لك في MT5، ولا ضمان للنجاح.", 10f, MUTED).apply { setPadding(0, dp(8), 0, 0) })
    }

    /** What the engines see now: kill zone (Amman), loss streak, Asian range / sweeps per market, the extra-strategy ideas, and the observing counters. */
    private fun renderProtocol(s: JSONObject?) {
        protoCard.removeAllViews()
        protoCard.addView(tv("حالة النظام الآن", 16f, TEXT, true))
        val p = s?.optJSONObject("protocol")
        if (p == null) {
            protoCard.addView(tv("بانتظار أول فحص للأسواق بعد التفعيل.", 13f, MUTED).apply { setPadding(0, dp(6), 0, 0) })
            return
        }
        val ms = s.optJSONObject("market_state")
        if (ms != null) {
            val wk = ms.optBoolean("weekend")
            val cl = ms.optJSONArray("closed")
            protoCard.addView(tv(if (wk) "🔒 عطلة نهاية الأسبوع: الأسواق مغلقة عدا الكريبتو (BTCUSD مفتوح). لا تأكيدات جديدة على الذهب والفوركس والمؤشرات حتى الافتتاح."
                                 else if (cl != null && cl.length() > 0) "بعض الأسواق مغلقة الآن" else "🟢 الأسواق مفتوحة", 12f, if (wk) GOLD else GREEN, true).apply { setPadding(0, dp(6), 0, dp(2)) })
        }
        val mst = s.optJSONObject("market_status")
        if (mst != null) {
            protoCard.addView(tv("MARKET STATUS", 13f, TEXT, true).apply { setPadding(0, dp(8), 0, dp(2)) })
            val rows = mst.optJSONArray("rows")
            if (rows != null) for (i in 0 until rows.length()) {
                val r = rows.getJSONObject(i)
                val stt = r.optString("state")
                val dts = r.optLong("data_ts", 0L)
                val hm = if (dts > 0) " | بيانات " + java.text.SimpleDateFormat("HH:mm", java.util.Locale.US).format(java.util.Date(dts * 1000)) else ""
                val why = if (r.optBoolean("tradable")) "مراقبة" else r.optString("reason")
                protoCard.addView(tv("${r.optString("market")} — $stt — $why$hm", 11f, if (stt == "OPEN") GREEN else if (stt == "EARLY_CLOSE") GOLD else MUTED))
            }
        }
        val zone = p.optString("kill_zone")
        protoCard.addView(tv(if (zone.isNotEmpty() && zone != "null") "داخل نافذة التداول: $zone (بتوقيت عمّان)" else "خارج نوافذ التداول (لندن 10:00-12:00، نيويورك 15:30-18:30 عمّان)",
            13f, if (zone.isNotEmpty() && zone != "null") GREEN else GOLD, true).apply { setPadding(0, dp(6), 0, dp(2)) })
        val br = p.optJSONObject("breaker")
        if (br != null) protoCard.addView(tv(if (br.optBoolean("halt")) "توقف: خسارتان متتاليتان اليوم، لا إشارات جديدة" else "خسائر متتالية اليوم: ${br.optInt("streak")} من 2", 12f, if (br.optBoolean("halt")) RED else MUTED))
        val mk = p.optJSONObject("markets")
        if (mk != null) for (k in mk.keys().asSequence().toList().sorted()) {
            val o = mk.getJSONObject(k)
            val line = StringBuilder(k)
            val a = o.optJSONObject("asian")
            if (a != null) line.append("  آسيا ${num(a.optDouble("low"))} - ${num(a.optDouble("high"))}")
            val sw = o.optJSONArray("sweeps")
            if (sw != null && sw.length() > 0) {
                line.append("  | سحب سيولة: ")
                for (i in 0 until sw.length()) line.append(sw.getJSONObject(i).optString("level") + (if (sw.getJSONObject(i).optString("side") == "buy") "↑ " else "↓ "))
            }
            val ideas = p.optJSONObject("ideas")?.optJSONObject(k)
            if (ideas != null) {
                line.append("  | أفكار: ")
                for (n in ideas.keys()) line.append(n + " " + ideas.getJSONObject(n).optString("side").uppercase() + " ")
            }
            protoCard.addView(tv(line.toString(), 12f, TEXT).apply { setPadding(0, dp(4), 0, 0) })
        }
        val c = p.optJSONObject("counts")
        if (c != null) protoCard.addView(tv("تقييم الإشارات (مراقبة${if (p.optBoolean("enforce")) "، منع الرفض مفعّل" else " فقط، لا شيء يُمنع"}): A+ ${c.optInt("aplus")} | B ${c.optInt("b")} | رفض ${c.optInt("reject")} من ${c.optInt("checked")}", 11f, MUTED).apply { setPadding(0, dp(6), 0, 0) })
    }

    private fun renderWeekly(s: JSONObject?) {
        weekly.removeAllViews()
        weekly.addView(tv("أسبوعك", 16f, TEXT, true))
        val w = s?.optJSONObject("stats")?.optJSONObject("week")
        if (w == null || w.optInt("trades") == 0) {
            weekly.addView(tv("لا توجد صفقات مسجلة في آخر 7 أيام.", 13f, MUTED).apply { setPadding(0, dp(6), 0, 0) })
            weekly.addView(chip("افتح الصفقات المغلقة ◂", false) { tradesTab = "closed"; show(1); renderSignals() })
            return
        }
        val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; setPadding(0, dp(8), 0, dp(4)) }
        row.addView(stat("${w.optInt("wins")}W / ${w.optInt("losses")}L", "آخر 7 أيام", GOLD))
        row.addView(stat(String.format(Locale.US, "%+.1fR", w.optDouble("total_r")), "صافي R", if (w.optDouble("total_r") >= 0) GREEN else RED))
        weekly.addView(row)
        weekly.addView(tv("أرقام سجل البوت فقط، وعدد قليل من الصفقات لا يكفي للحكم.", 11f, MUTED))
    }

    private var pricesNow: JSONObject? = null

    /** (text, colour) for the data stamp of a market: live / cache / stale with the candle time and the source; stale or implausible data is red and says so. */
    private fun feedLine(f: JSONObject?, fmt: SimpleDateFormat): Pair<String, Int> {
        if (f == null) return "مصدر السعر غير معروف (بيانات قديمة؟)" to MUTED
        val st = f.optString("status")
        val t = if (f.optLong("candle_ts") > 0) fmt.format(Date(f.optLong("candle_ts") * 1000)) else "?"
        val src = f.optString("source").substringAfter(":")
        return when {
            st == "closed" -> "السوق مغلق · آخر سعر $t" to MUTED
            !f.optBoolean("ok", false) -> {
                val why = f.optJSONArray("problems")?.optString(0)?.substringBefore(":") ?: ""
                "⚠ بيانات قديمة / غير محدثة ($why) · $t" to RED
            }
            st == "cache" -> "📡 مخزّن (cache) · $src · $t" to GOLD
            else -> "📡 حي · $src · $t" to MUTED
        }
    }

    private fun renderMarkets(s: JSONObject?) {
        marketsRow.removeAllViews()
        val prices = s?.optJSONObject("prices")
        pricesNow = prices
        if (prices == null || prices.length() == 0) {
            marketsRow.addView(tv("بانتظار أول فحص للأسواق بعد التفعيل...", 13f, MUTED).apply { setPadding(dp(4), dp(8), dp(4), dp(8)) })
            return
        }
        val fmt = SimpleDateFormat("HH:mm", Locale.US)
        val keys = prices.keys().asSequence().toList().sorted()
        for (k in keys) {
            val p = prices.getJSONObject(k)
            val c = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                background = shape(CARD, 18, LINE)
                setPadding(dp(16), dp(12), dp(16), dp(12))
                layoutParams = LinearLayout.LayoutParams(dp(150), ViewGroup.LayoutParams.WRAP_CONTENT).apply { setMargins(dp(4), dp(6), dp(4), dp(6)) }
            }
            c.addView(tv(k, 15f, TEXT, true))
            val price = p.optDouble("price")
            c.addView(tv(if (price >= 1000) String.format(Locale.US, "%.2f", price) else String.format(Locale.US, "%.5f", price).trimEnd('0').trimEnd('.'), 20f, TEXT, true))
            if (p.isNull("change_pct")) {
                c.addView(tv("التغير 24س: غير متوفر", 11f, MUTED))
            } else {
                val ch = p.optDouble("change_pct")
                c.addView(tv(String.format(Locale.US, "%+.2f%%", ch), 14f, if (ch >= 0) GREEN else RED, true))
            }
            val fl = feedLine(p.optJSONObject("feed"), fmt)
            c.addView(tv(fl.first, 10f, fl.second))
            marketsRow.addView(c)
        }
    }

    // ------------------------------------------------------------------------------ Signals
    private fun buildSignals(): View {
        signalsBox = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        tradesChips = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        val col = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        col.addView(tradesChips)
        col.addView(signalsBox)
        return scroll(col)
    }

    private fun num(v: Double): String =
        if (v.isNaN()) "-" else if (Math.abs(v) >= 1000) String.format(Locale.US, "%.2f", v) else String.format(Locale.US, "%.5f", v).trimEnd('0').trimEnd('.')

    private fun copyText(label: String, value: String) {
        val cm = getSystemService(Context.CLIPBOARD_SERVICE) as android.content.ClipboardManager
        cm.setPrimaryClip(android.content.ClipData.newPlainText(label, value))
        android.widget.Toast.makeText(this, "تم نسخ $label", android.widget.Toast.LENGTH_SHORT).show()
    }

    private fun badge(text: String, bg: Int, fg: Int): TextView = tv(text, 12f, fg, true).apply {
        background = shape(bg, 10)
        setPadding(dp(10), dp(4), dp(10), dp(4))
        layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { marginEnd = dp(8) }
    }

    /** A price you can tap to copy. */
    private fun priceCell(name: String, v: Double, color: Int): View = LinearLayout(this).apply {
        orientation = LinearLayout.VERTICAL
        gravity = Gravity.CENTER
        background = shape(FIELD, 12, LINE)
        setPadding(dp(6), dp(8), dp(6), dp(8))
        layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { setMargins(dp(3), dp(3), dp(3), dp(3)) }
        addView(tv(name, 11f, MUTED))
        addView(tv(num(v), 13f, color, true))
        setOnClickListener { copyText(name, num(v)) }
    }

    /** One trade card: BUY / SELL badge, grade, live status, tap-to-copy Entry / SL / TP1 / TP2 / TP3, the Arabic reasons, and the full analysis. */
    /** High confluence = score 80+/100 and a real R:R of at least 1:2 (read from the card's own numbers; nothing invented). */
    private fun isHigh(o: JSONObject): Boolean {
        val sc = if (o.isNull("score")) Double.NaN else o.optDouble("score")
        val e = o.optDouble("entry", Double.NaN); val sl = o.optDouble("sl", Double.NaN); val tp = o.optDouble("tp2", Double.NaN)
        val risk = Math.abs(e - sl)
        if (sc.isNaN() || e.isNaN() || sl.isNaN() || tp.isNaN() || risk == 0.0) return false
        return sc >= 80.0 && Math.abs(tp - e) / risk >= 2.0
    }

    /** Automatic assessment (rule-based, from the bot; no key, no network). A missing field shows «AI: N/A» and never breaks the card. */
    private fun addAiBlock(c: LinearLayout, o: JSONObject) {
        val fl = feedLine(pricesNow?.optJSONObject(o.optString("market"))?.optJSONObject("feed"), SimpleDateFormat("HH:mm", Locale.US))
        c.addView(tv(fl.first, 11f, fl.second))
        val v = o.optString("ai_verdict", "N/A").ifEmpty { "N/A" }
        val (txt, col) = when (v) {
            "APPROVE" -> "تقييم آلي: موافقة ✔" to GREEN
            "CAUTION" -> "تقييم آلي: حذر ⚠" to GOLD
            "REJECT" -> "تقييم آلي: مرفوض ✖" to RED
            else -> "تقييم آلي: غير متوفر لهذه البطاقة (صفقة قديمة أو بيانات ناقصة)" to MUTED
        }
        val sc = if (o.isNull("ai_score")) "" else "  ${o.optInt("ai_score")}/100"
        c.addView(tv(txt + sc, 12f, col, true).apply { setPadding(0, dp(4), 0, 0) })
        val sm = o.optString("ai_summary")
        if (v != "N/A" && sm.isNotEmpty() && sm != "null") c.addView(tv(sm, 11f, MUTED))
        val rn = o.optString("ai_risk_note")
        if (rn.isNotEmpty() && rn != "null") c.addView(tv("⚠ $rn", 11f, GOLD))
        val pk = packLine(o)
        if (pk.isNotEmpty()) c.addView(tv(pk, 11f, MUTED))
    }

    /** One line from the bot's skills package (RSI, structure, session, false breakout); empty when the card has none. */
    private fun packLine(o: JSONObject): String {
        val p = o.optJSONObject("ai_pack") ?: return ""
        val parts = ArrayList<String>()
        if (p.has("rsi")) parts.add(String.format(Locale.US, "RSI %.0f", p.optDouble("rsi")))
        if (p.optString("structure").isNotEmpty()) parts.add(p.optString("structure"))
        if (p.optString("divergence").isNotEmpty()) parts.add("دايفرجنس " + p.optString("divergence"))
        if (p.optString("false_breakout").isNotEmpty()) parts.add("اختراق كاذب")
        if (p.optString("session").isNotEmpty() && p.optString("session") != "null") parts.add(p.optString("session"))
        return if (parts.isEmpty()) "" else "📊 " + parts.joinToString(" · ")
    }

    private val aiCache = HashMap<String, String>()           // the free analysis of a card, kept until the app closes
    private var highlightId: String? = null                   // a CONFIRMED card reached from the Office screen: framed and blinked once

    /** Free local analysis: the bot's own rule-based assessment (or, for older rows, the same rules on the card's numbers). No internet, no key, no cost. */
    private fun localAnalysis(o: JSONObject): String {
        val e = o.optDouble("entry", Double.NaN); val sl = o.optDouble("sl", Double.NaN); val tp = o.optDouble("tp2", Double.NaN)
        val risk = Math.abs(e - sl)
        val rr = if (e.isNaN() || sl.isNaN() || tp.isNaN() || risk == 0.0) Double.NaN else Math.abs(tp - e) / risk
        val sc = if (o.isNull("score")) Double.NaN else o.optDouble("score")
        val notes = ArrayList<String>()
        if (o.optBoolean("counter_trend")) notes.add("عكس اتجاه H1: استخدم نصف المخاطرة")
        if (!rr.isNaN() && rr < 2.0) notes.add(String.format(Locale.US, "R:R الحقيقي 1:%.1f أقل من 1:2", rr))
        val bot = o.optString("ai_risk_note")
        if (bot.isNotEmpty() && bot != "null") notes.add(bot)
        var v = o.optString("ai_verdict", "N/A")
        if (v == "N/A" || v.isEmpty()) {
            v = if (rr.isNaN() && sc.isNaN()) "N/A" else if (!rr.isNaN() && rr < 1.5) "REJECT" else if (!sc.isNaN() && sc >= 80.0 && !rr.isNaN() && rr >= 2.0 && notes.isEmpty()) "APPROVE" else "CAUTION"
        }
        val word = when (v) { "APPROVE" -> "موافقة ✔"; "REJECT" -> "مرفوض ✖"; "CAUTION" -> "حذر ⚠"; else -> "لا توجد بيانات كافية في هذه البطاقة (صفقة قديمة)" }
        val sb = StringBuilder("🤖 تحليل مجاني محلي (قواعد البوت، يعمل بدون إنترنت أو مفتاح)\nالحكم: $word")
        if (!sc.isNaN()) sb.append(String.format(Locale.US, "\nدرجة التوافق: %.0f/100", sc))
        if (!rr.isNaN()) sb.append(String.format(Locale.US, "\nR:R إلى TP2: 1:%.1f", rr))
        val sm = o.optString("ai_summary")
        if (sm.isNotEmpty() && sm != "null" && !sm.startsWith("AI: N/A")) sb.append("\n").append(sm)
        val stt = o.optString("ai_status")
        if (stt == "limited") sb.append("\nالحالة: محلي محدود (لا شموع تأكيد متاحة، تحليل من الأرقام فقط)")
        else if (stt == "local") sb.append("\nالحالة: محلي كامل (RSI والهيكل وFVG من شموع التأكيد)")
        else if (v == "N/A") sb.append("\nAI: N/A — لا توجد بيانات كافية في هذه البطاقة؛ التنبيهات لا تتأثر.")
        val pk = packLine(o)
        if (pk.isNotEmpty()) sb.append("\n").append(pk)
        for (n in notes) sb.append("\n⚠ ").append(n)
        sb.append("\nرأي آلي للمعلومة فقط؛ القرار لك في MT5.")
        return sb.toString()
    }

    /** Free local reading of an OPPORTUNITY card (not yet a trade): the stage, what is missing, the score gap, H1 and session. Advice to wait or act; never an order. */
    private fun localOppAnalysis(o: JSONObject): String {
        val st = o.optString("status")
        val sb = StringBuilder("🤖 تحليل مجاني محلي للفرصة (قواعد البوت، بدون إنترنت أو مفتاح)\n")
        sb.append("${o.optString("market")} ${if (o.optString("side") == "buy") "شراء" else "بيع"}: ")
        sb.append(when (st) {
            "WATCH" -> "مراقبة فقط: الفكرة ظهرت ولم يصل السعر لمنطقة الدخول. لا تفعل شيئًا الآن."
            "AWAITING_CONFIRMATION" -> "ARMED: السعر عند المنطقة وتنتظر شمعة التأكيد وباقي الشروط. انتظر ولا تدخل قبل تنبيه UNIFIED CONFIRMED."
            "CONFIRMED_ENTRY" -> if (o.has("valid") && !o.optBoolean("valid")) "مؤكدة لكن انتهت مهلة الدخول: لا تدخل الآن." else "دخول مؤكد من المحرك الموحد: راجع السبريد والخبر ثم قرر بنفسك في MT5."
            "INVALIDATED" -> "أُبطلت: لا تدخل، وابحث عن فكرة جديدة."
            "MARKET_CLOSED" -> "السوق أُغلق (عطلة أو خارج الجلسة): توقفت صلاحية الدخول. الفكرة لم تُبطَل، لكن لا تدخل الآن."
            "MARKET_SUSPENDED" -> "بيانات السوق قديمة أو غير متاحة: لا تدخل حتى تعود بيانات سليمة."
            else -> "انتهت صلاحيتها."
        })
        val blk = o.optString("blocked_by")
        if ((st == "WATCH" || st == "AWAITING_CONFIRMATION") && blk.isNotEmpty() && blk != "null") sb.append("\nما يمنع التأكيد الآن: ").append(blk)
        val vd = snapshot()?.optJSONObject("verdicts")?.optJSONObject(o.optString("market"))
        if ((st == "WATCH" || st == "AWAITING_CONFIRMATION") && vd != null && !vd.isNull("score")) {
            val gap = vd.optDouble("threshold") - vd.optDouble("score")
            sb.append(String.format(Locale.US, "\nدرجة التوافق %.0f من %.0f", vd.optDouble("score"), vd.optDouble("threshold")))
            if (gap > 0) sb.append(String.format(Locale.US, " (ينقصها %.0f)", gap))
        }
        val h1 = o.optString("h1"); val want = if (o.optString("side") == "buy") "up" else "down"
        if (h1 == "up" || h1 == "down") sb.append(if (h1 == want) "\nمع اتجاه H1." else "\n⚠ عكس اتجاه H1: يحتاج درجة 85+ ونصف المخاطرة.")
        if (o.optString("session").isNotEmpty() && o.optString("session") != "null") sb.append("\nالجلسة: ").append(o.optString("session"))
        sb.append("\nرأي آلي للمعلومة فقط؛ القرار لك في MT5.")
        return sb.toString()
    }

    private fun addAiButton(c: LinearLayout, o: JSONObject, opp: Boolean = false) {
        val id = if (opp) "opp|" + o.optString("key") else o.optString("id").ifEmpty { o.optString("market") + o.optString("entry") }
        val out = tv(aiCache[id] ?: "", 12f, TEXT).apply { setPadding(0, dp(4), 0, 0); visibility = if (aiCache.containsKey(id)) View.VISIBLE else View.GONE }
        val btn = chip("🤖 تحليل AI (مجاني)", false) {}
        btn.setOnClickListener {
            val t = if (opp) localOppAnalysis(o) else localAnalysis(o)
            aiCache[id] = t
            out.text = t; out.visibility = View.VISIBLE
        }
        c.addView(btn)
        c.addView(out)
    }

    private fun tradeCard(o: JSONObject, closed: Boolean): View {
        val buy = o.optString("side") == "buy"
        val st = o.optString("state")
        val c = card(if (closed) LINE else if (buy) GREEN else RED)
        if (!closed && highlightId != null && o.optString("id") == highlightId) {      // reached from the Office button: gold frame and a light blink, once
            c.background = shape(CARD, 20, GOLD)
            android.animation.ObjectAnimator.ofFloat(c, "alpha", 1f, 0.35f, 1f).apply { duration = 700; repeatCount = 2 }.start()
            highlightId = null
        }
        val head = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL }
        head.addView(badge(if (buy) "BUY" else "SELL", if (buy) GREEN else RED, ONACC))
        head.addView(tv(o.optString("market"), 17f, TEXT, true).apply { layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f) })
        val g = o.optString("grade")
        if (g == "REJECT") head.addView(badge("مراقبة: كان سيُرفض", LINE, TEXT)) else if (g.isNotEmpty() && g != "null") head.addView(badge("Grade $g", GOLD, ONACC))
        if (isHigh(o)) head.addView(badge("★ توافق عالٍ", GREEN, ONACC))
        c.addView(head)
        if (o.optString("confirm_tf").isNotEmpty() && o.optString("confirm_tf") != "null") c.addView(tv("Confirmation TF: " + o.optString("confirm_tf"), 12f, MUTED).apply { setPadding(0, dp(2), 0, 0) })
        addAiBlock(c, o)
        addAiButton(c, o)
        val label = when (st) {
            "CONFIRMED" -> if (o.optBoolean("valid")) "مؤكدة وصالحة للدخول (أمر سوق بيدك)" else "مؤكدة، انتهت مهلة الدخول (تابع إدارتها فقط)"
            "WARNING" -> "تحذير: التأكيد ضعف، أدِرها بنفسك"
            "ACTIVE_BE" -> "وصلت TP1: الوقف عند الدخول (Break-even)"
            "TP1_HIT" -> "وصلت TP1 (1:2): أغلق 50% والوقف عند الدخول"
            "TP2_HIT" -> "وصلت TP2 (1:3.5): أغلق 30% والباقي نحو TP3"
            "CLOSED_WIN" -> "اكتملت: وصلت TP3 (1:5)"
            "CLOSED_SL" -> "ضُرب الوقف قبل أي هدف"
            "CLOSED_BE" -> "أُغلقت عند الدخول بعد أخذ جزء من الأهداف"
            "TP_HIT" -> "وصلت الهدف"
            "LOSS" -> "ضُرب الوقف"
            "INVALIDATED" -> "أُلغيت"
            "EXPIRED" -> "انتهت صلاحيتها"
            else -> st
        }
        c.addView(tv(label, 13f, if (st == "TP_HIT" || st == "CLOSED_WIN" || st == "TP1_HIT" || st == "TP2_HIT") GREEN else if (st == "LOSS" || st == "CLOSED_SL") RED else GOLD, true).apply { setPadding(0, dp(6), 0, dp(6)) })
        if (!o.isNull("ladder_r") && o.optString("ladder_state").isNotEmpty() && o.optString("ladder_state") != "null" && o.optString("ladder_state") != "OPEN")
            c.addView(tv(String.format(Locale.US, "المحقَّق بحسب السلم: %+.2fR (بافتراض اتباع 50%% / 30%% / 20%% ووقف عند الدخول بعد TP1)", o.optDouble("ladder_r")), 11f, MUTED))
        val lad = o.optJSONArray("ladder")
        val row1 = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        row1.addView(priceCell("Entry", o.optDouble("entry", Double.NaN), TEXT))
        row1.addView(priceCell("SL", o.optDouble("sl", Double.NaN), RED))
        c.addView(row1)
        val row2 = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        if (lad != null && lad.length() >= 3) {
            for (i in 0 until 3) row2.addView(priceCell("TP${i + 1}  ${listOf("1:2", "1:3.5", "1:5")[i]}", lad.optDouble(i, Double.NaN), GREEN))
        } else {
            row2.addView(priceCell("TP1", o.optDouble("tp1", Double.NaN), GREEN))
            row2.addView(priceCell("TP2", o.optDouble("tp2", Double.NaN), GREEN))
        }
        c.addView(row2)
        c.addView(tv("اضغط أي رقم لنسخه. TP1: أغلق 50% وانقل الوقف للدخول. TP2: أغلق 30%. TP3: الباقي.", 10f, MUTED).apply { setPadding(0, dp(2), 0, dp(4)) })
        val why = o.optJSONArray("why_ar")
        if (why != null && why.length() > 0) {
            c.addView(tv("لماذا هذه الصفقة؟", 12f, TEXT, true).apply { setPadding(0, dp(6), 0, dp(2)) })
            for (i in 0 until Math.min(3, why.length())) c.addView(tv("• " + why.optString(i), 12f, MUTED))
        }
        val sk = o.optJSONObject("skill")
        if (sk != null && !sk.isNull("count")) {
            val dec = when (sk.optString("decision")) { "ENTER" -> "ادخل"; "WAIT" -> "انتظر"; else -> "تجاهل" }
            val miss = sk.optJSONArray("missing")
            val names = if (miss != null && miss.length() > 0) " (ينقص: " + (0 until miss.length()).joinToString("، ") { miss.optString(it) } + ")" else ""
            c.addView(tv("المحلل 4/4: ${sk.optInt("count")}/4 ← $dec$names", 12f, if (sk.optString("decision") == "ENTER") GREEN else GOLD, true).apply { setPadding(0, dp(6), 0, 0) })
        }
        val extra = ArrayList<String>()
        if (o.optString("agree").isNotEmpty() && o.optString("agree") != "null") extra.add("${o.optString("agree")} أنظمة موافقة")
        if (!o.isNull("risk_pct")) extra.add("المخاطرة ${o.optDouble("risk_pct")}%" + (if (!o.isNull("lot")) "  |  اللوت ${String.format(Locale.US, "%.2f", o.optDouble("lot"))}" else ""))
        if (extra.isNotEmpty()) c.addView(tv(extra.joinToString("  |  "), 12f, TEXT).apply { setPadding(0, dp(6), 0, 0) })
        if (!closed) c.addView(tv("فتح الشارت ◂", 13f, GREEN, true).apply {
            background = shape(FIELD, 12, GREEN)
            setPadding(dp(14), dp(8), dp(14), dp(8))
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { setMargins(0, dp(8), 0, 0) }
            setOnClickListener { chartMarket = o.optString("market"); show(2); renderChart(snapshot()) }
        })
        val detail = o.optString("text")
        if (detail.isNotEmpty() && detail != "null") {
            val body = tv(detail, 11f, MUTED).apply { visibility = View.GONE; setPadding(0, dp(6), 0, 0) }
            c.addView(tv("تفاصيل التحليل ▾", 12f, GREEN, true).apply {
                setPadding(0, dp(8), 0, dp(2))
                setOnClickListener { body.visibility = if (body.visibility == View.GONE) View.VISIBLE else View.GONE }
            })
            c.addView(body)
        }
        val fmt = SimpleDateFormat("dd/MM HH:mm", Locale.US)
        val t = if (closed && !o.isNull("closed_ts")) o.optLong("closed_ts") else o.optLong("ts")
        c.addView(tv((if (closed) "أُغلقت " else "أُرسلت ") + fmt.format(Date(t * 1000)), 11f, MUTED))
        return c
    }

    // One card per trade opportunity: the alerts of the same idea (state flip, stage 3, retest, zone entry, IFVG retest) are grouped under one key and
    // move WATCH -> AWAITING_CONFIRMATION; only the unified engine's CONFIRMED BUY / SELL makes it CONFIRMED ENTRY. INVALIDATED ones leave the entries.
    private fun renderOpportunities() {
        val arr = snapshot()?.optJSONArray("opps_rows")
        if (arr == null || arr.length() == 0) {
            signalsBox.addView(tv("لا توجد فرص قيد المتابعة الآن. تظهر هنا كل فكرة (انقلاب حالة، مرحلة 3، إعادة اختبار) من أول تنبيه حتى التأكيد أو الإبطال.", 13f, MUTED).apply { setPadding(dp(4), dp(16), dp(4), 0) })
            return
        }
        val fmt = SimpleDateFormat("dd/MM HH:mm", Locale.US)
        var lastGroup = ""
        for (i in 0 until arr.length()) {
            val o = arr.getJSONObject(i)
            val st = o.optString("status")
            val buy = o.optString("side") == "buy"
            // Two visual groups: UNIFIED CONFIRMED (ready for manual review) first, then the preparatory cards (zone entry / state flip / stage 3 / estimate / IFVG hold).
            val group = if (st == "CONFIRMED_ENTRY") "C" else "P"
            if (group != lastGroup) {
                lastGroup = group
                signalsBox.addView(tv(if (group == "C") "✔ مؤكدة - جاهزة للمراجعة اليدوية (UNIFIED CONFIRMED)" else "◌ تحضيرية - ليست دخولاً (ZONE ENTRY / STATE FLIP / STAGE 3 / ESTIMATE / IFVG HOLD)",
                    13f, if (group == "C") GREEN else MUTED, true).apply { setPadding(dp(4), dp(10), dp(4), dp(2)) })
            }
            val (label, color) = when (st) {
                "CONFIRMED_ENTRY" -> "دخول مؤكد ✔" to GREEN
                "AWAITING_CONFIRMATION" -> "ARMED - بانتظار التأكيد" to GOLD
                "WATCH" -> "مراقبة" to MUTED
                "INVALIDATED" -> "أُبطلت ✖" to RED
                "MARKET_CLOSED" -> "السوق مغلق - توقفت صلاحية الدخول ⏸" to GOLD
                "MARKET_SUSPENDED" -> "السوق معلّق (بيانات غير صالحة) ⏸" to GOLD
                else -> "انتهت" to MUTED
            }
            val c = card(color)
            c.addView(tv("${o.optString("market")}  ${if (buy) "شراء BUY" else "بيع SELL"}", 15f, TEXT, true))
            c.addView(tv(label, 14f, color, true).apply { setPadding(0, dp(4), 0, dp(4)) })
            val meta = ArrayList<String>()
            meta.add("${o.optString("tf", "M15")}")
            if (o.optString("session").isNotEmpty() && o.optString("session") != "null") meta.add(o.optString("session"))
            val h1 = o.optString("h1")
            if (h1.isNotEmpty() && h1 != "null") meta.add("H1: " + (if (h1 == "up") "صاعد" else if (h1 == "down") "هابط" else h1))
            val tag = o.optString("h1_tag")
            val counter = tag == "COUNTER_H1" || o.optBoolean("counter_trend", false)
            if (st == "CONFIRMED_ENTRY" && tag.isNotEmpty() && tag != "null") meta.add(if (counter) "عكس H1" else if (tag == "WITH_H1") "مع H1" else "H1 غير معروف")
            if (!o.isNull("score") && st == "CONFIRMED_ENTRY") meta.add("ثقة " + Math.round(o.optDouble("score")) + "/100")
            if (st == "CONFIRMED_ENTRY" && o.optString("confirm_tf").isNotEmpty() && o.optString("confirm_tf") != "null") meta.add("Confirmation TF: " + o.optString("confirm_tf"))
            c.addView(tv(meta.joinToString("  |  "), 12f, MUTED))
            val blk = o.optString("blocked_by")
            if ((st == "WATCH" || st == "AWAITING_CONFIRMATION") && blk.isNotEmpty() && blk != "null") {
                val kindAr = when (o.optString("blocked_kind")) {
                    "TTL_EXPIRED" -> "انتهت مهلة التأكيد"; "NO_CONFIRM_CANDLE" -> "شمعة التأكيد"; "LOW_SCORE" -> "درجة التوافق"; "COUNTER_H1_GATED" -> "عكس H1 لم يستوفِ شروطه"
                    "LOW_RR" -> "نسبة R:R"; "MARKET_CLOSED" -> "السوق مغلق"; "MANDATORY_MISSING" -> "شرط أساسي ناقص"; "NO_MAIN_SIGNAL" -> "لا إشارة أساسية بعد"
                    "LOW_CONFLUENCE" -> "أدلة مستقلة غير كافية"; "CORRELATION" -> "ارتباط مع صفقة أخرى"; "FEED_LATE" -> "تأخر البيانات"; "MODULES" -> "اختلاف الاستراتيجيات"; "NEWS_BLOCK" -> "خبر عالي التأثير قريب"
                    "INVALIDATION_MISMATCH" -> "عدم تطابق مستوى الإبطال"; "WAITING_CONFIRMATION_CANDLE" -> "بانتظار إغلاق شمعة التأكيد"; "NO_SWEEP" -> "ينقص سحب السيولة المسبق"; "HARD_CONFLICT" -> "تعارض هيكلي حاد (H1 و M15)"; "SPREAD_TOO_WIDE" -> "السبريد كبير نسبة للإبطال"; "INVALIDATED" -> "أُبطلت"; else -> "شرط ناقص"
                }
                c.addView(tv("لم تتأكد بعد ($kindAr): " + blk, 11f, GOLD).apply { setPadding(0, dp(4), 0, 0) })
                o.optJSONObject("votes")?.let { v ->
                    fun names(k: String): String { val a = v.optJSONArray(k); return if (a == null || a.length() == 0) "-" else (0 until a.length()).joinToString("، ") { a.optString(it) } }
                    val cf = v.optJSONArray("conflicts")
                    val scl = v.optJSONObject("scalper")
                    val sclTxt = if (scl == null) "" else "\nScalper (ترجيح فقط): " + when (scl.optString("state")) { "SUPPORT" -> "يدعم"; "CONTRARY" -> "عكس الاتجاه"; "IGNORED" -> "متجاهَل"; else -> "غائب (محايد)" } +
                        String.format(Locale.US, " %+.1f نقطة", scl.optDouble("points"))
                    c.addView(tv("أصوات مع: " + names("for") + "  |  ضد: " + names("against") + "  |  أدلة مستقلة " + (if (v.isNull("families") || !v.has("families")) "غير مقيَّمة (لا إشارة أساسية)" else v.optInt("families").toString() + "/" + v.optInt("needed")) +
                        (if (cf != null && cf.length() > 0) "\nتعارض: " + (0 until cf.length()).joinToString("؛ ") { cf.optString(it) } else "") + sclTxt, 11f, MUTED).apply { setPadding(0, dp(2), 0, 0) })
                }
            }
            o.optJSONArray("diag")?.let { dg ->
                if ((st == "WATCH" || st == "AWAITING_CONFIRMATION") && dg.length() > 0) {
                    for (i in 0 until dg.length()) {
                        val r = dg.optJSONArray(i) ?: continue
                        val state = r.optString(1)
                        val (label, col) = when (state) { "PASS" -> "✔ تحقق" to GREEN; "FAIL" -> "✘ لم يتحقق" to RED; "PENDING" -> "… بانتظار" to GOLD; else -> "؟ لا بيانات" to MUTED }
                        c.addView(tv(label + " — " + r.optString(0) + ": " + r.optString(2), 11f, col).apply { setPadding(0, dp(1), 0, 0) })
                    }
                }
            }
            o.optJSONObject("votes")?.optString("tally")?.takeIf { it.isNotEmpty() && it != "null" }?.let { c.addView(tv("التصويت: $it", 12f, MUTED).apply { setPadding(0, dp(2), 0, 0) }) }
            if (st == "CONFIRMED_ENTRY" && o.has("valid") && !o.optBoolean("valid")) c.addView(tv("انتهت مهلة الدخول: تابع إدارة الصفقة فقط ولا تدخل الآن.", 12f, RED, true).apply { setPadding(0, dp(4), 0, 0) })
            if (st == "CONFIRMED_ENTRY" && counter) c.addView(badge("⚠ عكس H1 - مخاطرة مخفّفة (نصف المخاطرة)", RED, ONACC).apply { (layoutParams as LinearLayout.LayoutParams).setMargins(0, dp(6), 0, 0) })
            if (st != "CONFIRMED_ENTRY" && st != "INVALIDATED" && st != "EXPIRED" && st != "MARKET_CLOSED" && st != "MARKET_SUSPENDED") {
                val vd = snapshot()?.optJSONObject("verdicts")?.optJSONObject(o.optString("market"))
                if (vd != null && !vd.isNull("score")) {
                    val sc = vd.optDouble("score"); val th = vd.optDouble("threshold")
                    val gap = th - sc
                    c.addView(tv(if (gap <= 0) String.format(Locale.US, "درجة التوافق الآن %.0f (الحد %.0f): وصلت للحد، ينقص شروط التأكيد الأخرى", sc, th)
                                 else String.format(Locale.US, "درجة التوافق الآن %.0f من %.0f: ينقصها %.0f نقطة للتأكيد", sc, th, gap), 12f, if (gap <= 5) GOLD else MUTED).apply { setPadding(0, dp(4), 0, 0) })
                }
            }
            val inv = if (!o.isNull("invalidation")) o.optDouble("invalidation") else if (!o.isNull("anchor")) o.optDouble("anchor") else Double.NaN
            if (!inv.isNaN()) c.addView(tv("مستوى الإبطال: \u200E" + String.format(Locale.US, "%." + o.optInt("digits", 2) + "f", inv) + "\u200E  (Invalidation)", 12f, RED).apply { setPadding(0, dp(4), 0, 0) })
            if (st == "CONFIRMED_ENTRY") {
                val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
                if (!o.isNull("entry")) row.addView(priceCell("Entry", o.optDouble("entry"), TEXT))
                if (!o.isNull("sl")) row.addView(priceCell("SL", o.optDouble("sl"), RED))
                c.addView(row)
                val tg = o.optJSONArray("targets")
                if (tg != null && tg.length() > 0) {
                    val row2 = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
                    for (k in 0 until Math.min(3, tg.length())) row2.addView(priceCell("TP${k + 1}", tg.optDouble(k), GREEN))
                    c.addView(row2)
                }
            }
            if (st == "INVALIDATED" && o.optString("why").isNotEmpty() && o.optString("why") != "null") c.addView(tv(o.optString("why"), 11f, MUTED))
            val hist = o.optJSONArray("history")
            if (hist != null && hist.length() > 0) {
                val names = (0 until hist.length()).joinToString(" ← ") { hist.getJSONArray(it).optString(0) }
                c.addView(tv("تسلسل التنبيهات: $names", 10f, MUTED).apply { setPadding(0, dp(4), 0, 0) })
            }
            c.addView(tv("آخر تحديث " + fmt.format(Date(o.optLong("ts") * 1000)), 10f, MUTED))
            addAiButton(c, o, true)
            if (st != "INVALIDATED" && st != "EXPIRED" && st != "MARKET_CLOSED" && st != "MARKET_SUSPENDED") c.addView(tv("فتح الشارت ◂", 13f, GREEN, true).apply {
                background = shape(FIELD, 12, GREEN)
                setPadding(dp(14), dp(8), dp(14), dp(8))
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { setMargins(0, dp(8), 0, 0) }
                setOnClickListener { chartMarket = o.optString("market"); show(2); renderChart(snapshot()) }
            })
            signalsBox.addView(c)
        }
        signalsBox.addView(tv("«دخول مؤكد» يصدر فقط من المحرك الموحد (إعادة اختبار + شمعة تأكيد + عدم كسر الإبطال + مساحة للهدف). غير ذلك مراقبة فقط.", 11f, MUTED).apply { setPadding(dp(4), dp(8), dp(4), 0) })
    }

    private fun renderTrades(closed: Boolean) {
        val tr = snapshot()?.optJSONObject("trades")
        val arr = tr?.optJSONArray(if (closed) "closed" else "open")
        if (arr == null || arr.length() == 0) {
            signalsBox.addView(tv(if (closed) "لا توجد صفقات مغلقة بعد." else "لا توجد صفقات مفتوحة الآن.", 14f, MUTED).apply { setPadding(dp(4), dp(16), dp(4), 0) })
        } else {
            signalsBox.addView(tv(if (highOnly) "☑ عرض التوافق العالي فقط (80+ و R:R ≥ 1:2)" else "☐ عرض التوافق العالي فقط (80+ و R:R ≥ 1:2)", 12f, GREEN, true).apply {
                setPadding(dp(4), dp(4), dp(4), dp(8))
                setOnClickListener { highOnly = !highOnly; renderSignals() }
            })
            var shown = 0
            for (i in 0 until arr.length()) {
                val o = arr.getJSONObject(i)
                if (highOnly && !isHigh(o)) continue
                signalsBox.addView(tradeCard(o, closed)); shown++
            }
            if (shown == 0) signalsBox.addView(tv("لا توجد صفقات بتوافق عالٍ الآن.", 13f, MUTED).apply { setPadding(dp(4), dp(8), dp(4), 0) })
        }
        if (!closed) {
            signalsBox.addView(tv("«مفتوحة» تعني إشارة مؤكدة يتابعها البوت. البوت لا يعرف إن دخلتها فعلًا، فتأكد من صفقاتك في MT5.", 11f, MUTED).apply { setPadding(dp(4), dp(8), dp(4), 0) })
            return
        }
        val res = tr?.optJSONArray("results")
        if (res != null && res.length() > 0) {
            signalsBox.addView(tv("آخر النتائج المسجلة في سجل البوت", 14f, TEXT, true).apply { setPadding(dp(4), dp(14), dp(4), dp(4)) })
            for (i in 0 until res.length()) {
                val r = res.getJSONObject(i)
                val rr = r.optString("R").toDoubleOrNull()
                val c = card(if (rr != null && rr > 0) GREEN else RED)
                c.addView(tv("${r.optString("symbol")} ${r.optString("side").uppercase()}  ${if (rr != null) String.format(Locale.US, "%+.2fR", rr) else ""}", 14f, TEXT, true))
                c.addView(tv("${r.optString("time_utc")} UTC  |  ${r.optString("result")}", 11f, MUTED))
                signalsBox.addView(c)
            }
        }
    }

    private fun renderSignals() {
        signalsBox.removeAllViews()
        tradesChips.removeAllViews()
        for ((key, name) in listOf("opps" to "الفرص", "alerts" to "التنبيهات", "open" to "مفتوحة", "closed" to "مغلقة")) {
            val on = tradesTab == key
            tradesChips.addView(tv(name, 13f, if (on) ONACC else TEXT, true).apply {
                background = shape(if (on) GREEN else CARD, 16, LINE)
                setPadding(dp(16), dp(8), dp(16), dp(8))
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { setMargins(dp(4), dp(6), dp(4), dp(6)) }
                setOnClickListener { tradesTab = key; renderSignals() }
            })
        }
        if (tradesTab == "opps") {
            renderOpportunities()
            return
        }
        if (tradesTab != "alerts") {
            renderTrades(tradesTab == "closed")
            return
        }
        val err = File(filesDir, "bot_error.txt")
        if (err.exists()) {
            val c = card(RED)
            c.addView(tv("خطأ في تشغيل البوت", 14f, RED, true))
            c.addView(tv(err.readText().take(500), 11f, MUTED))
            signalsBox.addView(c)
        }
        val f = File(filesDir, "feed.jsonl")
        val lines = if (f.exists()) f.readLines().takeLast(40).reversed() else emptyList()
        if (lines.isEmpty()) {
            signalsBox.addView(tv("لا توجد تنبيهات بعد.", 14f, MUTED).apply { setPadding(dp(4), dp(16), dp(4), 0) })
            return
        }
        val fmt = SimpleDateFormat("dd/MM HH:mm", Locale.US)
        for (line in lines) {
            try {
                val o = JSONObject(line)
                val title = o.getString("title")
                val color = when {
                    title.contains("BUY") -> GREEN
                    title.contains("SELL") -> RED
                    else -> LINE
                }
                val confirmed = o.optString("kind") == "CONFIRMED"
                val c = card(if (confirmed) GOLD else color)
                if (confirmed) c.addView(tv("صفقة مؤكدة", 12f, GOLD, true))
                c.addView(tv(title, 15f, TEXT, true))
                c.addView(tv(fmt.format(Date(o.getLong("t"))), 11f, MUTED))
                val sum = o.optString("summary")
                if (sum.isNotEmpty()) c.addView(tv(sum, 14f, GOLD, true).apply { setPadding(0, dp(6), 0, dp(4)) })
                val all = o.getString("text").lineSequence().toList()
                val grade = all.firstOrNull { it.startsWith("PROTOCOL GRADE") }
                val agree = all.firstOrNull { it.startsWith("Systems agreeing") }
                if (grade != null) c.addView(tv(grade.substringAfter("): ").substringBefore(" ->").let { "التقييم: $it" } + (if (grade.contains("observing")) "  (مراقبة فقط)" else ""), 13f, if (grade.contains("REJECT")) RED else GREEN, true))
                if (agree != null) c.addView(tv(agree.replace(" (information, not in the score)", ""), 12f, TEXT))
                c.addView(tv(all.take(8).joinToString("\n"), 12f, MUTED))
                signalsBox.addView(c)
            } catch (_: Exception) {
            }
        }
    }

    // ------------------------------------------------------------------------------ Chart
    private fun buildChart(): View {
        val col = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        chartChips = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        col.addView(HorizontalScrollView(this).apply { isHorizontalScrollBarEnabled = false; addView(chartChips) })
        val c = card(GREEN)
        chartTitle = tv("", 16f, TEXT, true)
        c.addView(chartTitle)
        chartView = ChartView(this).apply { setColors(LINE, MUTED, GREEN, RED) }
        c.addView(chartView, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(260)).apply { setMargins(0, dp(10), 0, dp(6)) })
        chartNote = tv("", 11f, MUTED)
        c.addView(chartNote)
        val ext = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; layoutDirection = View.LAYOUT_DIRECTION_RTL }
        for ((label, mt5) in listOf("فتح MT5 ◂" to true, "فتح Investing ◂" to false)) {
            ext.addView(tv(label, 13f, GREEN, true).apply {
                background = shape(FIELD, 12, GREEN)
                gravity = Gravity.CENTER
                setPadding(dp(10), dp(10), dp(10), dp(10))
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { setMargins(dp(4), dp(8), dp(4), 0) }
                setOnClickListener { openExternalChart(mt5) }
            })
        }
        c.addView(ext)
        col.addView(c)
        return scroll(col)
    }

    // Opens MT5, or the Investing.com markets page (the owner's chosen chart site), for the market shown. Signals only: nothing is traded from here.
    private fun openExternalChart(mt5: Boolean) {
        val m = chartMarket ?: ""
        try {
            if (mt5) {
                val launch = listOf("net.metaquotes.metatrader5", "net.metaquotes.metatrader4").firstNotNullOfOrNull { packageManager.getLaunchIntentForPackage(it) }
                if (launch != null) {
                    android.widget.Toast.makeText(this, if (m.isNotEmpty()) "الرمز: $m" else "افتح الشارت", android.widget.Toast.LENGTH_SHORT).show()
                    startActivity(launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                    return
                }
                android.widget.Toast.makeText(this, "MT5 غير مثبّت: فتح صفحة التحميل", android.widget.Toast.LENGTH_SHORT).show()
                startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("https://play.google.com/store/apps/details?id=net.metaquotes.metatrader5")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            } else {
                android.widget.Toast.makeText(this, if (m.isNotEmpty()) "ابحث عن: $m" else "أسواق Investing", android.widget.Toast.LENGTH_SHORT).show()
                startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("https://m.sa.investing.com/markets/")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            }
        } catch (e: Exception) {
            android.widget.Toast.makeText(this, "تعذّر الفتح", android.widget.Toast.LENGTH_SHORT).show()
        }
    }

    private fun renderChart(s: JSONObject?) {
        val prices = s?.optJSONObject("prices")
        chartChips.removeAllViews()
        if (prices == null || prices.length() == 0) {
            chartTitle.text = "الشارت"
            chartView.setData(emptyList()); chartView.setCandles(emptyList()); chartView.setLevels(emptyList())
            chartNote.text = "بانتظار أول فحص للأسواق بعد التفعيل."
            return
        }
        val keys = prices.keys().asSequence().toList().sorted()
        if (chartMarket == null || !keys.contains(chartMarket)) chartMarket = keys.first()
        for (k in keys) {
            val on = k == chartMarket
            chartChips.addView(tv(k, 13f, if (on) ONACC else TEXT, true).apply {
                background = shape(if (on) GREEN else CARD, 16, LINE)
                setPadding(dp(14), dp(8), dp(14), dp(8))
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { setMargins(dp(4), dp(6), dp(4), dp(6)) }
                setOnClickListener { chartMarket = k; renderChart(snapshot()) }
            })
        }
        val p = prices.getJSONObject(chartMarket!!)
        val arr = p.optJSONArray("series")
        val vals = ArrayList<Double>()
        if (arr != null) for (i in 0 until arr.length()) vals.add(arr.getDouble(i))
        chartTitle.text = chartMarket + "  " + String.format(Locale.US, "%.2f", p.optDouble("price"))
        chartView.setData(vals)
        val ca = p.optJSONArray("candles")
        val cs = ArrayList<DoubleArray>()
        if (ca != null) for (i in 0 until ca.length()) {
            val r = ca.optJSONArray(i) ?: continue
            if (r.length() == 4) cs.add(doubleArrayOf(r.getDouble(0), r.getDouble(1), r.getDouble(2), r.getDouble(3)))
        }
        chartView.setCandles(cs)
        // the entry / stop / targets of the confirmed signals still followed on this market, drawn on the chart
        val lv = ArrayList<Triple<Double, String, Int>>()
        val open = s?.optJSONObject("trades")?.optJSONArray("open")
        if (open != null) for (i in 0 until open.length()) {
            val t = open.getJSONObject(i)
            if (t.optString("market") != chartMarket) continue
            for ((key, name, colr) in listOf(Triple("entry", "Entry", TEXT), Triple("sl", "SL", RED), Triple("tp1", "TP1", GREEN), Triple("tp2", "TP2", GREEN)))
                if (!t.isNull(key)) lv.add(Triple(t.getDouble(key), name, colr))
            break                                                   // the newest open signal only
        }
        chartView.setLevels(lv)
        chartNote.text = "شموع M15 المغلقة من بيانات البوت (آخر ${if (cs.size >= 2) cs.size else vals.size} شمعة)، وخطوط Entry / SL / TP للإشارة المفتوحة. للمعلومة فقط وليست إشارة."
    }

    // ------------------------------------------------------------------------------ Office
    private fun buildOffice(): View {
        val col = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        col.addView(supportCard())
        officeConfirmed = card(GREEN)
        col.addView(officeConfirmed)
        renderOfficeConfirmed(snapshot())
        col.addView(skillsCard())
        col.addView(checklistCard())

        val r = card()
        r.addView(tv("قواعد ثابتة", 16f, TEXT, true))
        r.addView(tv("• إشارات فقط: التطبيق لا ينفّذ ولا يضع أوامر.\n• الدخول عند [UNIFIED CONFIRMED] فقط.\n• المخاطرة 1% من الحساب لكل صفقة كحد افتراضي (والحد الأقصى المطلق 2%)، ونصفها (0.5%) للصفقة عكس H1.\n• لا يُضمن ربح ولا نسبة نجاح.", 12f, MUTED))
        col.addView(r)
        return scroll(col)
    }

    private lateinit var officeConfirmed: LinearLayout

    /** The latest valid [UNIFIED CONFIRMED] trade, if any: a state line plus a button that opens it in Trades > open (and frames it). */
    private fun renderOfficeConfirmed(s: JSONObject?) {
        officeConfirmed.removeAllViews()
        val open = s?.optJSONObject("trades")?.optJSONArray("open")
        var best: JSONObject? = null
        if (open != null) for (i in 0 until open.length()) {
            val t = open.getJSONObject(i)
            if (t.optString("state") == "CONFIRMED" && t.optBoolean("valid")) { if (best == null || t.optLong("ts") >= best.optLong("ts")) best = t }
        }
        officeConfirmed.addView(tv("تنبيه UNIFIED CONFIRMED", 16f, TEXT, true))
        if (best == null) {
            officeConfirmed.addView(tv("لا يوجد تنبيه مؤكد صالح الآن. لا تدخل قبل أن يصل.", 13f, GOLD, true).apply { setPadding(0, dp(6), 0, dp(4)) })
        } else {
            officeConfirmed.addView(tv("✔ يوجد تنبيه مؤكد صالح: ${best.optString("market")} ${best.optString("side").uppercase()}", 13f, GREEN, true).apply { setPadding(0, dp(6), 0, dp(4)) })
        }
        val b = chip("افتح آخر صفقة مؤكدة ◂", best != null) {}
        val target = best
        b.setOnClickListener {
            if (target == null) android.widget.Toast.makeText(this, "لا توجد صفقة مؤكدة صالحة الآن", android.widget.Toast.LENGTH_SHORT).show()
            else { highlightId = target.optString("id"); tradesTab = "open"; show(1); renderSignals() }
        }
        b.alpha = if (best != null) 1f else 0.5f
        officeConfirmed.addView(b)
    }

    private val SUPPORT_EMAIL = "omarabufodeh19@gmail.com"

    /** Support card: fixed dark-blue look (#162238 on #0f172a) with a light-blue (#60a5fa) action; opens the mail app, or copies the address. */
    private fun supportCard(): View {
        val c = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = GradientDrawable().apply {
                setColor(0xFF162238.toInt()); cornerRadius = dp(18) * radiusScale; setStroke(dp(1), 0xFF26354D.toInt())
            }
            setPadding(dp(18), dp(16), dp(18), dp(16))
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { setMargins(0, dp(6), 0, dp(10)) }
        }
        val head = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL }
        head.addView(android.widget.ImageView(this).apply {
            setImageResource(R.drawable.ic_mail)
            background = GradientDrawable().apply { shape = GradientDrawable.OVAL; setColor(0xFF0F172A.toInt()) }
            setPadding(dp(10), dp(10), dp(10), dp(10))
            layoutParams = LinearLayout.LayoutParams(dp(48), dp(48)).apply { marginEnd = dp(12) }
        })
        val titles = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        titles.addView(tv("الدعم الفني والتواصل", 17f, 0xFFFFFFFF.toInt(), true))
        titles.addView(tv("للاستفسارات، الاقتراحات، أو طلب المساعدة الفنية", 12f, 0xFF9FB3D1.toInt()))
        head.addView(titles)
        c.addView(head)
        val btn = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            background = GradientDrawable().apply { setColor(0xFF60A5FA.toInt()); cornerRadius = dp(14) * radiusScale }
            setPadding(dp(14), dp(13), dp(14), dp(13))
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { setMargins(0, dp(14), 0, dp(10)) }
            setOnClickListener { openMail() }
        }
        btn.addView(android.widget.ImageView(this).apply {
            setImageResource(R.drawable.ic_send)
            layoutParams = LinearLayout.LayoutParams(dp(20), dp(20)).apply { marginEnd = dp(8) }
        })
        btn.addView(tv("أرسل رسالة بالبريد", 15f, 0xFF0F172A.toInt(), true))
        c.addView(btn)
        val addr = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL }
        addr.addView(tv(SUPPORT_EMAIL, 13f, 0xFFBFD3F2.toInt()).apply {
            typeface = Typeface.MONOSPACE
            setTextIsSelectable(true)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        })
        addr.addView(tv("نسخ", 12f, 0xFF60A5FA.toInt(), true).apply {
            background = GradientDrawable().apply { setColor(0xFF0F172A.toInt()); cornerRadius = dp(12) * radiusScale; setStroke(dp(1), 0xFF60A5FA.toInt()) }
            setPadding(dp(14), dp(7), dp(14), dp(7))
            setOnClickListener { copyEmail() }
        })
        c.addView(addr)
        return c
    }

    private fun openMail() {
        try {
            startActivity(Intent(Intent.ACTION_SENDTO, Uri.parse("mailto:$SUPPORT_EMAIL?subject=" + Uri.encode("استفسار من تطبيق Kenan Trader AI"))))
        } catch (e: Exception) {
            android.widget.Toast.makeText(this, "لا يوجد تطبيق بريد. انسخ العنوان وأرسل منه.", android.widget.Toast.LENGTH_LONG).show()
        }
    }

    private fun copyEmail() {
        val cm = getSystemService(Context.CLIPBOARD_SERVICE) as android.content.ClipboardManager
        cm.setPrimaryClip(android.content.ClipData.newPlainText("email", SUPPORT_EMAIL))
        android.widget.Toast.makeText(this, "تم النسخ", android.widget.Toast.LENGTH_SHORT).show()
    }

    /** Rule-based, offline versions of the trading skills (no AI service, no key): performance review, analyst 4/4 view, health check. */
    private fun skillsCard(): View {
        val k = card(GOLD)
        k.addView(tv("مهارات التداول", 16f, TEXT, true))
        val s = snapshot()
        fun section(title: String, body: String) {
            val b = tv(body, 12f, MUTED).apply { visibility = View.GONE; setPadding(0, dp(6), 0, dp(4)) }
            k.addView(tv("$title ▾", 14f, GREEN, true).apply {
                setPadding(0, dp(12), 0, dp(2))
                setOnClickListener { b.visibility = if (b.visibility == View.GONE) View.VISIBLE else View.GONE }
            })
            k.addView(b)
        }
        section("مراجعة الأداء", s?.optJSONObject("stats")?.optString("review")?.takeIf { it.isNotEmpty() && it != "null" } ?: "تظهر بعد أول فحص للسجل.")
        val open = s?.optJSONObject("trades")?.optJSONArray("open")
        val analyst = StringBuilder()
        if (open != null && open.length() > 0) {
            for (i in 0 until open.length()) {
                val t = open.getJSONObject(i)
                val sk = t.optJSONObject("skill") ?: continue
                val miss = sk.optJSONArray("missing")
                analyst.append("${t.optString("market")} ${t.optString("side").uppercase()}: ${sk.optInt("count")}/4 ← ${sk.optString("decision")}")
                if (miss != null && miss.length() > 0) analyst.append(" (ينقص: " + (0 until miss.length()).joinToString("، ") { miss.optString(it) } + ")")
                analyst.append("\n")
            }
        }
        section("محلل الصفقات (4/4)", if (analyst.isNotEmpty()) analyst.toString().trim() + "\n\n4/4 دخول، 3/4 انتظار، أقل تجاهل. معلومات وليست أمرًا." else "لا توجد صفقة مفتوحة الآن.")
        val health = StringBuilder()
        val updated = s?.optLong("updated", 0L) ?: 0L
        val age = if (updated > 0) (System.currentTimeMillis() / 1000 - updated) / 60 else -1L
        health.append(if (age < 0) "• لم يفحص البوت الأسواق بعد (فعّله من الرئيسية).\n" else if (age > 30) "• آخر فحص قبل $age دقيقة: قد يكون السوق مغلقًا أو الخدمة متوقفة.\n" else "• آخر فحص قبل $age دقيقة: يعمل.\n")
        health.append(if ((prefs.getString("TWELVEDATA_API_KEY", "") ?: "").isEmpty()) "• لا يوجد مفتاح Twelve Data: US100 وUS30 تعتمد على مصادر احتياطية.\n" else "• مفتاح Twelve Data موجود.\n")
        val err = File(filesDir, "bot_error.txt")
        health.append(if (err.exists() && err.length() > 0) "• آخر خطأ: " + err.readText().take(200) else "• لا أخطاء مسجلة للبوت.")
        section("فحص التشغيل", health.toString())
        return k
    }

    /** Pre-entry checklist: light dividers, accent-tinted boxes, and a readiness counter + bar (ticked / total). */
    private fun checklistCard(): View {
        val k = card()
        val items = listOf("السبريد الآن في MT5 ليس أوسع من المتوقع", "السعر لم يبتعد عن منطقة الدخول (لا تطارد)",
                           "لا خبر عالي التأثير خلال 30 دقيقة", "الوقف والحجم مضبوطان قبل الضغط",
                           "لا صفقة مفتوحة على نفس السوق أو سوق مرتبط به", "تنبيه UNIFIED CONFIRMED وصلاحيته لم تنتهِ")
        val head = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL }
        head.addView(tv("قائمة التحقق قبل أي دخول", 16f, TEXT, true).apply { layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f) })
        k.addView(head)
        val counter = tv("0/${items.size} جاهز للدخول", 12f, GOLD, true).apply { setPadding(0, dp(4), 0, 0) }
        k.addView(counter)
        val bar = android.widget.ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal).apply {
            max = items.size
            progress = 0
            progressTintList = android.content.res.ColorStateList.valueOf(GREEN)
            progressBackgroundTintList = android.content.res.ColorStateList.valueOf(LINE)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(6)).apply { setMargins(0, dp(8), 0, dp(4)) }
        }
        k.addView(bar)
        val boxes = ArrayList<android.widget.CheckBox>()
        val refresh = {
            val n = boxes.count { it.isChecked }
            bar.progress = n
            counter.text = if (n == items.size) "$n/${items.size} جاهز للدخول ✓" else "$n/${items.size} جاهز للدخول"
            counter.setTextColor(if (n == items.size) GREEN else GOLD)
        }
        items.forEachIndexed { i, item ->
            if (i > 0) k.addView(View(this).apply {
                setBackgroundColor(LINE)
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(1)).apply { setMargins(dp(4), 0, dp(4), 0) }
            })
            val cb = android.widget.CheckBox(this).apply {
                text = item
                setTextColor(TEXT)
                textSize = 13f
                buttonTintList = android.content.res.ColorStateList(
                    arrayOf(intArrayOf(android.R.attr.state_checked), intArrayOf()), intArrayOf(GREEN, MUTED)
                )
                setPadding(dp(6), dp(10), dp(6), dp(10))
                setOnCheckedChangeListener { _, _ -> refresh() }
            }
            boxes.add(cb)
            k.addView(cb)
        }
        k.addView(tv("إعادة ضبط", 12f, MUTED, true).apply {
            setPadding(dp(6), dp(10), dp(6), 0)
            setOnClickListener { boxes.forEach { it.isChecked = false } }
        })
        return k
    }

    // ------------------------------------------------------------------------------ Settings
    private fun buildSettings(): View {
        val col = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        val c = card()
        c.addView(tv("الإعدادات (كلها اختيارية)", 16f, TEXT, true))
        c.addView(tv("الأسواق (افصل بفاصلة، فارغ = الافتراضي)", 12f, MUTED).apply { setPadding(0, dp(8), 0, 0) })
        addField(c, "SYMBOLS", "مثال: XAUUSD,US100,US30,BTCUSD", "")
        fields["SYMBOLS"]?.apply { isSingleLine = false; minLines = 2; maxLines = 4; gravity = Gravity.TOP or Gravity.START }
        addField(c, "TWELVEDATA_API_KEY", "مفتاح Twelve Data المجاني", "")
        c.addView(tv("لغة التنبيهات", 12f, MUTED).apply { setPadding(0, dp(10), 0, 0) })
        val langRow = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        val cur = prefs.getString("ALERT_LANG", "en") ?: "en"
        for ((code, name) in listOf("ar" to "العربية", "en" to "English")) langRow.addView(chip(name, cur == code) { prefs.edit().putString("ALERT_LANG", code).apply(); recreate() })
        c.addView(langRow)
        c.addView(tv("تُحفظ الإعدادات عند الضغط على «تفعيل». أوقف البوت ثم فعّله ليأخذ التغيير.", 11f, MUTED).apply { setPadding(0, dp(8), 0, 0) })
        col.addView(c)

        val ai = card()
        ai.addView(tv("تحليل AI — مجاني", 16f, TEXT, true))
        ai.addView(tv("زر «🤖 تحليل AI (مجاني)» في بطاقة الصفقة يعرض تقييمًا آليًا من قواعد البوت نفسه (التوافق، R:R، H1، الجلسة، المساحة، تأخر البيانات). " +
            "لا يحتاج مفتاحًا ولا إنترنت ولا يكلّف شيئًا، فلا يتعطل عند انقطاع النت. هو ليس نموذج ذكاء اصطناعي خارجيًا، ورأيه للمعلومة فقط. التنبيهات فقط بلا تنفيذ.", 12f, MUTED).apply { setPadding(0, dp(6), 0, 0) })
        col.addView(ai)

        val look = card()
        look.addView(tv("المظهر", 16f, TEXT, true))
        look.addView(tv("الألوان", 12f, MUTED).apply { setPadding(0, dp(8), 0, dp(2)) })
        val colors = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        for ((k, label) in themeLabels) colors.addView(chip(label, k == themeName) { prefs.edit().putString("theme", k).apply(); recreate() })
        look.addView(HorizontalScrollView(this).apply { isHorizontalScrollBarEnabled = false; addView(colors) })
        look.addView(tv("شكل الزوايا", 12f, MUTED).apply { setPadding(0, dp(8), 0, dp(2)) })
        val shapes = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        for ((k, label) in shapeLabels) shapes.addView(chip(label, k == radiusScale) { prefs.edit().putFloat("radius", k).apply(); recreate() })
        look.addView(HorizontalScrollView(this).apply { isHorizontalScrollBarEnabled = false; addView(shapes) })
        col.addView(look)

        val b = card()
        b.addView(tv("العمل في الخلفية", 16f, TEXT, true))
        b.addView(tv("اختر «بلا قيود» لهذا التطبيق حتى لا يوقفه النظام لتوفير البطارية.", 12f, MUTED))
        b.addView(Button(this).apply {
            text = "فتح إعدادات البطارية"
            setOnClickListener {
                startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS).setData(Uri.parse("package:$packageName")))
            }
        })
        col.addView(b)
        return scroll(col)
    }

    private fun chip(label: String, on: Boolean, click: () -> Unit): TextView = tv(label, 13f, if (on) ONACC else TEXT, true).apply {
        background = shape(if (on) GREEN else CARD, 16, LINE)
        setPadding(dp(14), dp(8), dp(14), dp(8))
        layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { setMargins(dp(4), dp(4), dp(4), dp(4)) }
        setOnClickListener { click() }
    }

    private fun addField(parent: LinearLayout, key: String, hint: String, def: String) {
        val e = EditText(this).apply {
            this.hint = hint
            setText(prefs.getString(key, def))
            inputType = InputType.TYPE_CLASS_TEXT
            textSize = 13f
            setTextColor(TEXT)
            setHintTextColor(MUTED)
            background = shape(FIELD, 12, LINE)
            setPadding(dp(12), dp(10), dp(12), dp(10))
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { setMargins(0, dp(8), 0, 0) }
        }
        fields[key] = e
        parent.addView(e)
    }

    private fun env(): String {
        val o = JSONObject()
        for ((k, v) in fields) {
            val s = v.text.toString().trim()
            prefs.edit().putString(k, s).apply()
            if (s.isNotEmpty()) o.put(k, s)
        }
        o.put("ALERT_LANG", prefs.getString("ALERT_LANG", "en") ?: "en")
        return o.toString()
    }

    private fun onToggle() {
        if (prefs.getBoolean("running", false)) {
            startService(Intent(this, BotService::class.java).setAction(BotService.ACTION_STOP))
            prefs.edit().putBoolean("running", false).apply()
        } else {
            startForegroundService(Intent(this, BotService::class.java).putExtra("env", env()))
            prefs.edit().putBoolean("running", true).apply()
        }
        refresh()
    }

    // ------------------------------------------------------------------------------ refresh
    private fun refresh() {
        val running = prefs.getBoolean("running", false)
        val h = Calendar.getInstance().get(Calendar.HOUR_OF_DAY)
        greeting.text = if (h < 12) "صباح الخير" else "مساء الخير"
        statusPill.text = if (running) "●  يعمل ويراقب الأسواق" else "●  متوقف"
        statusPill.setTextColor(if (running) GREEN else GOLD)
        toggle.text = if (running) "إيقاف" else "تفعيل"
        toggle.background = shape(if (running) RED else GREEN, 14)
        val s = snapshot()
        renderVerdicts(s)
        renderPerf(s)
        renderWeekly(s)
        renderProtocol(s)
        renderMarkets(s)
        renderSignals()
        renderChart(s)
        if (::officeConfirmed.isInitialized) renderOfficeConfirmed(s)
    }

    private val ticker = object : Runnable {
        override fun run() {
            refresh()
            handler.postDelayed(this, 5000)
        }
    }

    override fun onResume() {
        super.onResume()
        try {                                                          // ENTER / WAIT / IGNORE on a notification redraws the screens at once
            if (Build.VERSION.SDK_INT >= 33) registerReceiver(refreshReceiver, android.content.IntentFilter("com.kenan.trader.REFRESH"), Context.RECEIVER_NOT_EXPORTED)
            else registerReceiver(refreshReceiver, android.content.IntentFilter("com.kenan.trader.REFRESH"))
        } catch (e: Exception) { }
        ticker.run()
    }

    private val refreshReceiver = object : android.content.BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) { refresh() }
    }

    override fun onPause() {
        handler.removeCallbacks(ticker)
        try { unregisterReceiver(refreshReceiver) } catch (e: Exception) { }
        super.onPause()
    }
}
