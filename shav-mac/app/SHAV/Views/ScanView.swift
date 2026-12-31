import SwiftUI
import AppKit

/// Сканирование: выбор файла или каталога (поле пути + NSOpenPanel), движок,
/// профиль, эвристики, предел размера файла; запуск через выбранный канал
/// (PythonKit / сокет) и разбор находок с действиями «В карантин»/«Доверять».
struct ScanView: View {
    @EnvironmentObject var store: ShavStore
    @State private var path = ""
    @State private var engine = "py"
    @State private var profile = "deep"
    @State private var useHeuristics = true
    @State private var maxMBText = ""
    @State private var localError = ""

    private var rustAvailable: Bool {
        store.engines.first(where: { $0.id == "rs" })?.available ?? false
    }

    private var report: ScanReport? { store.scanResponse?.report }
    private var findings: [Finding] { report?.findingsList ?? [] }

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
        .task { if !store.enginesLoaded { await store.loadEngines() } }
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
                Button("Каталог…") { choose(openFiles: false, openDirs: true) }
            }

            HStack(spacing: 12) {
                Text("Движок:").font(.callout)
                Picker("", selection: $engine) {
                    Text("Python · py").tag("py")
                    Text(rustAvailable ? "Rust · rs" : "Rust · rs (не собрано)").tag("rs")
                }
                .labelsHidden().frame(width: 200)
                Spacer()
                Text("Профиль:").font(.callout)
                Picker("", selection: $profile) {
                    Text("deep — всё (хэши, сигнатуры, эвристики)").tag("deep")
                    Text("fast — хэши и имена").tag("fast")
                }
                .labelsHidden().frame(width: 270)
            }

            HStack(spacing: 12) {
                Toggle("Эвристики", isOn: $useHeuristics)
                    .toggleStyle(SwitchToggleStyle())
                Text("Макс. размер файла, МБ:").font(.callout)
                TextField("из конфига", text: $maxMBText)
                    .textFieldStyle(RoundedBorderTextFieldStyle())
                    .frame(width: 90)
                Spacer()
                Button(store.scanRunning ? "Сканирую…" : "Сканировать") { run() }
                    .disabled(store.scanRunning)
                if store.scanRunning { ProgressView().controlSize(.small) }
            }
            Text("Эвристики выключены — передаётся heur=none. Профиль fast отключает эвристики и архивы. Пустой предел размера — значение из shav.conf.")
                .font(.caption).foregroundColor(.secondary)
        }
        .padding(12)
        .background(Color.gray.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))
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
            localError = ""
        }
    }

    private func run() {
        localError = ""
        let p = path.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !p.isEmpty else { localError = "Укажите файл или каталог"; return }
        var isDir: ObjCBool = false
        guard FileManager.default.fileExists(atPath: p, isDirectory: &isDir) else {
            localError = "Путь не найден: \(p)"
            return
        }
        if engine == "rs" && !rustAvailable {
            localError = "Движок Rust не собран (bin/shav-scan) — выберите Python · py"
            return
        }
        var maxMB: Int?
        let mt = maxMBText.trimmingCharacters(in: .whitespacesAndNewlines)
        if !mt.isEmpty {
            guard let v = Int(mt), v > 0 else {
                localError = "Макс. размер: нужно целое число > 0"
                return
            }
            maxMB = v
        }
        Task {
            await store.runScan(path: p, engine: engine, profile: profile,
                                heuristics: useHeuristics ? nil : "none", maxMB: maxMB)
        }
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
            if store.scanRunning {
                HStack(spacing: 8) {
                    ProgressView().controlSize(.small)
                    Text("Проверяем \(store.lastScanPath)…").font(.callout).foregroundColor(.secondary)
                }
            } else if let resp = store.scanResponse, let rep = resp.report {
                summary(rep, resp: resp)
                if findings.isEmpty {
                    Text(rep.threatsCount == 0
                         ? "Находок нет — проверенные файлы чистые."
                         : "Получено находок: \(rep.threatsCount)")
                        .font(.callout).foregroundColor(.secondary)
                } else {
                    ForEach(findings) { f in findingRow(f) }
                }
            } else {
                Text("Проверка ещё не запущена — укажите путь и нажмите «Сканировать».")
                    .font(.callout).foregroundColor(.secondary)
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.gray.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))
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
                Text("путь: \(store.lastScanPath)").font(.caption).foregroundColor(.secondary)
                    .textSelection(.enabled)
            }
        }
    }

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
                if exists {
                    Button("В карантин") {
                        Task { await store.performAction("quarantine", target: fpath) }
                    }
                    .controlSize(.small)
                    .disabled(store.actionBusy)
                    Button("Показать в Finder") {
                        NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: fpath)])
                    }
                    .controlSize(.small)
                }
                if isSha {
                    Button("Доверять") {
                        Task { await store.performAction("trust", target: detail) }
                    }
                    .controlSize(.small)
                    .disabled(store.actionBusy)
                }
            }
        }
        .padding(8)
        .background(Color.gray.opacity(0.05), in: RoundedRectangle(cornerRadius: 8))
    }
}
