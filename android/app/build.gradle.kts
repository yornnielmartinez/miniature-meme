plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.optios.gamestream"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.optios.gamestream"
        minSdk = 23
        targetSdk = 28
        versionCode = 1
        versionName = "0.1.0"
    }
}
