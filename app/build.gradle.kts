import org.gradle.api.GradleException

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.android)
    alias(libs.plugins.kotlin.compose)
}

fun resolveSigningProperty(name: String): String? =
    (project.findProperty(name) as? String)?.takeIf { it.isNotBlank() }
        ?: System.getenv(name)?.takeIf { it.isNotBlank() }

val releaseStoreFilePath = resolveSigningProperty("POCKETHID_RELEASE_STORE_FILE")
val releaseStorePassword = resolveSigningProperty("POCKETHID_RELEASE_STORE_PASSWORD")
val releaseKeyAlias = resolveSigningProperty("POCKETHID_RELEASE_KEY_ALIAS")
val releaseKeyPassword = resolveSigningProperty("POCKETHID_RELEASE_KEY_PASSWORD")

val releaseStoreFileObj = releaseStoreFilePath?.let { path ->
    val candidate = file(path)
    if (candidate.exists()) candidate else rootProject.file(path)
}
val hasReleaseSigning = releaseStoreFileObj != null &&
    releaseStoreFileObj.exists() &&
    releaseStoreFileObj.isFile &&
    releaseStorePassword != null &&
    releaseKeyAlias != null &&
    releaseKeyPassword != null

android {
    namespace = "dev.aleian.pockethid"
    compileSdk = 35

    defaultConfig {
        applicationId = "dev.aleian.pockethid"
        minSdk = 28
        targetSdk = 35
        versionCode = 28
        versionName = "2.4.5-rc1"

        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    signingConfigs {
        create("release") {
            if (hasReleaseSigning) {
                storeFile = releaseStoreFileObj
                storePassword = releaseStorePassword
                keyAlias = releaseKeyAlias
                keyPassword = releaseKeyPassword
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            if (hasReleaseSigning) {
                signingConfig = signingConfigs.getByName("release")
            }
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
    kotlinOptions {
        jvmTarget = "17"
    }
    buildFeatures {
        compose = true
    }
}

gradle.taskGraph.whenReady {
    val guardedReleaseTaskSuffixes = setOf(
        "assembleRelease",
        "bundleRelease",
        "packageRelease",
        "signReleaseBundle"
    )
    val hasReleaseArtifactTask = allTasks.any { task ->
        guardedReleaseTaskSuffixes.any { suffix -> task.name.endsWith(suffix) }
    }
    if (hasReleaseArtifactTask && !hasReleaseSigning) {
        val missingDetails = buildList {
            if (releaseStoreFilePath == null) {
                add("POCKETHID_RELEASE_STORE_FILE (not set)")
            } else if (releaseStoreFileObj == null || !releaseStoreFileObj.exists() || !releaseStoreFileObj.isFile) {
                add("POCKETHID_RELEASE_STORE_FILE (file not found: $releaseStoreFilePath)")
            }
            if (releaseStorePassword == null) add("POCKETHID_RELEASE_STORE_PASSWORD")
            if (releaseKeyAlias == null) add("POCKETHID_RELEASE_KEY_ALIAS")
            if (releaseKeyPassword == null) add("POCKETHID_RELEASE_KEY_PASSWORD")
        }
        throw GradleException(
            "Release signing is required for release builds (fail-closed guard). " +
                "Missing or invalid Gradle properties / environment variables: ${missingDetails.joinToString(", ")}. " +
                "Provide POCKETHID_RELEASE_STORE_FILE, POCKETHID_RELEASE_STORE_PASSWORD, " +
                "POCKETHID_RELEASE_KEY_ALIAS, and POCKETHID_RELEASE_KEY_PASSWORD via -P flags, gradle.properties, or environment variables."
        )
    }
}

dependencies {
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.lifecycle.runtime.ktx)
    implementation(libs.androidx.lifecycle.viewmodel.compose)
    implementation(libs.androidx.activity.compose)
    implementation(platform(libs.androidx.compose.bom))
    implementation(libs.androidx.ui)
    implementation(libs.androidx.ui.graphics)
    implementation(libs.androidx.ui.tooling.preview)
    implementation(libs.androidx.material3)
    implementation(libs.androidx.material.icons.extended)
    implementation(libs.androidx.datastore.preferences)
    implementation(libs.kotlinx.coroutines.android)

    // 100% Offline PC QR Pairing (CameraX + pure-Java ZXing Core, zero Play Services)
    implementation(libs.androidx.camera.core)
    implementation(libs.androidx.camera.camera2)
    implementation(libs.androidx.camera.lifecycle)
    implementation(libs.androidx.camera.view)
    implementation(libs.zxing.core)

    debugImplementation("androidx.compose.ui:ui-tooling")
    debugImplementation("androidx.compose.ui:ui-test-manifest")

    testImplementation("junit:junit:4.13.2")
}
