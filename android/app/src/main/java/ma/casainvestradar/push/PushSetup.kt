package ma.casainvestradar.push

import android.content.Context
import com.google.firebase.FirebaseApp
import com.google.firebase.FirebaseOptions
import com.google.firebase.messaging.FirebaseMessaging
import ma.casainvestradar.BuildConfig

/** Push FCM optionnel. Sans configuration au build : alertes in-app uniquement. */
object PushSetup {
    val configuredInBuild: Boolean
        get() = BuildConfig.FCM_PROJECT_ID.isNotBlank() && BuildConfig.FCM_APP_ID.isNotBlank() &&
            BuildConfig.FCM_API_KEY.isNotBlank() && BuildConfig.FCM_SENDER_ID.isNotBlank()

    fun init(context: Context, onToken: (String) -> Unit): Boolean {
        if (!configuredInBuild) return false
        return try {
            if (FirebaseApp.getApps(context).isEmpty()) {
                val options = FirebaseOptions.Builder()
                    .setProjectId(BuildConfig.FCM_PROJECT_ID)
                    .setApplicationId(BuildConfig.FCM_APP_ID)
                    .setApiKey(BuildConfig.FCM_API_KEY)
                    .setGcmSenderId(BuildConfig.FCM_SENDER_ID)
                    .build()
                FirebaseApp.initializeApp(context, options)
            }
            val messaging = FirebaseMessaging.getInstance()
            messaging.isAutoInitEnabled = true
            messaging.token.addOnCompleteListener { task ->
                if (task.isSuccessful) {
                    val t = task.result
                    if (t != null) onToken(t)
                }
            }
            true
        } catch (e: Exception) {
            false
        }
    }
}
