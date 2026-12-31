import SwiftUI
import AppKit

/// Настройки (в том числе через ⌘, из окна Settings): канал данных,
/// источник значений (G17-01) и экспорт настроек без секретов (G17-04).
struct SettingsView: View {
    @EnvironmentObject var store: ShavStore
    @State private var socketField: String = ""
    @State private var notifStatus: String = ""
    @State private var applied: String = ""
    @State private var exportNotice: String = ""
    @State private var exportError: String = ""

    var body: some View {
        Form {
            Section(header: Text("Канал данных")) {
                Text("Канал: \(store.channel.rawValue)")
                Text(store.channelNote)
                    .font(.caption).foregroundColor(.secondary)
                TextField("Путь сокета shavd", text: $socketField)
                HStack {
                    Button("Применить путь") {
                        Task {
                            await store.applySocketPath(socketField)
                            applied = "путь: \(store.socketPath)"
                        }
                    }
                    Button("Проверить связь") { Task { await store.refresh() } }
                }
                Text(store.daemonOnline
                     ? (store.channel == .pythonKit
                        ? "PythonKit отвечает · v\(store.daemonVersion) · pid \(store.daemonPid)"
                        : "Демон отвечает · v\(store.daemonVersion) · pid \(store.daemonPid)")
                     : "Бэкенд недоступен: \(store.errorText)")
                    .font(.caption)
                    .foregroundColor(store.daemonOnline ? .green : .orange)
                if !applied.isEmpty {
                    Text(applied).font(.caption).foregroundColor(.secondary)
                }
            }
            Section(header: Text("Источник значений")) {
                KVRow(key: "путь сокета", value: socketSource)
                KVRow(key: "shav.conf", value: confSource)
                KVRow(key: "движок по умолчанию", value: engineSource)
                Text("Если значения расходятся, побеждает указанный источник; строка выше показывает, что действует сейчас.")
                    .font(.caption).foregroundColor(.secondary)
            }
            Section(header: Text("Уведомления")) {
                Text("PythonKit: \(ShavBridge.pythonKitAvailable ? "подключён (канал по умолчанию)" : "не подключён") · канал: \(store.channel.rawValue)")
                    .font(.caption).foregroundColor(.secondary)
                Button("Запросить разрешение на уведомления") {
                    Notifications.shared.requestAuthorization { granted in
                        notifStatus = granted ? "разрешено" : "запрещено (основное окно продолжает работать)"
                    }
                }
                Text("Разрешение: \(Notifications.shared.denied ? "запрещено" : "есть или не запрашивалось")")
                    .font(.caption).foregroundColor(.secondary)
                if !notifStatus.isEmpty { Text(notifStatus).font(.caption) }
                if !Notifications.shared.lastError.isEmpty {
                    Text(Notifications.shared.lastError).font(.caption).foregroundColor(.secondary)
                }
            }
            Section(header: Text("Экспорт настроек")) {
                Text("Пресет по умолчанию «безопасный»: общие поля и пути включены, секреты, токены и URL с учётными данными исключаются и перечисляются только по именам.")
                    .font(.caption).foregroundColor(.secondary)
                Button("Экспортировать настройки…") { exportSettings() }
                    .accessibilityLabel("Экспортировать настройки в JSON без секретов")
                if !exportError.isEmpty {
                    NoticeBar(text: exportError, color: .orange)
                }
                if !exportNotice.isEmpty {
                    Text(exportNotice).font(.caption).foregroundColor(.secondary)
                }
                Text("Файл: \(ShavPaths.confPath) · профиль (UserDefaults): shav.* · схема: shav-settings-export/1")
                    .font(.caption).foregroundColor(.secondary)
            }
        }
        .padding(16)
        .frame(minWidth: 480, idealWidth: 520, minHeight: 420, idealHeight: 470)
        .onAppear { socketField = store.socketPath }
    }

    // MARK: G17-01 · источник значения

    private var socketSource: String {
        let env = ProcessInfo.processInfo.environment
        if let s = env["SHAVD_SOCKET"], !s.isEmpty {
            return "переменная окружения SHAVD_SOCKET (победила): \(s)"
        }
        if let d = UserDefaults.standard.string(forKey: "shav.socketPath"), !d.isEmpty {
            return "локальный параметр shav.socketPath (победил): \(d)"
        }
        return "встроенное значение по умолчанию: \(ShavPaths.stateDir)/run/shav.sock"
    }

    private var confSource: String {
        let p = ShavPaths.confPath
        if FileManager.default.fileExists(atPath: p) {
            return "локальный файл \(p)"
        }
        return "файла нет (\(p)) — действуют встроенные значения"
    }

    private var engineSource: String {
        if let v = ShavStore.confValue("engine_default"), !v.isEmpty {
            return "локальный файл shav.conf: engine_default=\(v)"
        }
        return "встроенный дефолт: py"
    }

    // MARK: G17-04 · экспорт настроек без секретов

    private func exportSettings() {
        exportError = ""
        exportNotice = ""
        let secretRx = "(?i)(pass|secret|token|key|credential)"
        var prefs: [String: Any] = [:]
        var redacted: [String] = []
        let defaults = UserDefaults.standard.dictionaryRepresentation()
        for (k, v) in defaults where k.hasPrefix("shav.") {
            if k.range(of: secretRx, options: .regularExpression) != nil {
                redacted.append(k)
                continue
            }
            if let s = v as? String {
                let lower = s.lowercased()
                let urlWithCreds = s.contains("://") && (s.contains("@") || lower.contains("token=") || lower.contains("key="))
                if urlWithCreds {
                    redacted.append(k)
                    continue
                }
                prefs[k] = s
            } else if let n = v as? NSNumber {
                prefs[k] = n
            } else {
                prefs[k] = "\(v)"
            }
        }
        var conf: [String: String] = [:]
        if let text = try? String(contentsOfFile: ShavPaths.confPath, encoding: .utf8) {
            for raw in text.split(separator: "\n", omittingEmptySubsequences: false) {
                let line = String(raw).trimmingCharacters(in: .whitespacesAndNewlines)
                if line.isEmpty || line.hasPrefix("#") { continue }
                guard let eq = line.firstIndex(of: "=") else { continue }
                let k = String(line[..<eq]).trimmingCharacters(in: .whitespaces)
                var v = String(line[line.index(after: eq)...]).trimmingCharacters(in: .whitespaces)
                let lower = v.lowercased()
                let urlWithCreds = v.contains("://") && (v.contains("@") || lower.contains("token=") || lower.contains("key="))
                if k.range(of: secretRx, options: .regularExpression) != nil || urlWithCreds {
                    redacted.append("shav.conf:" + k)
                    v = "<скрыто>"
                }
                conf[k] = v
            }
        }
        let doc: [String: Any] = [
            "schema": "shav-settings-export/1",
            "exported_at": ScanExport.iso(Date()),
            "app": "SHAV macOS · SwiftUI",
            "preset": "safe",
            "defaults": prefs,
            "shav_conf": conf,
            "redacted_fields": redacted,
            "note": "Пресет по умолчанию: секреты, токены и URL с учётными данными исключены"
        ]
        let data = (try? JSONSerialization.data(withJSONObject: doc, options: [.prettyPrinted, .sortedKeys])) ?? Data()
        let panel = NSSavePanel()
        panel.title = "Экспорт настроек без секретов"
        panel.nameFieldStringValue = "shav-settings-export.json"
        panel.allowedFileTypes = ["json"]
        if panel.runModal() == .OK, let url = panel.url {
            do {
                try data.write(to: url, options: .atomic)
                exportNotice = "Сохранено: \(url.path) · скрыто полей: \(redacted.count)"
            } catch {
                exportError = "Не записано: \(error.localizedDescription)"
            }
        }
    }
}
