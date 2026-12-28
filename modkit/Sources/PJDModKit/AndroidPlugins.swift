import Foundation

// D01–D17。R08 在解包时已经略过实际 DLL，声明中的空串或不存在的文件都不算插件。
func packNotes(_ input: AndroidInput, omitted: [String], view: AndroidUpdate) throws -> [String] {
    var seen = Set<String>(), notes = [String]()
    let opd = omitted.filter { $0.lowercased().split(whereSeparator: { $0 == "/" || $0 == "\\" }).dropLast().contains("osage_play_data") }
    if !opd.isEmpty { notes.append("日版用不上布料预计算（OPD），省了 \(opd.count) 个文件") }
    let files = input.files.keys
    if files.contains(where: { $0.hasPrefix("script_nc/") || ["nc_db.toml", "mod_nc_pv_db.txt", "mod_nc_pv_field.txt"].contains($0) }) {
        notes.append("这些 New Classics 谱现在用不了")
    }
    for file in omitted.sorted(by: { $0.utf8.lexicographicallyPrecedes($1.utf8) }) where file.lowercased().hasSuffix(".dll") {
        let name = (file.replacing("\\", with: "/") as NSString).lastPathComponent
        guard seen.insert(name.lowercased()).inserted else { continue }
        let message = switch name.lowercased() {
        case "songlimitpatch.dll", "songslimitpatch.dll", "songidpatch.dll", "moduleidpatch.dll":
            "编号管理已经内置，不用装"
        case "expatch.dll": "难度开放已经内置，不用装"
        case "megamixthumbnailmanager.dll", "thumbnailsplitter.dll": "小图合并已经内置，不用装"
        case "lyricspatch.dll": "长歌词已经内置，不用装"
        case "openlyriclimit.dll": "能合并重复歌词，放不下的句子会留空"
        case "autoplay.dll": "自动演奏已经内置，不用装"
        case "highframerate.dll": "高帧率由安卓运行层控制，不读取 PC 插件配置"
        case "xsongpack.dll": "插件不会运行，会少粒子、反射和字幕"
        case "editeffect.dll", "editmot.dll", "opdplus.dll", "opdplaygen.dll", "leaderboardblocker.dll", "pv701.dll":
            "日版用不上这个 PC 插件，已跳过"
        case "oldman.dll", "savedatamigrator.dll": "只用可读的歌曲和素材，不运行 PC 功能或迁移 PC 存档"
        case "restorecutsongs.dll": "只导入可用歌曲，不运行 PC 版恢复补丁"
        case "divafinewindow.dll": "不能改变判定窗口"
        case "blackperformance.dll": "不能关闭舞台画面"
        case "disablewatermark.dll": "不能移除水印"
        case "futuretonecustomization.dll", "customizationposes.dll": "用不了 PC 版换装界面或姿势，衣装单独检查"
        case "assimpnet.dll", "modifierapi.dll", "fw1fontwrapper.dll": "这是 PC 插件的组件，安卓用不了"
        default: "PC 插件 \(name) 不会运行，依赖它的效果会缺失"
        }
        if !notes.contains(message) { notes.append(message) }
    }
    if seen.contains("lyricspatch.dll") && view.files.keys.contains(where: {
        $0.lowercased().wholeMatch(of: #/lyrics\/[^/]+\.toml/#) != nil
    }) {
        notes.append("独立歌词文件现在还用不了")
    }
    for key in ["dependencies", "depends", "dependency"] {
        for value in try input.config.get(key)?.items ?? [] where (try? dependency(value, enabled: enabledMods)) == nil {
            notes.append("作者写明要先装《\(value.pythonString)》")
        }
    }
    return notes
}
