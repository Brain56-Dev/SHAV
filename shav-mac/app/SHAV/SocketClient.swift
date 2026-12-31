import Foundation
import Darwin

/// Ошибки канала Unix-сокета.
enum SocketError: LocalizedError {
    case pathTooLong(String)
    case connect(String, Int32)
    case send(String, Int32)
    case receive(String, Int32)
    case timeout(String)
    case badResponse(String)
    case closed(String)

    var errorDescription: String? {
        switch self {
        case .pathTooLong(let p): return "путь сокета длиннее 103 байт: \(p)"
        case .connect(let p, let e): return "не удалось подключиться к \(p): \(String(cString: strerror(e)))"
        case .send(let p, let e): return "ошибка отправки в \(p): \(String(cString: strerror(e)))"
        case .receive(let p, let e): return "ошибка чтения из \(p): \(String(cString: strerror(e)))"
        case .timeout(let p): return "таймаут ответа демона \(p)"
        case .badResponse(let t): return "демон ответил не JSON: \(t.prefix(120))"
        case .closed(let p): return "демон закрыл соединение без ответа (\(p))"
        }
    }
}

/// Клиент Unix-сокета shavd по действующему JSON-протоколу: одна строка JSON на
/// запрос, ответ — одна или несколько строк JSON (у скана возможны события).
final class SocketClient {
    let path: String
    private let queue: DispatchQueue

    init(path: String = SocketClient.defaultPath()) {
        self.path = path
        self.queue = DispatchQueue(label: "dev.shav.socket", qos: .userInitiated, attributes: .concurrent)
    }

    // MARK: Путь сокета

    /// Путь сокета по правилам обвязки `shav-mac/shav` и `shavd_socket()`:
    /// `SHAVD_SOCKET` → `XDG_RUNTIME_DIR/shav.sock` → `state/run/shav.sock`;
    /// при длине пути > 100 байт — короткий `${TMPDIR}/shav-<uid>/shavd.sock`.
    static func defaultPath() -> String {
        let env = ProcessInfo.processInfo.environment
        if let s = env["SHAVD_SOCKET"], !s.isEmpty { return s }
        if let d = UserDefaults.standard.string(forKey: "shav.socketPath"), !d.isEmpty { return d }
        let state = stateDir(env)
        if let xdg = env["XDG_RUNTIME_DIR"], !xdg.isEmpty, isDirWritable(xdg) {
            return xdg + "/shav.sock"
        }
        let run = state + "/run"
        let candidate = run + "/shavd.sock"
        if candidate.utf8.count > 100 {
            let tmp = env["TMPDIR"] ?? "/tmp"
            return tmp + "/shav-\(getuid())/shavd.sock"
        }
        return run + "/shav.sock"
    }

    static func stateDir(_ env: [String: String]) -> String {
        if let s = env["SHAV_STATE"], !s.isEmpty { return s }
        let home = env["HOME"] ?? NSHomeDirectory()
        let data: String
        if let d = env["SHAV_MAC_DATA"], !d.isEmpty { data = d }
        else { data = home + "/Library/Application Support/shav" }
        return data + "/state"
    }

    static func isDirWritable(_ p: String) -> Bool {
        var isDir: ObjCBool = false
        guard FileManager.default.fileExists(atPath: p, isDirectory: &isDir), isDir.boolValue else { return false }
        return FileManager.default.isWritableFile(atPath: p)
    }

    // MARK: Запрос

    /// Отправить запрос и дождаться финальной строки ответа. Строки-события
    /// (`"ev"` без `ok`/`error`, кроме `done`) пропускаются.
    func call(_ request: [String: Any], timeout: TimeInterval = 30) async throws -> [String: Any] {
        var data = try JSONSerialization.data(withJSONObject: request, options: [])
        data.append(10)
        let payload = data
        return try await withCheckedThrowingContinuation { (cont: CheckedContinuation<[String: Any], Error>) in
            queue.async {
                do {
                    let lines = try self.exchange(payload, timeout: timeout)
                    cont.resume(returning: lines.last ?? [:])
                } catch {
                    cont.resume(throwing: error)
                }
            }
        }
    }

    private func exchange(_ payload: Data, timeout: TimeInterval) throws -> [[String: Any]] {
        let fd = try connectSocket()
        defer { close(fd) }
        setTimeouts(fd, timeout)
        try sendAll(fd, payload)
        return try readJSONLines(fd, timeout: timeout)
    }

    private func connectSocket() throws -> Int32 {
        let fd = socket(AF_UNIX, SOCK_STREAM, 0)
        guard fd >= 0 else { throw SocketError.connect(path, errno) }
        var addr = sockaddr_un()
        addr.sun_len = UInt8(MemoryLayout<sockaddr_un>.size)
        addr.sun_family = sa_family_t(AF_UNIX)
        let bytes = Array(path.utf8)
        let cap = MemoryLayout.size(ofValue: addr.sun_path) - 1
        guard bytes.count <= cap else {
            close(fd)
            throw SocketError.pathTooLong(path)
        }
        withUnsafeMutableBytes(of: &addr.sun_path) { raw in
            let dst = raw.bindMemory(to: CChar.self)
            for (i, b) in bytes.enumerated() { dst[i] = CChar(bitPattern: b) }
            dst[bytes.count] = 0
        }
        let rc = withUnsafePointer(to: &addr) { p in
            p.withMemoryRebound(to: sockaddr.self, capacity: 1) { sp in
                Darwin.connect(fd, sp, socklen_t(MemoryLayout<sockaddr_un>.size))
            }
        }
        if rc != 0 {
            let e = errno
            close(fd)
            throw SocketError.connect(path, e)
        }
        return fd
    }

    private func setTimeouts(_ fd: Int32, _ timeout: TimeInterval) {
        var tv = timeval(tv_sec: Int(timeout), tv_usec: 0)
        let size = socklen_t(MemoryLayout<timeval>.size)
        setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, size)
        setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, size)
    }

    private func sendAll(_ fd: Int32, _ data: Data) throws {
        var sent = 0
        let total = data.count
        var err: Int32 = 0
        data.withUnsafeBytes { (raw: UnsafeRawBufferPointer) in
            guard let base = raw.bindMemory(to: UInt8.self).baseAddress else { err = EINVAL; return }
            while sent < total {
                let r = Darwin.send(fd, base + sent, total - sent, 0)
                if r < 0 {
                    if errno == EINTR { continue }
                    err = errno
                    return
                }
                if r == 0 { err = EPIPE; return }
                sent += r
            }
        }
        if err != 0 { throw SocketError.send(path, err) }
    }

    private func readJSONLines(_ fd: Int32, timeout: TimeInterval) throws -> [[String: Any]] {
        var buf: [UInt8] = []
        var out: [[String: Any]] = []
        var chunk = [UInt8](repeating: 0, count: 65536)
        while true {
            while let idx = buf.firstIndex(of: 10) {
                let line = Array(buf[0..<idx])
                buf.removeFirst(idx + 1)
                if line.isEmpty { continue }
                let obj = try parseLine(Data(line))
                out.append(obj)
                if Self.isFinal(obj) { return out }
            }
            let r = recv(fd, &chunk, chunk.count, 0)
            if r < 0 {
                if errno == EINTR { continue }
                if errno == EAGAIN || errno == EWOULDBLOCK { throw SocketError.timeout(path) }
                throw SocketError.receive(path, errno)
            }
            if r == 0 {
                if out.isEmpty { throw SocketError.closed(path) }
                return out
            }
            buf.append(contentsOf: chunk[0..<r])
        }
    }

    private func parseLine(_ data: Data) throws -> [String: Any] {
        guard let obj = try? JSONSerialization.jsonObject(with: data, options: []),
              let dict = obj as? [String: Any] else {
            throw SocketError.badResponse(String(data: data, encoding: .utf8) ?? "")
        }
        return dict
    }

    /// Финальная строка ответа: нет `ev` (обычный ответ), либо `ev == "done"`,
    /// либо есть `ok`/`error` (как у финального ответа скана).
    static func isFinal(_ obj: [String: Any]) -> Bool {
        if let ev = obj["ev"] as? String {
            if ev == "done" { return true }
            if obj["ok"] != nil || obj["error"] != nil || obj["report"] != nil { return true }
            return false
        }
        return obj["ok"] != nil || obj["error"] != nil || obj["report"] != nil
    }
}
