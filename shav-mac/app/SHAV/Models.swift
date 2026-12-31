import Foundation

// MARK: - Универсальное значение JSON

/// Значение JSON для полей с плавающей формой: `id` в ответах бывает числом
/// и строкой, полезная нагрузка событий различается по виду (`ev`).
enum JSONValue: Decodable {
    case string(String)
    case number(Double)
    case bool(Bool)
    case object([String: JSONValue])
    case array([JSONValue])
    case null

    init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if c.decodeNil() { self = .null; return }
        if let b = try? c.decode(Bool.self) { self = .bool(b); return }
        if let n = try? c.decode(Double.self) { self = .number(n); return }
        if let s = try? c.decode(String.self) { self = .string(s); return }
        if let a = try? c.decode([JSONValue].self) { self = .array(a); return }
        if let o = try? c.decode([String: JSONValue].self) { self = .object(o); return }
        throw DecodingError.dataCorruptedError(in: c, debugDescription: "неизвестное значение JSON")
    }

    var stringValue: String? {
        switch self {
        case .string(let s): return s
        case .number(let n):
            if n == n.rounded() && abs(n) < 1e15 { return String(Int(n)) }
            return String(n)
        case .bool(let b): return b ? "true" : "false"
        case .null, .object, .array: return nil
        }
    }

    var intValue: Int? {
        switch self {
        case .number(let n): return Int(n)
        case .string(let s): return Int(s)
        case .bool(let b): return b ? 1 : 0
        default: return nil
        }
    }

    var text: String {
        switch self {
        case .string(let s): return s
        case .number(let n):
            return n == n.rounded() && abs(n) < 1e15 ? String(Int(n)) : String(n)
        case .bool(let b): return b ? "да" : "нет"
        case .null: return "—"
        case .array(let a): return a.map { $0.text }.joined(separator: ", ")
        case .object(let o): return o.map { "\($0.key)=\($0.value.text)" }.joined(separator: ", ")
        }
    }
}

// MARK: - Демон shavd

struct PingResponse: Decodable {
    let ok: Bool?
    let version: String?
    let proto: Int?
    let caps: [String]?
    let pid: Int?
    let started: Double?
    let error: String?
}

struct DaemonStats: Decodable {
    let verdicts: Int
    let events: Int
    let files: Int
    let threats: Int
    let uptime_s: Int
}

struct StatsResponse: Decodable {
    let ok: Bool?
    let stats: DaemonStats?
    let error: String?
}

struct DaemonEvent: Decodable, Identifiable {
    let ev: String?
    let ts: Double?
    let id: Int?
    let sha256: String?
    let path: String?
    let engine: String?
    let verdict: String?
    let score: Int?
    let act: String?
    let target: String?
    let task_id: String?
    let error: String?
    let db_revision: String?
    let report: ScanReport?

    var kind: String { ev ?? "событие" }
}

struct EventsResponse: Decodable {
    let ok: Bool?
    let events: [DaemonEvent]?
    let error: String?
}

struct VerdictRecord: Decodable, Identifiable {
    let ts: Double?
    let path: String?
    let engine: String?
    let verdict: String?
    let score: Int?
    let signatures: [String]?

    var id: String { "\(ts ?? 0)|\(engine ?? "")|\(verdict ?? "")|\(path ?? "")" }
}

struct FileHistory: Decodable {
    let sha256: String?
    let verdicts: [VerdictRecord]?
    let first_seen: Double?
    let last_seen: Double?
    let changes: Int?
    let trust: String?
    let id_kind: String?
    let error: String?
}

struct HistoryResponse: Decodable {
    let ok: Bool?
    let history: FileHistory?
    let error: String?
}

// MARK: - Отчёт скана (CLI JSON и контракт shav-result/1)

/// Число ошибок: в CLI JSON это число, в shav-result/1 — массив ошибок.
struct ErrorCount: Decodable {
    let count: Int
    init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if let n = try? c.decode(Int.self) { count = n }
        else if let a = try? c.decode([JSONValue].self) { count = a.count }
        else { count = 0 }
    }
}

struct ScanStats: Decodable {
    let scanned: Int?
    let skipped: Int?
    let threats: Int?
    let gaps: Int?
    let seconds: Double?
    let cache_hits: Int?
    let cache_misses: Int?
}

struct Finding: Decodable, Identifiable {
    let rule_id: String?
    let path: String?
    let name: String?
    let severity: String?
    let type: String?
    let detail: String?
    let group: String?

    var id: String { "\(rule_id ?? name ?? "")|\(path ?? "")|\(detail ?? "")" }

    /// Вес серьёзности для фильтра порога на странице «Анатомия».
    var weight: Double {
        switch (severity ?? "").lowercased() {
        case "critical": return 1.0
        case "high": return 0.75
        case "medium": return 0.5
        case "low": return 0.25
        default: return 0.1
        }
    }
}

struct ScanReport: Decodable {
    let tool: String?
    let version: String?
    let core: String?
    let status: String?
    let rc: Int?
    let ok: Bool?
    let paths: [String]?
    let scanned: Int?
    let skipped: Int?
    let threats: Int?
    let quarantined: Int?
    let seconds: Double?
    let stats: ScanStats?
    let errors: ErrorCount?
    let findings: [Finding]?
    let engine: JSONValue?
    let db: JSONValue?

    var scannedCount: Int { stats?.scanned ?? scanned ?? 0 }
    var threatsCount: Int { stats?.threats ?? threats ?? 0 }
    var skippedCount: Int { stats?.skipped ?? skipped ?? 0 }
    var secondsValue: Double { stats?.seconds ?? seconds ?? 0 }
    var errorCount: Int { errors?.count ?? 0 }
    var findingsList: [Finding] { findings ?? [] }
}

struct ScanResponse: Decodable {
    let ok: Bool?
    let report: ScanReport?
    let engine: String?
    let db_revision: String?
    let error: String?
}

// MARK: - Задачи и действия

struct DaemonTask: Decodable, Identifiable {
    let id: String?
    let path: String?
    let engine: String?
    let status: String?
    let ts: Double?
    let has_report: Bool?
    let report: ScanReport?
    let error: String?
}

struct TaskListResponse: Decodable {
    let ok: Bool?
    let tasks: [DaemonTask]?
    let error: String?
}

struct TaskGetResponse: Decodable {
    let ok: Bool?
    let task: DaemonTask?
    let error: String?
}

struct TaskSubmitResponse: Decodable {
    let ok: Bool?
    let task_id: String?
    let status: String?
    let error: String?
}

struct ActionResponse: Decodable {
    let ok: Bool?
    let act: String?
    let restored: Bool?
    let moved: Bool?
    let rc: Int?
    let trust: String?
    let error: String?
}

// MARK: - Каталог плагинов и движков

/// Запись каталога плагинов (те же поля, что `shav plugin list --json`, API 2,
/// плюс путь к файлу — каталог читается напрямую из каталогов плагинов).
struct PluginInfo: Decodable, Identifiable {
    let id: String
    let name: String?
    let version: String?
    let api: Int?
    let enabled: Bool?
    let source: String?
    let tags: String?
    let description: String?
    let path: String?
}

struct PluginCatalogResponse: Decodable {
    let tool: String?
    let version: String?
    let api: Int?
    let plugins: [PluginInfo]?
    let total: Int?
    let enabled: Int?
}

/// Запись каталога движков (py / rs / cpp).
struct EngineEntry: Identifiable, Hashable {
    let id: String
    let title: String
    let detail: String
    let available: Bool
}

/// Строка диагностики плагинов (аналог `shav plugin doctor`).
struct DoctorLine: Identifiable {
    let id = UUID()
    let level: String   // "ok" | "warn" | "error"
    let text: String
}

/// Результат самопроверки одного движка (`shav <ядро> selftest`).
struct EngineCheckLine: Identifiable {
    let id = UUID()
    let title: String
    let ok: Bool
    let detail: String
}
