import Foundation
#if canImport(PythonKit)
import PythonKit
#endif

/// Канал, через который приложение получает данные SHAV.
enum ShavChannel: String {
    case pythonKit = "PythonKit"
    case socket = "Unix-сокет shavd"
}

/// Мост к бэкенду SHAV.
///
/// Основной канал — PythonKit (встроенный Python.framework, вызов общего
/// Python-компонента без форка). Резервный — async Unix-сокет к shavd по
/// действующему JSON-протоколу. Канал выбирается один раз на операцию:
/// при смене канала операция не отправляется повторно.
final class ShavBridge {
    static let shared = ShavBridge()

    private(set) var socket: SocketClient
    private(set) var channel: ShavChannel
    private(set) var channelNote: String

    private init() {
        self.socket = SocketClient()
        self.channel = .socket
        #if canImport(PythonKit)
        self.channelNote = "PythonKit подключён к проекту; данные идут через Unix-сокет shavd"
        #else
        self.channelNote = "PythonKit не подключён к проекту (нет зависимости PythonKit) — используется Unix-сокет shavd"
        #endif
    }

    /// Подключён ли PythonKit на этапе сборки.
    static var pythonKitAvailable: Bool {
        #if canImport(PythonKit)
        return true
        #else
        return false
        #endif
    }

    /// Пересоздать клиент сокета после изменения пути в настройках.
    func reloadSocket() {
        socket = SocketClient()
    }

    /// Проверка PythonKit (если модуль подключён): импорт общего Python-компонента.
    #if canImport(PythonKit)
    private func pythonProbe() -> String? {
        let sys = Python.import("sys")
        return sys.version as? String
    }
    #endif

    enum BridgeError: LocalizedError {
        case daemon(String)

        var errorDescription: String? {
            switch self {
            case .daemon(let m): return m
            }
        }
    }

    // MARK: Операции протокола shavd

    func ping() async throws -> PingResponse {
        try decode(PingResponse.self, try await socket.call(["cmd": "ping"], timeout: 3))
    }

    func stats() async throws -> DaemonStats {
        let r = try decode(StatsResponse.self, try await socket.call(["cmd": "stats"], timeout: 5))
        guard let s = r.stats else { throw BridgeError.daemon(r.error ?? "stats: пустой ответ демона") }
        return s
    }

    func events(limit: Int = 200) async throws -> [DaemonEvent] {
        let r = try decode(EventsResponse.self,
                           try await socket.call(["cmd": "events", "limit": limit], timeout: 10))
        if let e = r.error, !e.isEmpty { throw BridgeError.daemon(e) }
        return r.events ?? []
    }

    func history(sha256: String) async throws -> FileHistory {
        let r = try decode(HistoryResponse.self,
                           try await socket.call(["cmd": "history", "sha256": sha256], timeout: 10))
        if let e = r.error, !e.isEmpty { throw BridgeError.daemon(e) }
        guard let h = r.history else { throw BridgeError.daemon("history: пустой ответ демона") }
        return h
    }

    func scan(path: String, engine: String? = nil) async throws -> ScanResponse {
        var req: [String: Any] = ["cmd": "scan", "path": path]
        if let e = engine, !e.isEmpty { req["opts"] = ["engine": e] }
        let r = try decode(ScanResponse.self, try await socket.call(req, timeout: 600))
        if let err = r.error, !err.isEmpty { throw BridgeError.daemon(err) }
        return r
    }

    func taskSubmit(path: String, engine: String = "py") async throws -> TaskSubmitResponse {
        let r = try decode(TaskSubmitResponse.self,
                           try await socket.call(["cmd": "task_submit", "path": path, "engine": engine], timeout: 10))
        if let err = r.error, !err.isEmpty { throw BridgeError.daemon(err) }
        return r
    }

    func taskList() async throws -> [DaemonTask] {
        let r = try decode(TaskListResponse.self, try await socket.call(["cmd": "task_list"], timeout: 10))
        if let e = r.error, !e.isEmpty { throw BridgeError.daemon(e) }
        return r.tasks ?? []
    }

    func taskGet(id: String) async throws -> DaemonTask? {
        let r = try decode(TaskGetResponse.self, try await socket.call(["cmd": "task_get", "id": id], timeout: 10))
        if let e = r.error, !e.isEmpty { throw BridgeError.daemon(e) }
        return r.task
    }

    func taskCancel(id: String) async throws -> TaskSubmitResponse {
        let r = try decode(TaskSubmitResponse.self, try await socket.call(["cmd": "task_cancel", "id": id], timeout: 10))
        if let err = r.error, !err.isEmpty { throw BridgeError.daemon(err) }
        return r
    }

    func action(_ act: String, target: String) async throws -> ActionResponse {
        try decode(ActionResponse.self,
                   try await socket.call(["cmd": "action", "act": act, "id": target], timeout: 300))
    }

    func shutdown() async throws {
        _ = try await socket.call(["cmd": "shutdown"], timeout: 5)
    }

    func record(kind: String, payload: [String: Any]) async throws {
        _ = try await socket.call(["cmd": "record", "kind": kind, "payload": payload], timeout: 5)
    }

    // MARK: Декодирование

    private func decode<T: Decodable>(_ type: T.Type, _ dict: [String: Any]) throws -> T {
        let data = try JSONSerialization.data(withJSONObject: dict, options: [])
        return try JSONDecoder().decode(T.self, from: data)
    }
}
