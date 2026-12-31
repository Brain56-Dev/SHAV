import SwiftUI
import AppKit

/// Пресет экспорта отчёта (G15-01): «личный архив» хранит полные пути,
/// «сводка для передачи» по умолчанию скрывает полные пути.
enum ExportPreset: String, CaseIterable, Identifiable {
    case archive, share
    var id: String { rawValue }
    var title: String {
        switch self {
        case .archive: return "Личный архив (полные пути)"
        case .share: return "Сводка для передачи (пути скрыты)"
        }
    }
}

/// Формат экспорта отчёта (G15-04, G15-05, JSON).
enum ExportFormat: String, CaseIterable, Identifiable {
    case html, json, csv
    var id: String { rawValue }
    var title: String {
        switch self {
        case .html: return "HTML (самодостаточный)"
        case .json: return "JSON (shav-export/1)"
        case .csv: return "CSV (с заголовком схемы)"
        }
    }
}

/// Формирование экспорта отчёта проверки без сетевых ссылок и динамических
/// ресурсов. ID экспорта (G15-07) — детерминированный хэш запуска без путей:
/// повторный экспорт того же запуска даёт тот же ID.
enum ScanExport {
    static let schema = "shav-export/1"

    struct Input {
        let target: String
        let engine: String?
        let dbRevision: String?
        let report: ScanReport
        let preset: ExportPreset
        let exportedAt: Date
    }

    /// FNV-1a 64: детерминированный хэш строки (не криптография, только ID).
    static func fnv1a(_ s: String) -> String {
        var h: UInt64 = 0xcbf29ce484222325
        for b in s.utf8 {
            h ^= UInt64(b)
            h = h &* 0x100000001b3
        }
        return String(format: "%016llx", h)
    }

    /// ID запуска для экспорта: только версия формата и поля отчёта, без путей.
    static func exportID(engine: String?, dbRev: String?, rep: ScanReport) -> String {
        let basis = [engine ?? "", dbRev ?? "", rep.status ?? "",
                     String(rep.scannedCount), String(rep.threatsCount),
                     String(rep.skippedCount), String(rep.errorCount),
                     String(format: "%.3f", rep.secondsValue)].joined(separator: "|")
        return schema + "#" + fnv1a(basis)
    }

    /// Безопасное поле CSV: защита от формул электронных таблиц (ячейка,
    /// начинающаяся с = + - @ или таба/CR, получает апостроф) и RFC 4180.
    static func csvField(_ raw: String) -> String {
        var v = raw
        if let f = v.first, "=+-@\t\r".contains(f) { v = "'" + v }
        if v.contains(",") || v.contains("\"") || v.contains("\n") || v.contains("\r") {
            v = "\"" + v.replacingOccurrences(of: "\"", with: "\"\"") + "\""
        }
        return v
    }

    static func esc(_ s: String) -> String {
        s.replacingOccurrences(of: "&", with: "&amp;")
            .replacingOccurrences(of: "<", with: "&lt;")
            .replacingOccurrences(of: ">", with: "&gt;")
            .replacingOccurrences(of: "\"", with: "&quot;")
    }

    static func iso(_ d: Date) -> String {
        let f = ISO8601DateFormatter()
        f.timeZone = TimeZone.current
        return f.string(from: d)
    }

    // MARK: JSON

    static func json(_ x: Input) -> String {
        let rep = x.report
        let redact = x.preset == .share
        let id = exportID(engine: x.engine, dbRev: x.dbRevision, rep: rep)
        var items: [[String: Any]] = []
        for f in rep.findingsList {
            items.append([
                "rule_id": f.rule_id ?? "",
                "severity": f.severity ?? "",
                "name": f.name ?? "",
                "type": f.type ?? "",
                "group": f.group ?? "",
                "detail": f.detail ?? "",
                "path": redact ? "<скрыто>" : (f.path ?? "")
            ])
        }
        let reportObj: [String: Any] = [
            "status": rep.status ?? "",
            "scanned": rep.scannedCount,
            "threats": rep.threatsCount,
            "skipped": rep.skippedCount,
            "errors": rep.errorCount,
            "seconds": rep.secondsValue
        ]
        let doc: [String: Any] = [
            "schema": schema,
            "export_id": id,
            "exported_at": iso(x.exportedAt),
            "timezone": TimeZone.current.identifier,
            "preset": x.preset.rawValue,
            "paths_hidden": redact,
            "target": redact ? "<скрыто>" : x.target,
            "engine": x.engine ?? "",
            "db_revision": x.dbRevision ?? "",
            "report": reportObj,
            "findings": items
        ]
        let data = (try? JSONSerialization.data(withJSONObject: doc,
                                                options: [.prettyPrinted, .sortedKeys])) ?? Data()
        return String(data: data, encoding: .utf8) ?? "{}"
    }

    // MARK: CSV

    static func csv(_ x: Input) -> String {
        let rep = x.report
        let redact = x.preset == .share
        let id: String = exportID(engine: x.engine, dbRev: x.dbRevision, rep: rep)
        let stamp: String = iso(x.exportedAt)
        let headerArr: [String] = ["schema", "export_id", "exported_at", "target", "engine", "db_revision",
                                   "status", "scanned", "threats", "skipped", "errors", "seconds",
                                   "rule_id", "severity", "name", "type", "group", "detail", "path"]
        var lines: [String] = [headerArr.joined(separator: ",")]
        let targetStr: String = redact ? "<скрыто>" : x.target
        let engStr: String = x.engine ?? ""
        let dbStr: String = x.dbRevision ?? ""
        let statusStr: String = rep.status ?? ""
        let scannedStr: String = String(rep.scannedCount)
        let threatsStr: String = String(rep.threatsCount)
        let skippedStr: String = String(rep.skippedCount)
        let errStr: String = String(rep.errorCount)
        let secStr: String = String(format: "%.3f", rep.secondsValue)
        let base: [String] = [schema, id, stamp, targetStr, engStr, dbStr, statusStr,
                              scannedStr, threatsStr, skippedStr, errStr, secStr]
        let list = rep.findingsList
        if list.isEmpty {
            let emptyTail: [String] = ["", "", "", "", "", "", ""]
            let row: [String] = base + emptyTail
            lines.append(row.map(csvField).joined(separator: ","))
        } else {
            for f in list {
                var tail: [String] = []
                tail.append(f.rule_id ?? "")
                tail.append(f.severity ?? "")
                tail.append(f.name ?? "")
                tail.append(f.type ?? "")
                tail.append(f.group ?? "")
                tail.append(f.detail ?? "")
                tail.append(redact ? "<скрыто>" : (f.path ?? ""))
                let row: [String] = base + tail
                lines.append(row.map(csvField).joined(separator: ","))
            }
        }
        return lines.joined(separator: "\n") + "\n"
    }

    // MARK: HTML

    static func html(_ x: Input) -> String {
        let rep = x.report
        let redact = x.preset == .share
        let id = exportID(engine: x.engine, dbRev: x.dbRevision, rep: rep)
        var bodyRows = ""
        for f in rep.findingsList {
            bodyRows += "<tr><td>\(esc(f.severity ?? ""))</td><td>\(esc(f.name ?? ""))</td>"
                + "<td>\(esc(f.rule_id ?? ""))</td><td>\(esc(f.type ?? ""))</td>"
                + "<td>\(esc(f.group ?? ""))</td><td>\(esc(f.detail ?? ""))</td>"
                + "<td>\(esc(redact ? "<скрыто>" : (f.path ?? "")))</td></tr>"
        }
        if bodyRows.isEmpty {
            bodyRows = "<tr><td colspan=\"7\">Находок нет</td></tr>"
        }
        let target = redact ? "<скрыто>" : x.target
        return """
        <!DOCTYPE html>
        <html lang="ru">
        <head>
        <meta charset="utf-8">
        <title>SHAV · отчёт \(esc(id))</title>
        <style>
        body { font-family: -apple-system, Helvetica, Arial, sans-serif; margin: 24px; color: #1d1d1f; }
        h1 { font-size: 20px; margin: 0 0 4px 0; }
        h2 { font-size: 15px; margin: 20px 0 6px 0; }
        .sub { color: #666; font-size: 12px; }
        table { border-collapse: collapse; width: 100%; font-size: 12px; }
        th, td { border: 1px solid #d0d0d0; padding: 4px 6px; text-align: left; vertical-align: top; }
        th { background: #f2f2f2; }
        .kv th { width: 180px; }
        .warn { color: #a00; }
        </style>
        </head>
        <body>
        <h1>Отчёт проверки SHAV</h1>
        <div class="sub">ID экспорта: \(esc(id)) · схема: \(esc(schema)) · пресет: \(esc(x.preset.rawValue)) · часовой пояс: \(esc(TimeZone.current.identifier))</div>
        <h2>Сводка</h2>
        <table class="kv">
        <tr><th>Цель</th><td>\(esc(target))</td></tr>
        <tr><th>Движок</th><td>\(esc(x.engine ?? "—"))</td></tr>
        <tr><th>Ревизия базы</th><td>\(esc(x.dbRevision ?? "—"))</td></tr>
        <tr><th>Статус</th><td>\(esc(rep.status ?? "—"))</td></tr>
        <tr><th>Проверено</th><td>\(rep.scannedCount)</td></tr>
        <tr><th>Угроз</th><td>\(rep.threatsCount)</td></tr>
        <tr><th>Пропущено</th><td>\(rep.skippedCount)</td></tr>
        <tr><th>Ошибок</th><td>\(rep.errorCount)</td></tr>
        <tr><th>Секунд</th><td>\(String(format: "%.3f", rep.secondsValue))</td></tr>
        <tr><th>Дата экспорта</th><td>\(esc(iso(x.exportedAt)))</td></tr>
        </table>
        <h2>Находки</h2>
        <table>
        <tr><th>Серьёзность</th><th>Имя</th><th>Правило</th><th>Тип</th><th>Группа</th><th>Деталь</th><th>Путь</th></tr>
        \(bodyRows)
        </table>
        <p class="sub">Самодостаточный отчёт: без сетевых ссылок и динамических ресурсов. Заметка к смене в отчёт не входит.</p>
        </body>
        </html>
        """
    }
}

/// Сканирование: выбор файла или каталога (поле пути + NSOpenPanel), движок,
/// профиль, эвристики, предел размера файла; мультивыбор файлов (G02-02),
/// запуск через выбранный канал (PythonKit / сокет), разбор находок с
/// действиями «В карантин»/«Доверять» и экспорт отчёта (G15).
struct ScanView: View {
    @EnvironmentObject var store: ShavStore
    @State private var path = ""
    @State private var engine = "py"
    @State private var profile = "deep"
    @State private var useHeuristics = true
    @State private var maxMBText = ""
    @State private var localError = ""

    // G02-02 · несколько выбранных файлов
    @State private var extraFiles: [String] = []
    @State private var batchStatuses: [String: String] = [:]
    @State private var batchRunning = false
    @State private var batchProgress = ""

    // G15 · экспорт отчёта
    @State private var exportPreset: ExportPreset = .archive
    @State private var exportFormat: ExportFormat = .html
    @State private var exportNotice = ""
    @State private var exportError = ""
    @State private var exportPath = ""

    // G01-03 · избранные каталоги
    @AppStorage("shav.favoritePaths") private var favoritesJSON = "[]"
    @State private var favoriteNotice = ""

    private var rustAvailable: Bool {
        store.engines.first(where: { $0.id == "rs" })?.available ?? false
    }

    private var report: ScanReport? { store.scanResponse?.report }
    private var findings: [Finding] { report?.findingsList ?? [] }
    private var busy: Bool { store.scanRunning || batchRunning }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                Text("Сканирование").font(.title2.weight(.semibold))
                Text("Проверьте файл или каталог: движок, профиль, эвристики и предел размера; результаты — ниже.")
                    .font(.callout).foregroundColor(.secondary)
                optionsCard
                if !localError.isEmpty {
                    NoticeBar(text: localError, color: .orange)
                }
                resultCard
            }
            .padding(20)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .navigationTitle("Сканирование")
        .task {
            if !store.enginesLoaded { await store.loadEngines() }
            consumePendingPath()
        }
        .onAppear { consumePendingPath() }
    }

    private func consumePendingPath() {
        if let p = store.pendingScanPath, !p.isEmpty {
            path = p
            extraFiles = []
            batchStatuses = [:]
            store.pendingScanPath = nil
        }
    }

    // MARK: Параметры проверки

    private var optionsCard: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("Параметры проверки").font(.headline)

            HStack(spacing: 8) {
                Text("Файл или каталог:").font(.callout)
                TextField("например, ~/Downloads или /путь/к/файлу", text: $path)
                    .textFieldStyle(RoundedBorderTextFieldStyle())
                Button("Файл…") { choose(openFiles: true, openDirs: false) }
                    .accessibilityLabel("Выбрать один файл для проверки")
                Button("Каталог…") { choose(openFiles: false, openDirs: true) }
                    .accessibilityLabel("Выбрать каталог для проверки")
            }

            HStack(spacing: 8) {
                Button("Файлы (несколько)…") { chooseManyFiles() }
                    .accessibilityLabel("Выбрать несколько файлов для отдельной проверки каждого")
                Button("В избранное") { addFavorite() }
                    .disabled(path.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                    .accessibilityLabel("Добавить текущий путь в избранные каталоги на Дашборде")
                Menu("Избранное") {
                    let favs = favorites
                    if favs.isEmpty {
                        Text("Пока пусто")
                    } else {
                        ForEach(favs, id: \.self) { f in
                            Button(f) { path = f; extraFiles = []; batchStatuses = [:] }
                        }
                    }
                }
                .accessibilityLabel("Выбрать путь из избранных каталогов")
                if !favoriteNotice.isEmpty {
                    Text(favoriteNotice).font(.caption).foregroundColor(.secondary)
                }
                Spacer()
            }

            if !extraFiles.isEmpty {
                VStack(alignment: .leading, spacing: 4) {
                    Text("Выбранные файлы проверяются по отдельности, без временного общего каталога: \(extraFiles.count)")
                        .font(.caption).foregroundColor(.secondary)
                    ForEach(extraFiles, id: \.self) { f in
                        HStack(spacing: 6) {
                            Text(f).font(.caption).lineLimit(1).textSelection(.enabled)
                            Spacer()
                            Button("Убрать") {
                                extraFiles.removeAll { $0 == f }
                                batchStatuses[f] = nil
                            }
                            .controlSize(.small)
                            .accessibilityLabel("Убрать файл из списка: \(f)")
                        }
                    }
                }
                .padding(8)
                .background(Color.gray.opacity(0.05), in: RoundedRectangle(cornerRadius: 8))
            }

            HStack(spacing: 12) {
                Text("Движок:").font(.callout)
                Picker("", selection: $engine) {
                    Text("Python · py").tag("py")
                    Text(rustAvailable ? "Rust · rs" : "Rust · rs (не собрано)").tag("rs")
                }
                .labelsHidden().frame(width: 200)
                .accessibilityLabel("Движок проверки")
                Spacer()
                Text("Профиль:").font(.callout)
                Picker("", selection: $profile) {
                    Text("deep — всё (хэши, сигнатуры, эвристики)").tag("deep")
                    Text("fast — хэши и имена").tag("fast")
                }
                .labelsHidden().frame(width: 270)
                .accessibilityLabel("Профиль проверки")
            }

            HStack(spacing: 12) {
                Toggle("Эвристики", isOn: $useHeuristics)
                    .toggleStyle(SwitchToggleStyle())
                Text("Макс. размер файла, МБ:").font(.callout)
                TextField("из конфига", text: $maxMBText)
                    .textFieldStyle(RoundedBorderTextFieldStyle())
                    .frame(width: 90)
                Spacer()
                Button(busy ? "Сканирую…" : "Сканировать") { run() }
                    .disabled(busy)
                    .accessibilityLabel(extraFiles.isEmpty
                                        ? "Запустить проверку указанного пути"
                                        : "Запустить проверку выбранных файлов по отдельности")
                if busy { ProgressView().controlSize(.small) }
            }
            Text("Эвристики выключены — передаётся heur=none. Профиль fast отключает эвристики и архивы. Пустой предел размера — значение из shav.conf.")
                .font(.caption).foregroundColor(.secondary)
        }
        .padding(12)
        .background(Color.gray.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))
    }

    private var favorites: [String] {
        guard let data = favoritesJSON.data(using: .utf8),
              let arr = try? JSONDecoder().decode([String].self, from: data) else { return [] }
        return arr
    }

    private func addFavorite() {
        let p = path.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !p.isEmpty else { return }
        var list = favorites
        if list.contains(p) {
            favoriteNotice = "уже в избранном: \(p)"
            return
        }
        list.append(p)
        if let data = try? JSONEncoder().encode(list),
           let text = String(data: data, encoding: .utf8) {
            favoritesJSON = text
            favoriteNotice = "в избранном: \(p)"
        }
    }

    private func choose(openFiles: Bool, openDirs: Bool) {
        let panel = NSOpenPanel()
        panel.canChooseFiles = openFiles
        panel.canChooseDirectories = openDirs
        panel.allowsMultipleSelection = false
        panel.canCreateDirectories = false
        panel.title = openDirs ? "Выберите каталог для проверки" : "Выберите файл для проверки"
        panel.prompt = openDirs ? "Выбрать каталог" : "Выбрать файл"
        if panel.runModal() == .OK, let url = panel.url {
            path = url.path
            extraFiles = []
            batchStatuses = [:]
            favoriteNotice = ""
            localError = ""
        }
    }

    private func chooseManyFiles() {
        let panel = NSOpenPanel()
        panel.canChooseFiles = true
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = true
        panel.canCreateDirectories = false
        panel.title = "Выберите файлы для отдельной проверки"
        panel.prompt = "Выбрать файлы"
        if panel.runModal() == .OK {
            extraFiles = panel.urls.map { $0.path }
            batchStatuses = [:]
            favoriteNotice = ""
            localError = ""
        }
    }

    private func validateCommon() -> (ok: Bool, maxMB: Int?) {
        if engine == "rs" && !rustAvailable {
            localError = "Движок Rust не собран (bin/shav-scan) — выберите Python · py"
            return (false, nil)
        }
        let mt = maxMBText.trimmingCharacters(in: .whitespacesAndNewlines)
        if !mt.isEmpty {
            guard let v = Int(mt), v > 0 else {
                localError = "Макс. размер: нужно целое число > 0"
                return (false, nil)
            }
            return (true, v)
        }
        return (true, nil)
    }

    private func run() {
        localError = ""
        let check = validateCommon()
        guard check.ok else { return }
        if extraFiles.isEmpty {
            let p = path.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !p.isEmpty else { localError = "Укажите файл или каталог"; return }
            var isDir: ObjCBool = false
            guard FileManager.default.fileExists(atPath: p, isDirectory: &isDir) else {
                localError = "Путь не найден: \(p)"
                return
            }
            Task {
                await store.runScan(path: p, engine: engine, profile: profile,
                                    heuristics: useHeuristics ? nil : "none", maxMB: check.maxMB)
            }
        } else {
            runBatch(maxMB: check.maxMB)
        }
    }

    /// G02-02: выбранные файлы проверяются по одному и получают отдельный статус.
    private func runBatch(maxMB: Int?) {
        let files = extraFiles
        let eng = engine
        let prof = profile
        let heur = useHeuristics ? nil : "none"
        batchStatuses = [:]
        batchRunning = true
        batchProgress = ""
        Task {
            for (i, f) in files.enumerated() {
                await store.onMain { batchProgress = "\(i + 1)/\(files.count): \(f)" }
                await store.runScan(path: f, engine: eng, profile: prof, heuristics: heur, maxMB: maxMB)
                let st = statusText()
                await store.onMain {
                    var copy = batchStatuses
                    copy[f] = st
                    batchStatuses = copy
                }
            }
            await store.onMain {
                batchRunning = false
                batchProgress = ""
            }
        }
    }

    private func statusText() -> String {
        if !store.scanError.isEmpty { return "ошибка: \(store.scanError)" }
        guard let rep = store.scanResponse?.report else { return "нет отчёта" }
        let st = (rep.status ?? "").lowercased()
        switch st {
        case "clean": return "чисто"
        case "findings": return "находки: \(rep.threatsCount)"
        case "partial": return "частично · находок: \(rep.threatsCount)"
        case "error": return "ошибка"
        default: return "\(st.isEmpty ? "результат" : st) · находок: \(rep.threatsCount)"
        }
    }

    private func statusColor(_ s: String) -> Color {
        if s.hasPrefix("чисто") { return .green }
        if s.contains("находки") || s.hasPrefix("ошибка") { return .red }
        if s.hasPrefix("частично") { return .orange }
        return .gray
    }

    private func copyToPasteboard(_ s: String) {
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(s, forType: .string)
    }

    // MARK: Результат проверки

    private var resultCard: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("Результат проверки").font(.headline)
            if !store.scanError.isEmpty {
                NoticeBar(text: store.scanError, color: .orange)
            }
            if !store.actionMessage.isEmpty {
                let ok = store.actionMessage.contains("выполнено")
                    || store.actionMessage.contains("восстановлен")
                    || store.actionMessage.contains("помечен")
                NoticeBar(text: store.actionMessage, color: ok ? .green : .orange)
            }
            if store.scanRunning || batchRunning {
                HStack(spacing: 8) {
                    ProgressView().controlSize(.small)
                    Text(batchRunning
                         ? "Проверяем \(batchProgress)…"
                         : "Проверяем \(store.lastScanPath)…")
                        .font(.callout).foregroundColor(.secondary)
                }
            } else if batchStatuses.isEmpty && store.scanResponse == nil {
                Text("Проверка ещё не запущена — укажите путь и нажмите «Сканировать».")
                    .font(.callout).foregroundColor(.secondary)
            } else {
                if !batchStatuses.isEmpty { batchTable }
                if let resp = store.scanResponse, let rep = resp.report {
                    summary(rep, resp: resp)
                    if findings.isEmpty {
                        Text(rep.threatsCount == 0
                             ? "Находок нет — проверенные файлы чистые."
                             : "Получено находок: \(rep.threatsCount)")
                            .font(.callout).foregroundColor(.secondary)
                    } else {
                        ForEach(findings) { f in findingRow(f) }
                    }
                    Divider()
                    exportSection(rep: rep, resp: resp)
                }
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.gray.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))
    }

    private var batchTable: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text("Результаты по выбранным файлам").font(.headline)
            ForEach(extraFiles, id: \.self) { f in
                HStack(alignment: .top, spacing: 8) {
                    Text(f).font(.caption).textSelection(.enabled)
                    Spacer()
                    let st = batchStatuses[f] ?? "не проверялся"
                    TagBadge(text: st, color: statusColor(st))
                    Button("Копировать путь") { copyToPasteboard(f) }
                        .controlSize(.small)
                        .accessibilityLabel("Копировать полный путь файла: \(f)")
                }
            }
        }
    }

    private func summary(_ rep: ScanReport, resp: ScanResponse) -> some View {
        let st = (rep.status ?? "").lowercased()
        var label = st.isEmpty ? "результат" : st
        var color: Color = .gray
        switch st {
        case "clean": label = "чисто"; color = .green
        case "findings": label = "находки"; color = .red
        case "partial": label = "частично"; color = .orange
        case "error": label = "ошибка"; color = .red
        default: break
        }
        return VStack(alignment: .leading, spacing: 4) {
            HStack(spacing: 8) {
                TagBadge(text: label, color: color)
                Text("проверено \(rep.scannedCount) · угроз \(rep.threatsCount) · пропущено \(rep.skippedCount) · ошибок \(rep.errorCount) · \(Fmt.seconds(rep.secondsValue))")
                    .font(.callout)
            }
            Text("движок: \(resp.engine ?? "—")\(rep.engine.map { " (\($0.text))" } ?? "") · база: \(resp.db_revision ?? "—")")
                .font(.caption).foregroundColor(.secondary)
            if !store.lastScanPath.isEmpty {
                HStack(spacing: 8) {
                    Text("путь: \(store.lastScanPath)").font(.caption).foregroundColor(.secondary)
                        .textSelection(.enabled)
                    Button("Копировать путь") { copyToPasteboard(store.lastScanPath) }
                        .controlSize(.small)
                        .keyboardShortcut(KeyboardShortcut("c", modifiers: [.command, .shift]))
                        .help("Копирует полное значение пути (⌘⇧C)")
                        .accessibilityLabel("Копировать полный путь проверки")
                }
            }
        }
    }

    // MARK: G15 · экспорт отчёта

    private func exportSection(rep: ScanReport, resp: ScanResponse) -> some View {
        let id = ScanExport.exportID(engine: resp.engine, dbRev: resp.db_revision, rep: rep)
        let rows = 1 + rep.findingsList.count
        let redact = exportPreset == .share
        return VStack(alignment: .leading, spacing: 8) {
            Text("Экспорт отчёта").font(.headline)
            HStack(spacing: 12) {
                Picker("Пресет:", selection: $exportPreset) {
                    ForEach(ExportPreset.allCases) { p in Text(p.title).tag(p) }
                }
                .frame(width: 340)
                .accessibilityLabel("Пресет экспорта отчёта")
                Picker("Формат:", selection: $exportFormat) {
                    ForEach(ExportFormat.allCases) { f in Text(f.title).tag(f) }
                }
                .frame(width: 220)
                .accessibilityLabel("Формат файла экспорта")
                Button("Экспортировать…") { exportReport(rep: rep, resp: resp) }
                    .disabled(busy)
                    .accessibilityLabel("Экспортировать отчёт проверки в выбранный формат")
            }
            .onChange(of: exportPreset) { _ in
                exportNotice = ""
                exportError = ""
            }
            .onChange(of: exportFormat) { _ in
                exportNotice = ""
                exportError = ""
            }
            Text("ID экспорта: \(id) · схема: shav-export/1 · пути: \(redact ? "скрыты (пресет «сводка для передачи»)" : "полные")")
                .font(.caption).foregroundColor(.secondary).textSelection(.enabled)
            Text("Предпросмотр выгрузки: строк \(rows) (шапка + находки) · поля: schema, export_id, exported_at, target, engine, db_revision, status, scanned, threats, skipped, errors, seconds, rule_id, severity, name, type, group, detail, path")
                .font(.caption).foregroundColor(.secondary)
            if !exportError.isEmpty {
                NoticeBar(text: exportError, color: .orange)
            }
            if !exportNotice.isEmpty {
                HStack(spacing: 8) {
                    Text(exportNotice).font(.caption).foregroundColor(.secondary).textSelection(.enabled)
                    if !exportPath.isEmpty {
                        Button("Показать в Finder") {
                            NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: exportPath)])
                        }
                        .controlSize(.small)
                        .accessibilityLabel("Показать сохранённый отчёт в Finder")
                        Button("Открыть") {
                            NSWorkspace.shared.open(URL(fileURLWithPath: exportPath))
                        }
                        .controlSize(.small)
                        .accessibilityLabel("Открыть сохранённый отчёт")
                    }
                }
            }
            Text("Заметка к смене в экспорт не входит. Повторный экспорт того же запуска даёт тот же ID. Отмена в диалоге сохранения файл не создаёт.")
                .font(.caption).foregroundColor(.secondary)
        }
    }

    private func exportReport(rep: ScanReport, resp: ScanResponse) {
        exportError = ""
        exportNotice = ""
        exportPath = ""
        let input = ScanExport.Input(target: store.lastScanPath,
                                     engine: resp.engine,
                                     dbRevision: resp.db_revision,
                                     report: rep,
                                     preset: exportPreset,
                                     exportedAt: Date())
        let text: String
        switch exportFormat {
        case .json: text = ScanExport.json(input)
        case .csv: text = ScanExport.csv(input)
        case .html: text = ScanExport.html(input)
        }
        let id = ScanExport.exportID(engine: resp.engine, dbRev: resp.db_revision, rep: rep)
            .replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: "#", with: "-")
        let panel = NSSavePanel()
        panel.title = "Сохранить отчёт проверки"
        panel.nameFieldStringValue = "shav-report-\(id).\(exportFormat.rawValue)"
        panel.allowedFileTypes = [exportFormat.rawValue]
        if panel.runModal() == .OK, let url = panel.url {
            do {
                try text.write(to: url, atomically: true, encoding: .utf8)
                exportPath = url.path
                exportNotice = "Сохранено: \(url.path) (\(text.utf8.count) байт)"
            } catch {
                exportError = "Не записано: \(error.localizedDescription)"
            }
        }
    }

    // MARK: Находки

    private func findingRow(_ f: Finding) -> some View {
        let fpath = f.path ?? ""
        let exists = !fpath.isEmpty && FileManager.default.fileExists(atPath: fpath)
        let detail = f.detail ?? ""
        let isSha = detail.count == 64 && detail.allSatisfy { $0.isHexDigit }
        return HStack(alignment: .top, spacing: 8) {
            TagBadge(text: f.severity ?? "—", color: severityColor(f.severity))
            VStack(alignment: .leading, spacing: 2) {
                Text(f.name ?? "—").font(.callout.weight(.medium))
                Text(fpath).font(.caption).foregroundColor(.secondary).textSelection(.enabled)
                Text("тип: \(f.type ?? "—") · группа: \(f.group ?? "—") · правило: \(f.rule_id ?? "—")")
                    .font(.caption).foregroundColor(.secondary)
                if !detail.isEmpty, !isSha {
                    Text("деталь: \(detail)").font(.caption).foregroundColor(.secondary)
                        .textSelection(.enabled)
                }
            }
            Spacer(minLength: 8)
            VStack(alignment: .trailing, spacing: 4) {
                if !fpath.isEmpty {
                    Button("Копировать путь") { copyToPasteboard(fpath) }
                        .controlSize(.small)
                        .accessibilityLabel("Копировать полный путь находки: \(fpath)")
                }
                if isSha {
                    Button("Копировать sha256") { copyToPasteboard(detail) }
                        .controlSize(.small)
                        .accessibilityLabel("Копировать полный sha256 находки")
                }
                if exists {
                    Button("В карантин") {
                        Task { await store.performAction("quarantine", target: fpath) }
                    }
                    .controlSize(.small)
                    .disabled(store.actionBusy)
                    .accessibilityLabel("Переместить находку в карантин: \(fpath)")
                    Button("Показать в Finder") {
                        NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: fpath)])
                    }
                    .controlSize(.small)
                    .accessibilityLabel("Показать находку в Finder: \(fpath)")
                }
                if isSha {
                    Button("Доверять") {
                        Task { await store.performAction("trust", target: detail) }
                    }
                    .controlSize(.small)
                    .disabled(store.actionBusy)
                    .accessibilityLabel("Пометить sha256 доверенным")
                }
            }
        }
        .padding(8)
        .background(Color.gray.opacity(0.05), in: RoundedRectangle(cornerRadius: 8))
    }
}
