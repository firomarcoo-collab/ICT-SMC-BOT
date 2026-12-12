package com.kenan.trader

import android.Manifest
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.content.SharedPreferences
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.text.InputType
import android.view.Gravity
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import org.json.JSONObject
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** One screen: ON/OFF switch, the few settings, and the latest alerts. The app only shows signals; it never places an order. */
class MainActivity : Activity() {
    private lateinit var prefs: SharedPreferences
    private lateinit var status: TextView
    private lateinit var feed: TextView
    private lateinit var toggle: Button
    private val fields = LinkedHashMap<String, EditText>()
    private val handler = Handler(Looper.getMainLooper())

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        prefs = getSharedPreferences("kenan", Context.MODE_PRIVATE)
        val pad = (16 * resources.displayMetrics.density).toInt()
        val root = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(pad, pad, pad, pad) }

        root.addView(TextView(this).apply { text = "Kenan Trader AI"; textSize = 24f; gravity = Gravity.CENTER })
        root.addView(TextView(this).apply {
            text = "إشارات فقط. لا ينفّذ التطبيق أي صفقة ولا يضع أوامر. الدخول عند [UNIFIED CONFIRMED] فقط، وبقرارك في MT5."
            textSize = 13f
        })
        status = TextView(this).apply { textSize = 16f; setPadding(0, pad, 0, pad) }
        root.addView(status)
        toggle = Button(this).apply { setOnClickListener { onToggle() } }
        root.addView(toggle)

        addField(root, "SYMBOLS", "الأسواق (مثال: XAUUSD,US100,US30,BTCUSD) - فارغ = الافتراضي", "")
        addField(root, "TELEGRAM_TOKEN", "Telegram bot token (اختياري)", "")
        addField(root, "TELEGRAM_CHAT_ID", "Telegram chat id (اختياري)", "")
        addField(root, "TWELVEDATA_API_KEY", "Twelve Data key (اختياري، مجاني)", "")
        addField(root, "ALERT_LANG", "لغة التنبيهات: ar أو en", "en")

        root.addView(Button(this).apply {
            text = "السماح بالعمل في الخلفية (تحسين البطارية)"
            setOnClickListener {
                startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS).setData(Uri.parse("package:$packageName")))
            }
        })
        root.addView(TextView(this).apply { text = "آخر التنبيهات"; textSize = 18f; setPadding(0, pad, 0, 0) })
        feed = TextView(this).apply { textSize = 13f }
        root.addView(feed)

        setContentView(ScrollView(this).apply { addView(root) })
        if (Build.VERSION.SDK_INT >= 33) requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1)
    }

    private fun addField(root: LinearLayout, key: String, hint: String, def: String) {
        val e = EditText(this).apply {
            this.hint = hint
            setText(prefs.getString(key, def))
            inputType = InputType.TYPE_CLASS_TEXT
            textSize = 14f
        }
        fields[key] = e
        root.addView(e)
    }

    private fun env(): String {
        val o = JSONObject()
        for ((k, v) in fields) {
            val s = v.text.toString().trim()
            prefs.edit().putString(k, s).apply()
            if (s.isNotEmpty()) o.put(k, s)
        }
        return o.toString()
    }

    private fun onToggle() {
        if (prefs.getBoolean("running", false)) {
            startService(Intent(this, BotService::class.java).setAction(BotService.ACTION_STOP))
            prefs.edit().putBoolean("running", false).apply()
        } else {
            val i = Intent(this, BotService::class.java).putExtra("env", env())
            startForegroundService(i)
            prefs.edit().putBoolean("running", true).apply()
        }
        refresh()
    }

    private fun refresh() {
        val running = prefs.getBoolean("running", false)
        status.text = if (running) "الحالة: يعمل ويراقب الأسواق" else "الحالة: متوقف"
        toggle.text = if (running) "إيقاف" else "تفعيل"
        val err = File(filesDir, "bot_error.txt")
        val sb = StringBuilder()
        if (err.exists()) sb.append("خطأ في تشغيل البوت:\n").append(err.readText().take(400)).append("\n\n")
        val f = File(filesDir, "feed.jsonl")
        if (f.exists()) {
            val fmt = SimpleDateFormat("dd/MM HH:mm", Locale.US)
            f.readLines().takeLast(30).reversed().forEach { line ->
                try {
                    val o = JSONObject(line)
                    sb.append(fmt.format(Date(o.getLong("t")))).append("  ").append(o.getString("title")).append("\n")
                        .append(o.getString("text").lineSequence().take(4).joinToString("\n")).append("\n\n")
                } catch (_: Exception) {
                }
            }
        }
        feed.text = if (sb.isEmpty()) "لا توجد تنبيهات بعد." else sb.toString()
    }

    private val ticker = object : Runnable {
        override fun run() {
            refresh()
            handler.postDelayed(this, 5000)
        }
    }

    override fun onResume() {
        super.onResume()
        ticker.run()
    }

    override fun onPause() {
        handler.removeCallbacks(ticker)
        super.onPause()
    }
}
