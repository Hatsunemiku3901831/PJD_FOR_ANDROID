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
val images = profile.parentFile.resolve("images.tsv").readLines().joinToString("\n")
val kernel = providers.gradleProperty("pjdKernel").orNull.orEmpty()
// 第二档只供电脑生成检查，首批仅接收表中第一档。
val displays = profile.parentFile.resolve("display.tsv").readLines().drop(1)
    .first { it.isNotBlank() && !it.startsWith('#') }.substringBefore('\t')

val trialCode = providers.gradleProperty("pjdTrialCode").orNull?.toInt()
val signing = repo.resolve("local.properties").takeIf { it.isFile }?.readLines()
    .orEmpty().map { it.trimStart('\uFEFF', ' ', '\t') }.filter { it.startsWith("pjd.release") }
    .associate { it.substringBefore('=').trim() to it.substringAfter('=') }

android {
    namespace = "dev.pjdfa.game"
    compileSdk = libs.versions.sdk.get().toInt()
    buildToolsVersion = libs.versions.buildTools.get()

    defaultConfig {
        applicationId = "dev.pjdfa.game"
        minSdk = libs.versions.minSdk.get().toInt()
        targetSdk = libs.versions.sdk.get().toInt()
        versionCode = 200
        versionName = "0.2.0"
        resValue("string", "game_version", game.getValue("build").split('\t')[1])
        ndk { abiFilters += "arm64-v8a" }
        resValue("string", "app_name", game.getValue("name"))
        buildConfigField("String", "GAME_LANGUAGE", "\"${game.getValue("language")}\"")
        buildConfigField("String", "MODULES", "\"${game.getValue("modules")}\"")
        buildConfigField("String", "DISPLAYS", "\"$displays\"")
        buildConfigField("String", "GAME_IMAGES", groovy.json.JsonOutput.toJson(images))
        buildConfigField("String", "KERNEL", "\"$kernel\"")
    }

    // 副本沿用主目录已有的调试身份，试装包也只用这一份。
    providers.gradleProperty("pjdDebugStore").orNull?.let {
        signingConfigs["debug"].storeFile = file(it)
    }
    val release = buildTypes["release"]
    release.signingConfig = if (signing.isEmpty()) {
        tasks.matching { it.name == "assembleRelease" }.configureEach {
            doFirst { logger.lifecycle("未设置正式签名，release 使用本机临时调试身份，仅供本地验证") }
        }
        signingConfigs["debug"]
    } else {
        signingConfigs.create("distribution") {
            storeFile = repo.resolve(signing.getValue("pjd.releaseStoreFile"))
            storePassword = signing.getValue("pjd.releaseStorePassword")
            keyAlias = signing.getValue("pjd.releaseKeyAlias")
            keyPassword = signing.getValue("pjd.releaseKeyPassword")
        }
    }
    buildTypes.create("trial") {
        initWith(release)
        applicationIdSuffix = ".trial"
        signingConfig = signingConfigs["debug"]
    }
    sourceSets["main"].assets.srcDir(output.resolve("assets"))
    sourceSets["debug"].jniLibs.srcDir(output.resolve("jni/debug"))
    for (type in listOf("release", "trial")) {
        sourceSets[type].assets.srcDir(output.resolve("releaseAssets"))
        sourceSets[type].jniLibs.srcDir(output.resolve("jni/release"))
    }
    packaging.jniLibs {
        useLegacyPackaging = true
        keepDebugSymbols += setOf("**/libdmhost.so", "**/libPJDKit.so", "**/libpjdfjni.so", "**/libpjdf_shaders.so")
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

// 许可只用仓库中已有的原文，避免在应用内再维护一份副本。
abstract class LicenseResources : DefaultTask() {
    @get:InputFiles abstract val texts: ConfigurableFileCollection
    @get:Input abstract val names: ListProperty<String>
    @get:OutputDirectory abstract val directory: DirectoryProperty

    @TaskAction fun generate() {
        val file = directory.file("raw/licenses.txt").get().asFile
        file.parentFile.mkdirs()
        file.bufferedWriter().use { writer ->
            for ((name, source) in names.get().zip(texts)) {
                val raw = source.readText()
                val body = when {
                    source.parentFile.name == "wrapper" ->
                        raw.substringBefore("END OF TERMS AND CONDITIONS") + "END OF TERMS AND CONDITIONS"
                    else -> raw
                }
                writer.write(name + "\n\n" + body.trim() + "\n\n")
            }
        }
    }
}

val notices: LicenseResources.() -> Unit = {
    val dm = "native/runtime/nxnative/dm"
    val third = "$dm/third_party"
    val sources = linkedMapOf(
        "PJD_FOR_ANDROID" to "LICENSE",
        "NX2Android" to "native/runtime/nxnative/LICENSE",
        "PJDIOS" to "docs/licenses/PJDIOS.txt",
        "PJDAndroid" to "docs/licenses/PJDAndroid.txt",
        "TOMLDecoder" to "modkit/Vendor/TOMLDecoder/LICENSE.md",
        "DSC 参数表" to "modkit/LICENSE-DSC.txt",
        "libarchive" to "modkit/Vendor/CArchive/COPYING",
        "libarchive 补充声明" to "modkit/Vendor/CArchive/NOTICES",
        "Ryujinx" to "$third/ryujinx/LICENSE.txt",
        "Spv.Generator" to "$third/ryujinx/src/Spv.Generator/LICENSE",
        ".NET NativeAOT" to "docs/licenses/NativeAOT.txt",
        ".NET 第三方声明" to "docs/licenses/NativeAOT-NOTICES.txt",
        "liblzma" to "modkit/Vendor/CLzma/COPYING.0BSD",
        "stb_vorbis" to "modkit/Vendor/stb_vorbis/LICENSE",
        "bcdec" to "$third/bcdec/LICENSE",
        "libvpx" to "$third/libvpx/LICENSE",
        "Zstandard" to "$third/zstd/LICENSE",
        "Snapdragon Game Super Resolution" to "$dm/android/shaders/sgsr1.LICENSE",
        "融合像素字体" to "$third/fusion-pixel-font/OFL.txt",
        "方舟像素字体" to "$third/fusion-pixel-font/LICENSES/ark-pixel/OFL.txt",
        "俐方体" to "$third/fusion-pixel-font/LICENSES/cubic-11/OFL.txt",
        "Galmuri" to "$third/fusion-pixel-font/LICENSES/galmuri/LICENSE.txt",
        "Kotlin、kotlinx.serialization" to "android/gradle/wrapper/LICENSE",
        "Swift、FoundationICU" to "docs/licenses/Swift.txt",
        "ICU" to "docs/licenses/ICU.txt",
        "SQLite" to "docs/licenses/SQLite.txt",
        "deko3d" to "docs/licenses/deko3d.txt",
        "libadrenotools" to "$third/libadrenotools/LICENSE",
        "linkernsbypass" to "$third/libadrenotools/lib/linkernsbypass/LICENSE",
        "思源黑体" to "features/zh-hans/OFL.txt",
        "Unicode" to "features/zh-hans/Unicode.txt",
    )
    names.set(sources.keys)
    texts.from(sources.values.map(repo::resolve))
}

androidComponents.onVariants { variant ->
    if (variant.name == "trial") trialCode?.let { code -> variant.outputs.forEach { it.versionCode.set(code) } }
    val name = variant.name.replaceFirstChar { it.uppercase() }
    val licenses = tasks.register<LicenseResources>("generate${name}Licenses") { notices() }
    variant.sources.res?.addGeneratedSourceDirectory(licenses, LicenseResources::directory)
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
