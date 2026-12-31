import SwiftUI

/// О программе: карточка на Material (macOS 12) с данными о канале и версии.
struct AboutView: View {
    @EnvironmentObject var store: ShavStore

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
                    Text("Общий бэкенд SHAV 6.4.2: ядра py/rs/cpp и демон shavd по Unix-сокету.")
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
            }
            .padding(20)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .navigationTitle("О программе")
    }
}
