import Foundation
import CryptoKit

/// Системная метка карантина macOS (`com.apple.quarantine`) для файла.
/// Системная метка и запись карантина SHAV — разные вещи: метку ставит macOS
/// (браузер, почта, загрузка), а SHAV ведёт собственный учёт (`$SHAV_STATE/quarantine`).
struct QuarantineLabel {
    let path: String
    let present: Bool
    let rows: [(key: String, value: String)]

    var summary: String {
        if !present { return "метки com.apple.quarantine нет" }
        let agent = rows.first(where: { $0.key == "NSQuarantineAgentName" })?.value
        return "метка com.apple.quarantine есть" + (agent.map { " · агент: \($0)" } ?? "")
    }
}

enum QuarantineMeta {
    /// Прочитать метку через URLResourceValues.quarantineProperties (там, где ОС их даёт).
    static func read(path: String) -> QuarantineLabel {
        let url = URL(fileURLWithPath: path)
        var rows: [(key: String, value: String)] = []
        var present = false
        if let values = try? url.resourceValues(forKeys: [.quarantinePropertiesKey]),
           let props = values.quarantineProperties {
            present = true
            for (k, v) in props {
                rows.append((k, "\(v)"))
            }
            rows.sort { $0.key < $1.key }
        }
        // Сырое значение атрибута (может быть, если resourceValues не дал словаря)
        if !present, let raw = readRaw(path: path) {
            present = true
            rows = [("com.apple.quarantine", raw)]
        }
        return QuarantineLabel(path: path, present: present, rows: rows)
    }

    // MARK: Сырой xattr (для контролируемых файлов и диагностики)

    static func readRaw(path: String, name: String = "com.apple.quarantine") -> String? {
        let n = getxattr(path, name, nil, 0, 0, 0)
        guard n > 0 else { return nil }
        var buf = [UInt8](repeating: 0, count: n)
        let r = getxattr(path, name, &buf, n, 0, 0)
        guard r > 0 else { return nil }
        return String(bytes: buf[0..<r], encoding: .utf8)
    }

    /// Поставить метку (только для выделенных контролируемых файлов).
    /// Возвращает nil при успехе, иначе текст ошибки — операция не обходится.
    static func writeRaw(path: String, value: String, name: String = "com.apple.quarantine") -> String? {
        let data = Array(value.utf8)
        let rc = data.withUnsafeBytes { raw -> Int32 in
            setxattr(path, name, raw.baseAddress, data.count, 0, 0)
        }
        if rc == 0 { return nil }
        return "setxattr: \(String(cString: strerror(errno)))"
    }

    /// Снять метку. Возвращает nil при успехе, иначе текст ошибки.
    static func removeRaw(path: String, name: String = "com.apple.quarantine") -> String? {
        let rc = removexattr(path, name, 0)
        if rc == 0 { return nil }
        return "removexattr: \(String(cString: strerror(errno)))"
    }

    // MARK: Хэш файла

    /// SHA-256 файла (hex) — для действий «Доверять» по пути.
    static func sha256Hex(ofFile path: String) -> String? {
        guard let handle = FileHandle(forReadingAtPath: path) else { return nil }
        defer { try? handle.close() }
        var hasher = SHA256()
        while true {
            let data = handle.readData(ofLength: 1 << 20)
            if data.isEmpty { break }
            hasher.update(data: data)
        }
        return hasher.finalize().map { String(format: "%02x", $0) }.joined()
    }
}
