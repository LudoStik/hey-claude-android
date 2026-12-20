import org.jetbrains.kotlin.gradle.dsl.JvmTarget

// Fixed signing key, so a new build installs over the old one without uninstalling.
// The CI workflow restores the keystore from GitHub secrets and sets these variables.
// Without them (a fork, a local build) Gradle falls back to the usual debug key.
val signingKeystore: File? = System.getenv("SIGNING_KEYSTORE_FILE")
    ?.takeIf { it.isNotBlank() }
    ?.let(::File)
    ?.takeIf { it.isFile }

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.android)
    alias(libs.plugins.kotlin.compose)
}

android {
    namespace = "io.github.serifdrms.heyclaude"
    compileSdk = 37

    defaultConfig {
        applicationId = "io.github.serifdrms.heyclaude"
        minSdk = 29
        targetSdk = 36
        versionCode = 6
        versionName = "0.4.0"

        // Real phones only; keeps the APK small.
        ndk {
            abiFilters += listOf("arm64-v8a", "armeabi-v7a")
        }
    }

    signingConfigs {
        if (signingKeystore != null) {
            create("fixed") {
                storeFile = signingKeystore
                storePassword = System.getenv("SIGNING_STORE_PASSWORD")
                keyAlias = System.getenv("SIGNING_KEY_ALIAS")
                keyPassword = System.getenv("SIGNING_KEY_PASSWORD")
            }
        }
    }

    buildTypes {
        debug {
            if (signingKeystore != null) signingConfig = signingConfigs.getByName("fixed")
        }
        release {
            if (signingKeystore != null) signingConfig = signingConfigs.getByName("fixed")
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildFeatures {
        compose = true
        aidl = true
        buildConfig = true
    }
}

kotlin {
    compilerOptions {
        jvmTarget.set(JvmTarget.JVM_17)
    }
}

dependencies {
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.lifecycle.runtime.compose)
    implementation(platform(libs.androidx.compose.bom))
    implementation(libs.androidx.compose.ui)
    implementation(libs.androidx.compose.ui.tooling.preview)
    implementation(libs.androidx.compose.material3)
    implementation(libs.onnxruntime.android)
    implementation(libs.shizuku.api)
    implementation(libs.shizuku.provider)

    debugImplementation(libs.androidx.compose.ui.tooling)

    testImplementation(libs.junit)
}
