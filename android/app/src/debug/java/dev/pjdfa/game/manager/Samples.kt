package dev.pjdfa.game.manager

import dev.pjdfa.game.Manage

// 全部为自制的文字和体积数值，不读本机的包、游戏或存档。
internal enum class Sample {
    EMPTY, PREPARING, LARGE, PARTIAL, LIMIT, COVERED, PENDING, APPLYING, FAILED,
    PLAYING, CRASH, MISSING, MOUNT, LONG, IMPORTING, CANCELLED, SPACE;

    val launch: Manage get() = when (this) {
        CRASH -> Manage("上次游戏崩溃。\n演奏时画面停止响应，请重试。")
        MISSING -> Manage("缺少启动清单 generated/manifest.json，请先传入生成物。")
        MOUNT -> Manage("MOD 结果不完整，重新应用就好。", withoutModsFirst = true)
        else -> Manage()
    }
}

internal data class SamplePart(
    val kind: Layer, val title: String, val number: Int = 0,
    val rejected: String? = null, val notice: String? = null,
)

internal data class SamplePack(
    val id: String, val name: String, val author: String, val version: String, val description: String,
    val bytes: Long, val contents: List<SamplePart>, val enabled: Boolean = true, val source: String = "$name.zip",
)

// 自制合辑中配置分属两层文件夹，其余来源只演示一份配置。不访问任何原件。
internal val sampleArchive = ImportSource("content://fixture/collection", "桥下合辑.zip")

internal fun ImportSource.samplePacks(): List<SamplePack> {
    val titles = when {
        this == sampleArchive -> listOf("河岸灯火", "桥下回声")
        folder -> listOf(name)
        else -> listOf(name.substringBeforeLast('.'))
    }
    return titles.mapIndexed { index, title ->
        SamplePack("source-$uri-$index", title, "调试样本", "1.0", "用于演示导入的自制内容。",
            2_097_152, listOf(SamplePart(Layer.RESOURCE, "节奏按键音")), source = name)
    }
}

internal fun Sample.packs(): List<SamplePack> = buildList {
    if (this@packs == Sample.EMPTY || this@packs == Sample.PREPARING) return@buildList
    val covered = this@packs == Sample.COVERED
    val long = this@packs == Sample.LONG
    val title = if (long) "夏至夜行\n" + "一路从西岸开往海边的末班车与第十二个没有名字的小站".repeat(9) else "夏至夜行"
    val note = if (long) "https://example.invalid/library\n<b>这是包里的原文</b>\n" +
        "沿途有几座小站。\n经过站台时，请留意车窗外的灯光。".repeat(22) else "海风吹过高架桥，开往西岸的末班车缓缓驶出。"
    add(SamplePack("summer", title, "白线工作室", "2.1", note, 423_624_192, listOf(
        SamplePart(Layer.SONG, "窗边座位", 7101),
        SamplePart(Layer.SONG, "海岸折返", 7102),
        SamplePart(Layer.SCENE, "高架车站"),
    )))
    add(SamplePack("glass", "青玻璃", "灯市", "1.0", "两首写给小城的歌，重新编配了节奏。", 118_946_312, listOf(
        SamplePart(Layer.SONG, "夜班之后", if (covered) 7101 else 7201),
        SamplePart(Layer.SONG, "雨幕", if (covered) 7102 else 7202),
    )))
    add(SamplePack("garden", "空中花园", "小满", "3.0", "三首新歌和一处露台。", 350_617_600, listOf(
        SamplePart(Layer.SONG, "薄暮", 7301, notice = "没有找到舞台，改放影片"),
        SamplePart(Layer.SONG, "留白", 7302, rejected = "缺少主音轨，这首歌没有收下"),
        SamplePart(Layer.SONG, "晨露", 7303, rejected = "困难谱的音符时间倒退，没有可用谱面"),
        SamplePart(Layer.SCENE, "花房露台"),
    )))
    add(SamplePack("birds", "白鸟与冬青", "晴朗裁缝店", "1.3", "配套的风衣和围巾。", 23_757_824, listOf(
        SamplePart(Layer.COSTUME, "冬青风衣"), SamplePart(Layer.COSTUME, "羽绒围巾"),
    )))
    add(SamplePack("wind", "风向标", "旧书局", "1.5", "傍晚的广场与商店街。", 79_613_952,
        listOf(SamplePart(Layer.SCENE, "街角广场")), enabled = false))
    add(SamplePack("wood", "木质按键音", "小满", "1.0", "更轻的敲击声。", 487_213,
        listOf(SamplePart(Layer.RESOURCE, "木琴按键音"))))
    if (this@packs == Sample.LARGE) {
        val series = listOf("天文台", "雨林", "追风者", "星图", "春游", "夜游船", "湖心岛", "云杉")
        repeat(300 - size) { i ->
            val name = "${series[i % series.size]} · 第 ${1 + i / series.size} 辑"
            add(SamplePack("demo-$i", name, "明信片小组", "1.2", "一首旅行组曲。", (13L + i) * 1_048_576,
                listOf(SamplePart(Layer.SONG, "远行 ${i + 1}", 8000 + i)), enabled = i % 5 != 0))
        }
    }
}
