import java.util.Properties

plugins { id("com.android.application") }

// From the Wearables Developer Center. Both can stay "0" while Developer Mode is on in the Meta AI app.
val own = Properties().apply { rootDir.resolve("local.properties").takeIf { it.exists() }?.inputStream()?.use { load(it) } }

android {
    namespace = "app.focusedhearing.glasses"
    compileSdk = 37
    defaultConfig {
        applicationId = "app.focusedhearing.glasses"
        minSdk = 31
        targetSdk = 36
        versionCode = 1
        versionName = "0.2.0"
        manifestPlaceholders["mwdat_application_id"] = own.getProperty("mwdat_application_id", "0")
        manifestPlaceholders["mwdat_client_token"] = own.getProperty("mwdat_client_token", "0")
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

dependencies {
    implementation("androidx.activity:activity-ktx:1.13.0")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.11.1")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("com.meta.wearable:mwdat-core:1.2.0")
    implementation("com.meta.wearable:mwdat-camera:1.2.0")
    debugImplementation("com.meta.wearable:mwdat-mockdevice:1.2.0")   // pretend glasses, for testing without any
}
