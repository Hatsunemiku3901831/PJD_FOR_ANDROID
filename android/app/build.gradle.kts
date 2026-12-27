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

    // 本机验证两个变体都用项目的调试签名，副本只引用主目录现有的那一份。
    providers.gradleProperty("pjdDebugStore").orNull?.let {
        signingConfigs["debug"].storeFile = file(it)
    }
    buildTypes["release"].signingConfig = signingConfigs["debug"]
    sourceSets["main"].assets.srcDir(output.resolve("assets"))
    sourceSets["main"].jniLibs.srcDir(output.resolve("jni/work"))
    for (type in listOf("debug", "release")) {
        sourceSets[type].jniLibs.srcDir(output.resolve("jni/$type"))
    }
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

// 华为桌面会把 targetPackage 的字符串资源当成编号。各变体直接写展开后的包名。
abstract class ShortcutResources : DefaultTask() {
    @get:Input abstract val appId: Property<String>
    @get:InputFile abstract val template: RegularFileProperty
    @get:OutputDirectory abstract val directory: DirectoryProperty

    @TaskAction fun generate() {
        val xml = directory.file("xml/shortcuts.xml").get().asFile
        xml.parentFile.mkdirs()
        xml.writeText(template.get().asFile.readText().replace("@APP_ID@", appId.get()))
    }
}

androidComponents.onVariants { variant ->
    val task = tasks.register<ShortcutResources>("generate" + variant.name.replaceFirstChar { it.uppercase() } + "Shortcut") {
        appId.set(variant.applicationId)
        template.set(layout.projectDirectory.file("src/main/shortcut/xml/shortcuts.xml"))
    }
    variant.sources.res?.addGeneratedSourceDirectory(task, ShortcutResources::directory)
}

kotlin { compilerOptions { jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17) } }

dependencies {
    implementation(libs.kotlinx.json)
    testImplementation(libs.junit)
}
