import SwiftUI
import AppKit

/// О программе: карточка на Material (macOS 12), канал и версия, карта
/// расположения программы и данных (G25-06), таблица границ поддержки (G30-03).
struct AboutView: View {
    @EnvironmentObject var store: ShavStore

    private let bundlePath = Bundle.main.bundlePath

    private var appDir: String { ShavPaths.appDir ?? "не найден (SHAV_HOME или ~/.local/lib/shav)" }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                VStack(alignment: .leading, spacing: 8) {
                    HStack(spacing: 8) {
                        Image(systemName: "shield.lefthalf.filled")
                            .font(.title)
                        Text("SHAV").font(.title.weight(.bold))
                    }
                    Text("macOS-порт · SwiftUI 3 (Monterey 12)")
                        .font(.callout).foregroundColor(.secondary)
                    Text("Общий бэкенд SHAV 6.4.2: ядра py/rs/cpp и демон shavd по Unix-сокету; канал по умолчанию — PythonKit.")
                        .font(.callout)
                }
                .padding(16)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 16))

                VStack(alignment: .leading, spacing: 4) {
                    KVRow(key: "канал", value: store.channel.rawValue)
                    KVRow(key: "PythonKit", value: ShavBridge.pythonKitAvailable
                          ? (store.channel == .pythonKit ? "подключён — канал по умолчанию" : "подключён (канал переключён на сокет)")
                          : "не подключён — сокет shavd")
                    KVRow(key: "демон", value: store.daemonOnline ? "v\(store.daemonVersion) · pid \(store.daemonPid)" : "недоступен")
                    KVRow(key: "сокет", value: store.socketPath)
                }
                .padding(12)
                .background(Color.gray.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))

                pathMapCard
                supportCard
            }
            .padding(20)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .navigationTitle("О программе")
    }

    // MARK: G25-06 · Карта расположения пакета и данных

    private func pathRow(_ title: String, _ path: String) -> some View {
        HStack(alignment: .top, spacing: 8) {
            Text(title).font(.caption).foregroundColor(.secondary)
                .frame(width: 110, alignment: .leading)
            Text(path).font(.caption).textSelection(.enabled)
            Spacer(minLength: 8)
            Button("Показать в Finder") { reveal(path) }
                .controlSize(.small)
                .disabled(!existsOrParent(path))
                .accessibilityLabel("Показать в Finder: \(title)")
        }
    }

    private func existsOrParent(_ path: String) -> Bool {
        let fm = FileManager.default
        if fm.fileExists(atPath: path) { return true }
        let parent = (path as NSString).deletingLastPathComponent
        return !parent.isEmpty && fm.fileExists(atPath: parent)
    }

    private func reveal(_ path: String) {
        let fm = FileManager.default
        let url = URL(fileURLWithPath: path)
        if fm.fileExists(atPath: path) {
            NSWorkspace.shared.activateFileViewerSelecting([url])
        } else {
            let parent = url.deletingLastPathComponent().path
            if fm.fileExists(atPath: parent) {
                NSWorkspace.shared.open(URL(fileURLWithPath: parent))
            }
        }
    }

    private var pathMapCard: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text("Расположение программы и данных").font(.headline)
            pathRow("программа", bundlePath)
            pathRow("каталог SHAV", appDir)
            pathRow("данные", ShavPaths.dataDir)
            pathRow("состояние", ShavPaths.stateDir)
            pathRow("конфиг", ShavPaths.confPath)
            pathRow("база", ShavPaths.dbPath)
            pathRow("плагины (польз.)", ShavPaths.userPluginsDir)
            pathRow("плагины (система)", ShavPaths.systemPluginsDir)
            Text("Пути учитывают переопределения окружения SHAV_MAC_DATA, SHAV_STATE, SHAV_CONF, SHAV_DB — при нестандартном префиксе кнопка открывает фактический путь.")
                .font(.caption).foregroundColor(.secondary)
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.gray.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))
    }

    // MARK: G30-03 · Таблица официальных границ поддержки

    private struct SupportRow: Identifiable {
        let id = UUID()
        let platform: String
        let status: String
        let note: String
    }

    private let supportRows: [SupportRow] = [
        SupportRow(platform: "macOS 12 Monterey, x86_64", status: "заявлено и проверено",
                   note: "сборка Xcode 13.4.1 (Swift 5.6.1), эта платформа"),
        SupportRow(platform: "macOS 12 Monterey, arm64", status: "заявлено, не проверено",
                   note: "отдельной проверки на Apple Silicon не проводилось"),
        SupportRow(platform: "macOS 13 и новее", status: "не проверялось",
                   note: "заявленная граница — macOS 12"),
        SupportRow(platform: "Linux / GTK4-версия", status: "не входит в macOS-порт",
                   note: "отдельная кодовая база, здесь не проверяется"),
        SupportRow(platform: "Экспериментальные режимы", status: "эксперимент",
                   note: "канал-сокет при недоступном PythonKit, движок Rust при сборке bin/shav-scan")
    ]

    private var supportCard: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text("Границы поддержки").font(.headline)
            ForEach(supportRows) { r in
                HStack(alignment: .top, spacing: 8) {
                    Text(r.platform).font(.callout).frame(width: 210, alignment: .leading)
                    Text(r.status).font(.caption.weight(.semibold)).frame(width: 170, alignment: .leading)
                    Text(r.note).font(.caption).foregroundColor(.secondary)
                }
            }
            Text("Таблица разводит заявленные ОС, проверенные сборки и экспериментальные режимы и не объявляет непроверенную платформу проверенной.")
                .font(.caption).foregroundColor(.secondary)
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.gray.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))
    }
}
