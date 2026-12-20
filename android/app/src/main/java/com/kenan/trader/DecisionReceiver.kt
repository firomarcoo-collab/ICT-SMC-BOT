package com.kenan.trader

import android.app.NotificationManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.Handler
import android.os.Looper
import android.widget.Toast
import com.chaquo.python.Python
import java.io.File

/** The ENTER / WAIT / IGNORE buttons: only records what YOU chose. The app never trades. */
class DecisionReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val sid = intent.getStringExtra("sid") ?: return
        val choice = intent.getStringExtra("choice") ?: return
        val nid = intent.getIntExtra("nid", 0)
        val pending = goAsync()
        Thread {
            val text = try {
                val bot = File(context.filesDir, "bot").absolutePath
                Python.getInstance().getModule("android_entry").callAttr("decide", bot, sid, choice).toString()
            } catch (e: Exception) {
                "Could not record the choice: " + e.message
            }
            Handler(Looper.getMainLooper()).post {
                Toast.makeText(context, text, Toast.LENGTH_LONG).show()
            }
            (context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager).cancel(nid)
            context.sendBroadcast(Intent("com.kenan.trader.REFRESH").setPackage(context.packageName))      // the open screen re-reads the snapshot now
            pending.finish()
        }.start()
    }
}
