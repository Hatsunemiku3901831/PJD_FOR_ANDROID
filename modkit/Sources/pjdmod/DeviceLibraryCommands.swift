import Foundation
import PJDModKit

private extension JSON {
    var library: DeviceLibrary {
        get throws {
            var library = try DeviceLibrary(mods: url("mods"), base: url("base"))
            library.sceneLimits = try SceneLimits(get("limits"))
            library.movieLimits = try MovieLimits(get("limits"))
            library.kernelVersion = androidVersion().map { String(cString: $0) }
            return library
        }
    }

    func runImport(_ progress: DeviceProgress) throws -> JSON {
        try library.importSource(url("source"), available: self["available"].integer,
                                 media: url("media"), imported: self["imported"].text,
                                 supplied: get("origin"), progress: progress, cancelled: AndroidWork.cancelled)
    }
}

#if DEBUG
// 在正常进度限频前拦住第一次到达的指定阶段。标志只供调试包的自制输入验收。
private func debugImport(_ request: JSON, trap: Bool) throws -> JSON {
    let point = try request["stage"].text
    let seconds = trap ? 1 : try request["seconds"].integer
    guard ["解包", "转制", "入库"].contains(point), (1...360).contains(seconds) else {
        throw ModKitError("调试阶段或等待秒数不正确")
    }
    let marker = try request.url("mods").appendingPathComponent("tmp/debug-stage")
    var reached = false
    defer { if reached { try? FileManager.default.removeItem(at: marker) } }
    return try request.runImport { stage, done, total, written in
        if !reached && point == stage {
            reached = true
            _ = FileManager.default.createFile(atPath: marker.path, contents: Data(stage.utf8))
            if trap { fatalError("工作进程调试中断，\(stage)") }
            let until = ProcessInfo.processInfo.systemUptime + Double(seconds)
            while ProcessInfo.processInfo.systemUptime < until && !AndroidWork.cancelled() {
                Thread.sleep(forTimeInterval: 0.04)
            }
        }
        AndroidWork.report(stage, done, total, written)
    }
}

let debugCommands: [String: Operation] = {
    var commands: [String: Operation] = [
        "debug-wait": { try debugImport($0, trap: false) },
        "debug-trap": { try debugImport($0, trap: true) },
    ]
    #if PJD_CUTS
    commands["debug-cut"] = { request in
        try request.library.cutFixture(request.output, makeBase: request["makeBase"].boolean)
        return [:]
    }
    #endif
    return commands
}()
#else
let debugCommands: [String: Operation] = [:]
#endif

let libraryCommands: [String: Operation] = [
    "device-import": { try $0.runImport(AndroidWork.report) },
    "device-enable": { request in
        try request.library.setEnabled(request["id"].text, enabled: true)
        return [:]
    },
    "device-disable": { request in
        try request.library.setEnabled(request["id"].text, enabled: false)
        return [:]
    },
    "device-delete": { request in
        try request.library.delete(request["id"].text)
        return [:]
    },
    "device-plan-copy": { request in
        try request.library.editPlans { try $0.copy(request["name"].text) }
        return [:]
    },
    "device-plan-rename": { request in
        try request.library.editPlans { try $0.rename(request["name"].text, to: request["to"].text) }
        return [:]
    },
    "device-plan-delete": { request in
        try request.library.editPlans { try $0.delete(request["name"].text) }
        return [:]
    },
    "device-plan-switch": { request in
        try request.library.editPlans { try $0.select(request["name"].text) }
        return [:]
    },
    "device-open": { request in
        try DeviceLibrary.open(mods: request.url("mods"), base: request.url("base"),
                               mounted: request["mounted"].strings, busy: request["busy"].boolean,
                               kit: androidVersion().map { String(cString: $0) },
                               limits: SceneLimits(request.get("limits")), movieLimits: MovieLimits(request.get("limits")))
    },
    "device-list": { try $0.library.list(available: $0.get("available")?.integer) },
    "device-order": { request in
        try request.library.setOrder(request["order"].strings)
        return [:]
    },
    "device-apply": { request in
        ["result": .string(try request.library.apply(mounted: request["mounted"].strings))]
    },
    "device-reapply": { request in
        ["result": .string(try request.library.reapply(mounted: request["mounted"].strings))]
    },
]
