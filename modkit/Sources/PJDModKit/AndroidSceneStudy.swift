import Foundation

// 进程内仅保留上一批实际参与的原件分析。每个请求独立取值、补齐依赖，号段和改名留给本次方案。
struct SceneStudy {
    struct Key: Hashable {
        let source: String, version: String

        init?(_ request: SceneRequest, _ reuse: SceneReuse?) {
            guard !request.source.isEmpty, let version = reuse?.version, !version.isEmpty else { return nil }
            source = request.source
            self.version = version
        }
    }

    private static let lock = NSLock()
    private static var saved = [Key: SceneStudy]()

    static var latest: [Key: SceneStudy] {
        get { lock.withLock { saved } }
        set { lock.withLock { saved = newValue } }
    }

    let source: SceneSource
    var dependencies = [SceneKey: [SceneKey]]()
    var models = [String: (meshes: [(id: Int, name: String)], textures: [Int], spots: [Int])]()
    var motions = [SceneKey: AndroidMotion]()
    var missingMeshes = Set<String>(), missingAuth = Set<String>()
    var unavailableReflect = Set<String>()
}
