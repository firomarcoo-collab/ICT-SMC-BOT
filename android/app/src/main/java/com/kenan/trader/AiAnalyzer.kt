package com.kenan.trader

import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/**
 * Optional on-demand analysis of ONE signal by a Claude model, with the user's OWN API key (typed in Settings, kept only in this app's private
 * preferences: never in the code, never in the APK, never logged, never sent anywhere except to api.anthropic.com in the x-api-key header).
 * Only the signal's numbers are sent. Every failure (no key, no internet, a refused key, a slow answer) returns a short text and never throws,
 * so the card and the alert tones are never affected. Alerts only: the answer is an opinion, nothing here can place or change a trade.
 */
object AiAnalyzer {
    const val MODEL = "claude-haiku-5-5"                       // the cheapest current model; a few cents per hundred analyses at most
    private const val URL_API = "https://api.anthropic.com/v1/messages"

    private const val SYSTEM = "أنت محلل SMC/ICT متحفظ. تراجع إشارة تنبيه واحدة فقط (المستخدم ينفذ يدويًا في MT5). " +
        "اعتمد على الأرقام المعطاة فقط ولا تخترع مستويات أو بيانات. لا تعد بربح ولا بنسبة نجاح. " +
        "أجب بالعربية في 5 أسطر كحد أقصى بهذا الشكل: السطر الأول «الحكم: موافقة أو حذر أو رفض» ثم سببان أو ثلاثة موجزة، ثم سطر «تحذير:» واحد. " +
        "إذا كان R:R أقل من 1:2 أو الإشارة عكس H1 فاذكر ذلك صراحة."

    /** The plain-text description of the card that is sent. No account data, no keys. */
    fun describe(o: JSONObject): String {
        val sb = StringBuilder()
        fun add(label: String, k: String) {
            if (!o.isNull(k) && o.optString(k).isNotEmpty() && o.optString(k) != "null") sb.append(label).append(": ").append(o.optString(k)).append('\n')
        }
        add("الزوج", "market"); add("الاتجاه", "side"); add("Entry", "entry"); add("SL", "sl"); add("TP1", "tp1"); add("TP2", "tp2")
        add("Grade", "grade"); add("درجة التوافق", "score"); add("عكس H1", "counter_trend"); add("تقييم البوت الآلي", "ai_verdict")
        add("ملخص البوت", "ai_summary"); add("تحذيرات البوت", "ai_risk_note")
        return sb.toString()
    }

    /** Runs on a background thread; [done] is called from that thread with (answer, ok). */
    fun analyze(key: String, card: JSONObject, done: (String, Boolean) -> Unit) {
        if (key.isBlank()) { done("AI: N/A — أضف مفتاح Claude في الإعدادات", false); return }
        Thread {
            var c: HttpURLConnection? = null
            try {
                val body = JSONObject()
                    .put("model", MODEL).put("max_tokens", 400).put("system", SYSTEM)
                    .put("messages", JSONArray().put(JSONObject().put("role", "user").put("content", "حلّل هذه الإشارة:\n" + describe(card))))
                c = (URL(URL_API).openConnection() as HttpURLConnection).apply {
                    requestMethod = "POST"; connectTimeout = 12000; readTimeout = 25000; doOutput = true
                    setRequestProperty("content-type", "application/json")
                    setRequestProperty("anthropic-version", "2023-06-01")
                    setRequestProperty("x-api-key", key.trim())
                }
                c.outputStream.use { it.write(body.toString().toByteArray(Charsets.UTF_8)) }
                val code = c.responseCode
                if (code == 401 || code == 403) { done("AI: N/A — المفتاح مرفوض، تحقق منه في الإعدادات", false); return@Thread }
                if (code == 429) { done("AI: N/A — تجاوزت حد الاستخدام، حاول لاحقًا", false); return@Thread }
                if (code !in 200..299) { done("AI: N/A — تعذّر التحليل (رمز $code)", false); return@Thread }
                val txt = JSONObject(c.inputStream.bufferedReader().readText()).getJSONArray("content").getJSONObject(0).optString("text")
                if (txt.isBlank()) done("AI: N/A — ردّ فارغ", false) else done(txt.trim(), true)
            } catch (e: java.io.IOException) {
                done("AI: N/A — لا اتصال بالإنترنت", false)
            } catch (e: Exception) {
                done("AI: N/A — تعذّر التحليل", false)
            } finally {
                try { c?.disconnect() } catch (_: Exception) {}
            }
        }.start()
    }
}
