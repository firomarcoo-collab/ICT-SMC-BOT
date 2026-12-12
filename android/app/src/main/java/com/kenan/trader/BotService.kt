package com.kenan.trader

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import android.speech.tts.TextToSpeech
import com.chaquo.python.Python
import org.json.JSONObject
import java.io.File
import java.util.Locale

/** Foreground service (own process ":bot") that runs the unchanged Python bot. Stop = the whole process ends, so nothing keeps running. */
class BotService : Service() {
    private var tts: TextToSpeech? = null
    private var ttsReady = false
    private var wake: PowerManager.WakeLock? = null
    private var started = false

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        tts = TextToSpeech(this) { ttsReady = it == TextToSpeech.SUCCESS }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            stopForeground(STOP_FOREGROUND_REMOVE)
            stopSelf()
            android.os.Process.killProcess(android.os.Process.myPid())
            return START_NOT_STICKY
        }
        val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        nm.createNotificationChannel(NotificationChannel("running", "Bot running", NotificationManager.IMPORTANCE_LOW))
        val open = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val n = Notification.Builder(this, "running")
            .setSmallIcon(android.R.drawable.ic_menu_compass)
            .setContentTitle("Kenan Trader AI is running")
            .setContentText("Watching the markets. Signals only, no orders.")
            .setOngoing(true)
            .setContentIntent(open)
            .build()
        if (Build.VERSION.SDK_INT >= 34) {
            startForeground(1, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
        } else {
            startForeground(1, n)
        }
        if (!started) {
            started = true
            val pm = getSystemService(Context.POWER_SERVICE) as PowerManager
            wake = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "kenan:bot").also { it.acquire() }
            val env = intent?.getStringExtra("env") ?: "{}"
            Thread { runBot(env) }.start()
        }
        return START_STICKY
    }

    private fun runBot(envJson: String) {
        try {
            val bot = File(filesDir, "bot")
            copyAssets("bot", bot)
            val notifier = Notifier(this) { say -> speak(say) }
            Python.getInstance().getModule("android_entry").callAttr("start", bot.absolutePath, notifier, envJson)
        } catch (e: Exception) {
            File(filesDir, "bot_error.txt").writeText(e.toString())
        }
    }

    private fun speak(text: String) {
        if (!ttsReady) return
        val arabic = text.any { it in '؀'..'ۿ' }
        tts?.language = if (arabic) Locale("ar") else Locale.US
        tts?.speak(text, TextToSpeech.QUEUE_ADD, null, "kenan")
    }

    /** Copies the bot's Python files (packed into the APK by the build) to a writable folder, replacing the code each time so an update takes effect. */
    private fun copyAssets(dir: String, target: File) {
        target.mkdirs()
        val names = assets.list(dir) ?: return
        for (name in names) {
            val sub = assets.list("$dir/$name")
            if (sub != null && sub.isNotEmpty()) {
                copyAssets("$dir/$name", File(target, name))
            } else if (name.endsWith(".py") || name == "alert.wav" || name == "markets.json") {
                assets.open("$dir/$name").use { input -> File(target, name).outputStream().use { input.copyTo(it) } }
            }
        }
    }

    override fun onDestroy() {
        wake?.let { if (it.isHeld) it.release() }
        tts?.shutdown()
        super.onDestroy()
    }

    companion object {
        const val ACTION_STOP = "com.kenan.trader.STOP"
    }
}
