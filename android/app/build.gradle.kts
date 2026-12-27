plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.android)
}

val repo = rootDir.parentFile
val output = repo.resolve("private/build/android")
layout.buildDirectory.set(output.resolve("app"))
val profile = repo.resolve("profiles").walkTopDown().single { it.name == "game.tsv" }
val game = profile.readLines().filterNot { it.isBlank() || it.startsWith('#') }
    .associate { it.substringBefore('\t') to it.substringAfter('\t') }
val images = profile.parentFile.resolve("images.tsv").readLines().drop(1).joinToString(" ") {
    val fields = it.split('\t')
    listOf(fields[0], fields[3], fields[5]).joinToString(":")
}
val displays = profile.parentFile.resolve("display.tsv").readLines().drop(1)
    .filterNot { it.isBlank() || it.startsWith('#') }.joinToString(" ") { it.substringBefore('\t') }

android {
    namespace = "dev.pjdfa.game"
    compileSdk = libs.versions.sdk.get().toInt()
    buildToolsVersion = libs.versions.buildTools.get()

    defaultConfig {
        applicationId = "dev.pjdfa.game"
        minSdk = libs.versions.minSdk.get().toInt()
        targetSdk = libs.versions.sdk.get().toInt()
        versionCode = 1
        versionName = "0.1"
        ndk { abiFilters += "arm64-v8a" }
        resValue("string", "app_name", game.getValue("name"))
        buildConfigField("String", "GAME_LANGUAGE", "\"${game.getValue("language")}\"")
        buildConfigField("String", "MODULES", "\"${game.getValue("modules")}\"")
        buildConfigField("String", "DISPLAYS", "\"$displays\"")
        buildConfigField("String", "GAME_IMAGES", "\"$images\"")
    }

    sourceSets["debug"].jniLibs.srcDir(output.resolve("jniLibs"))
    sourceSets["debug"].assets.srcDir(output.resolve("assets"))
    packaging.jniLibs {
        useLegacyPackaging = false
        keepDebugSymbols += setOf("**/libdmhost.so", "**/libPJDKit.so", "**/libpjdfjni.so")
    }
    buildFeatures { buildConfig = true }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

// 当前只接 AGP 的调试签名。
androidComponents.beforeVariants(androidComponents.selector().withBuildType("release")) {
    it.enable = false
}

kotlin { compilerOptions { jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17) } }

dependencies {
    implementation(libs.kotlinx.json)
    testImplementation(libs.junit)
}
