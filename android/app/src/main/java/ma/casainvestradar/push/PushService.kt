package ma.casainvestradar.push

import android.app.PendingIntent
import android.content.Intent
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage
import ma.casainvestradar.CasaApp
import ma.casainvestradar.MainActivity
import ma.casainvestradar.R
import ma.casainvestradar.data.Store

class PushService : FirebaseMessagingService() {
    override fun onNewToken(token: String) {
        val store = Store(this)
        store.pushToken = token
    }

    override fun onMessageReceived(message: RemoteMessage) {
        val n = message.notification ?: return
        val open = message.data["open"] ?: ""
        val intent = Intent(this, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP
            putExtra("open", open)
        }
        val pi = PendingIntent.getActivity(this, open.hashCode(), intent, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val notif = NotificationCompat.Builder(this, CasaApp.CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle(n.title ?: "Casa Invest Radar")
            .setContentText(n.body ?: "")
            .setStyle(NotificationCompat.BigTextStyle().bigText(n.body ?: ""))
            .setAutoCancel(true)
            .setContentIntent(pi)
            .build()
        val id = (message.data["alert_id"] ?: open).hashCode()
        try {
            NotificationManagerCompat.from(this).notify(id, notif)
        } catch (e: SecurityException) {
            // Permission de notification refusée : l'alerte reste visible dans l'onglet Alertes.
        }
    }
}
