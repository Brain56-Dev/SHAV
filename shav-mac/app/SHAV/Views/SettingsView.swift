import SwiftUI

/// Настройки (в том числе через ⌘, из окна Settings).
struct SettingsView: View {
    @EnvironmentObject var store: ShavStore
    @State private var socketField: String = ""
    @State private var notifStatus: String = ""
    @State private var applied: String = ""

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
                     ? "Демон отвечает · v\(store.daemonVersion) · pid \(store.daemonPid)"
                     : "Демон недоступен: \(store.errorText)")
                    .font(.caption)
                    .foregroundColor(store.daemonOnline ? .green : .orange)
                if !applied.isEmpty {
                    Text(applied).font(.caption).foregroundColor(.secondary)
                }
            }
            Section(header: Text("Уведомления")) {
                Text("PythonKit: \(ShavBridge.pythonKitAvailable ? "подключён" : "не подключён")")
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
        }
        .padding(16)
        .frame(width: 480, height: 380)
        .onAppear { socketField = store.socketPath }
    }
}
