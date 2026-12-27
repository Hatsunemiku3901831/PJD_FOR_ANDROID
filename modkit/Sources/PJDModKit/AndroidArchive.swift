import Foundation

extension ModKitError {
    init(archive file: URL, detail: String) {
        // CArchive 的 ZIP 与 7z 读取器对未编入的 bzip2 返回不同的错误。
        if detail == "BZ2 codec is unsupported" ||
           (detail.hasPrefix("Unsupported ZIP compression method") && detail.hasSuffix("bzip)")) {
            self.init("压缩方式不支持，请解压后重新打包")
        } else {
            self.init("\(file.lastPathComponent) \(detail)")
        }
    }
}
