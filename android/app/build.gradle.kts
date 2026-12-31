plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

fun cfg(name: String): String = ((project.findProperty(name) as String?) ?: System.getenv(name) ?: "").trim()
fun esc(s: String): String = "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"") + "\""

// L'URL du serveur vient de la variable GitHub API_BASE_URL (jamais un secret, jamais une valeur par défaut).
val apiBaseUrl = cfg("API_BASE_URL").trimEnd('/')
if (apiBaseUrl.isNotEmpty()) {
    val loopback = Regex("(?i)^https://(localhost|127\\.|0\\.0\\.0\\.0|\\[::1]|10\\.0\\.2\\.2)")
    val placeholder = Regex("(?i)(example\\.(com|org|net)|your[-_]?(api|server|domain)|changeme|placeholder|<|>|xxx)")
    if (!apiBaseUrl.startsWith("https://") || loopback.containsMatchIn(apiBaseUrl) || placeholder.containsMatchIn(apiBaseUrl)) {
        throw GradleException("API_BASE_URL refusée : une URL HTTPS publique est requise (ni HTTP, ni localhost, ni loopback, ni valeur d'exemple).")
    }
}
val releaseKeystore = cfg("RELEASE_KEYSTORE_PATH")

android {
    namespace = "ma.casainvestradar"
    compileSdk = 35

    defaultConfig {
        applicationId = "ma.casainvestradar"
        minSdk = 26
        targetSdk = 35
        versionCode = 1
        versionName = "1.0.0"
        buildConfigField("String", "API_BASE_URL", esc(apiBaseUrl))
        buildConfigField("String", "FCM_PROJECT_ID", esc(cfg("FCM_PROJECT_ID")))
        buildConfigField("String", "FCM_APP_ID", esc(cfg("FCM_APP_ID")))
        buildConfigField("String", "FCM_API_KEY", esc(cfg("FCM_API_KEY")))
        buildConfigField("String", "FCM_SENDER_ID", esc(cfg("FCM_SENDER_ID")))
    }

    signingConfigs {
        create("release") {
            if (releaseKeystore.isNotEmpty()) {
                storeFile = file(releaseKeystore)
                storePassword = cfg("RELEASE_KEYSTORE_PASSWORD")
                keyAlias = cfg("RELEASE_KEY_ALIAS")
                keyPassword = cfg("RELEASE_KEY_PASSWORD")
            }
        }
    }

    buildTypes {
        getByName("release") {
            isMinifyEnabled = false
            if (releaseKeystore.isNotEmpty()) {
                signingConfig = signingConfigs.getByName("release")
            }
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
        freeCompilerArgs += listOf("-opt-in=androidx.compose.material3.ExperimentalMaterial3Api")
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
    testOptions {
        unitTests.isReturnDefaultValues = true
    }
    lint {
        abortOnError = true
        checkReleaseBuilds = false
    }
    packaging {
        resources.excludes += "/META-INF/{AL2.0,LGPL2.1}"
    }
}

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2024.12.01")
    implementation(composeBom)
    implementation("androidx.core:core-ktx:1.15.0")
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.8.7")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-graphics")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-core")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
    implementation(platform("com.google.firebase:firebase-bom:33.7.0"))
    implementation("com.google.firebase:firebase-messaging")

    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20240303")
}
