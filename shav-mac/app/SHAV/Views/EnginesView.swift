import SwiftUI

/// Движки: канал данных, версия демона и наличие ядер в общем каталоге SHAV.
struct EnginesView: View {
    @EnvironmentObject var store: ShavStore

    private struct EngineFile: Identifiable {
        let id: String
        let title: String
        let path: String
        let exists: Bool
    }

    private var appDir: String? {
        let env = ProcessInfo.processInfo.environment
        if let h = env["SHAV_HOME"], !h.isEmpty { return h }
        let local = NSHomeDirectory() + "/.local/lib/shav"
        if FileManager.default.fileExists(atPath: local) { return local }
        return nil
    }

    private var files: [EngineFile] {
        let defs: [(String, String)] = [
            ("shav-db", "C++ ядро базы (shav-db)"),
            ("shav-scan", "Rust ядро скана (shav-scan)"),
            ("shav-core-py", "Python ядро (shav-core-py)"),
            ("pyengine.py", "PyEngine (pyengine.py)")
        ]
        return defs.map { (name, title) in
            let base = appDir ?? ""
            let p = base.isEmpty ? "—" : base + "/bin/" + name
            let exists = !base.isEmpty && FileManager.default.fileExists(atPath: p)
            return EngineFile(id: name, title: title, path: p, exists: exists)
        }
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                Text("Движки").font(.title2.weight(.semibold))

                VStack(alignment: .leading, spacing: 4) {
                    Text("Канал данных").font(.headline)
                    KVRow(key: "канал", value: store.channel.rawValue)
                    KVRow(key: "PythonKit", value: ShavBridge.pythonKitAvailable ? "подключён" : "не подключён — используется сокет")
                    Text(store.channelNote).font(.caption).foregroundColor(.secondary)
                    KVRow(key: "демон", value: store.daemonOnline ? "работает · v\(store.daemonVersion) · proto \(store.daemonProto)" : "недоступен")
                    KVRow(key: "сокет", value: store.socketPath)
                    if !store.daemonCaps.isEmpty {
                        KVRow(key: "возможности", value: store.daemonCaps.joined(separator: ", "))
                    }
                    if let eng = store.scanResponse?.engine {
                        KVRow(key: "движок скана", value: eng)
                    }
                    if let rev = store.scanResponse?.db_revision {
                        KVRow(key: "ревизия базы", value: rev)
                    }
                }
                .padding(12)
                .background(Color.gray.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))

                VStack(alignment: .leading, spacing: 6) {
                    Text("Ядра в общем каталоге SHAV").font(.headline)
                    if appDir == nil {
                        Text("Каталог SHAV не найден (SHAV_HOME или ~/.local/lib/shav)")
                            .font(.callout).foregroundColor(.secondary)
                    } else {
                        ForEach(files) { f in
                            HStack {
                                Image(systemName: f.exists ? "checkmark.circle.fill" : "circle")
                                    .foregroundColor(f.exists ? .green : .secondary)
                                VStack(alignment: .leading) {
                                    Text(f.title).font(.callout)
                                    Text(f.path).font(.caption).foregroundColor(.secondary)
                                }
                                Spacer()
                                TagBadge(text: f.exists ? "есть" : "нет",
                                         color: f.exists ? .green : .gray)
                            }
                        }
                    }
                }
                .padding(12)
                .background(Color.gray.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))
            }
            .padding(20)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .navigationTitle("Движки")
    }
}
