package com.kenan.trader

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.media.AudioAttributes
import android.media.RingtoneManager
import org.json.JSONObject
import java.io.File

/** Receives every alert from the Python bot (alert_backend) and shows it as a native notification with the same tone / vibration pattern. Signals only. */
class Notifier(private val ctx: Context, private val speak: (String) -> Unit) {
    private val nm: NotificationManager = ctx.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager

    /** Called from Python with one JSON text. Never throws into the bot. */
    fun post(json: String) {
        try {
            val o = JSONObject(json)
            val high = o.optString("priority") == "high"
            val sound = o.optBoolean("sound")
            val vib = parsePattern(o.optString("vibrate"))
            val confirmed = o.optString("kind") == "CONFIRMED"      // the approved entry [UNIFIED CONFIRMED]: its own chime
            val channel = channelFor(high, sound || confirmed, vib, confirmed)
            val title = o.optString("title")
            val content = o.optString("content")
            val key = o.optString("id", title)
            val open = PendingIntent.getActivity(
                ctx, if (confirmed) (1 + (o.optString("target").hashCode() and 0x7fff)) else 0,
                Intent(ctx, MainActivity::class.java).apply {
                    // a real [UNIFIED CONFIRMED] opens Trades > open on that trade; an analysis alert (IFVG / SETUP / WATCH) opens Trades > opportunities, never an empty "open" list
                    val tab = o.optString("tab").ifEmpty { if (confirmed) "open" else "" }
                    if (tab.isNotEmpty()) putExtra("open_tab", tab)
                    if (confirmed && o.optString("target").isNotEmpty()) putExtra("target_id", o.optString("target"))
                },
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            )
            val b = Notification.Builder(ctx, channel)
                .setSmallIcon(android.R.drawable.ic_dialog_info)
                .setContentTitle(title)
                .setContentText(o.optString("summary").ifEmpty { content.lineSequence().firstOrNull() ?: "" })
                .setSubText(if (o.optString("summary").isNotEmpty()) "Entry / SL / TP" else null)
                .setStyle(Notification.BigTextStyle().bigText(content))
                .setAutoCancel(true)
                .setContentIntent(open)
            val buttons = o.optJSONArray("buttons")
            if (buttons != null && key.isNotEmpty()) {
                for (i in 0 until buttons.length()) {
                    val label = buttons.getString(i)
                    val choice = label.lowercase()
                    val i2 = Intent(ctx, DecisionReceiver::class.java)
                        .putExtra("sid", key).putExtra("choice", choice).putExtra("nid", key.hashCode())
                        .setAction("decide-$key-$choice")
                    val pi = PendingIntent.getBroadcast(
                        ctx, (key + choice).hashCode(), i2, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
                    )
                    b.addAction(Notification.Action.Builder(null, label, pi).build())
                }
            }
            nm.notify(key.hashCode(), b.build())
            val say = o.optString("speak")
            if (say.isNotEmpty()) speak(say)
            appendFeed(o)
        } catch (e: Exception) {
            android.util.Log.w("KenanNotifier", "post failed: " + e.message)
        }
    }

    private fun parsePattern(s: String): LongArray? {
        val parts = s.split(",").mapNotNull { it.trim().toLongOrNull() }
        return if (parts.isEmpty()) null else longArrayOf(0L) + parts.toLongArray()
    }

    /** One channel per (importance, tone, vibration pattern): Android keeps tone and vibration on the channel. */
    private fun channelFor(high: Boolean, sound: Boolean, vib: LongArray?, confirmed: Boolean = false): String {
        val id = "k_${if (confirmed) "c" else if (high) "h" else "l"}_${if (sound) "s" else "q"}_${vib?.joinToString("-") ?: "none"}"
        if (nm.getNotificationChannel(id) == null) {
            val ch = NotificationChannel(
                id, if (confirmed) "Kenan confirmed trade" else if (high) "Kenan alerts" else "Kenan info",
                if (high) NotificationManager.IMPORTANCE_HIGH else NotificationManager.IMPORTANCE_LOW
            )
            if (sound) {
                ch.setSound(
                    if (confirmed) android.net.Uri.parse("android.resource://" + ctx.packageName + "/" + R.raw.confirmed_trade)
                    else RingtoneManager.getDefaultUri(RingtoneManager.TYPE_NOTIFICATION),
                    AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_NOTIFICATION).build()
                )
            } else {
                ch.setSound(null, null)
            }
            if (vib != null) {
                ch.enableVibration(true)
                ch.vibrationPattern = vib
            } else {
                ch.enableVibration(false)
            }
            nm.createNotificationChannel(ch)
        }
        return id
    }

    private fun appendFeed(o: JSONObject) {
        val line = JSONObject()
            .put("t", System.currentTimeMillis())
            .put("title", o.optString("title"))
            .put("text", o.optString("content"))
            .put("summary", o.optString("summary"))
            .put("kind", o.optString("kind"))
        File(ctx.filesDir, "feed.jsonl").appendText(line.toString() + "\n")
    }
}
