import SwiftUI
import AppKit

/// Движки: канал данных, каталог движков (py / rs / cpp с версиями ядер),
/// выбор движка по умолчанию (ключ engine_default в shav.conf), самопроверка
/// ядер, версия демона и файлы ядер в общем каталоге SHAV.
struct EnginesView: View {
    @EnvironmentObject var store: ShavStore

    private struct EngineFile: Identifiable {
        let id: String
        let title: String
        let path: String
        let exists: Bool
    }

    private var appDir: String? { ShavPaths.appDir }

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

    /// Доступные для выбора движки по умолчанию: собранные ядра скана/базы
    /// (py, rs) и, если в conf уже стоит другое значение, оно тоже.
    private var defaultOptions: [(id: String, title: String)] {
        var out = store.engines.filter { $0.available && $0.id != "cpp" }.map { (id: $0.id, title: $0.title) }
        if !store.enginesDefault.isEmpty && !out.contains(where: { $0.id == store.enginesDefault }) {
            out.append((id: store.enginesDefault, title: "\(store.enginesDefault) (текущий)"))
        }
        return out
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                Text("Движки").font(.title2.weight(.semibold))

                channelCard
                engineCatalogCard
                filesCard
            }
            .padding(20)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .navigationTitle("Движки")
        .task { if !store.enginesLoaded { await store.loadEngines() } }
    }

    private var channelCard: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text("Канал данных").font(.headline)
            KVRow(key: "канал", value: store.channel.rawValue)
            KVRow(key: "PythonKit", value: ShavBridge.pythonKitAvailable
                  ? (store.channel == .pythonKit ? "подключён · канал по умолчанию" : "подключён · канал переключён на сокет")
                  : "не подключён — используется сокет")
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
    }

    /// Каталог движков и управление ими.
    private var engineCatalogCard: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 8) {
                Text("Каталог движков").font(.headline)
                if !store.enginesBanner.isEmpty {
                    Text(store.enginesBanner).font(.caption).foregroundColor(.secondary)
                }
                Spacer()
                Button(store.engineChecking ? "Проверка…" : "Проверить движки") {
                    Task { await store.runEngineSelftest() }
                }
                .disabled(store.engineChecking || store.enginesLoading)
                Button("Обновить") { Task { await store.loadEngines() } }
                    .disabled(store.enginesLoading)
            }
            if !store.enginesError.isEmpty {
                NoticeBar(text: store.enginesError, color: .orange)
            }
            if !store.enginesNotice.isEmpty {
                NoticeBar(text: store.enginesNotice, color: store.enginesNoticeIsError ? .orange : .green)
            }
            if (!store.enginesLoaded || store.enginesLoading) && store.engines.isEmpty {
                HStack(spacing: 8) {
                    ProgressView().controlSize(.small)
                    Text("Чтение каталога движков…").font(.callout).foregroundColor(.secondary)
                }
            } else {
                ForEach(store.engines) { e in
                    HStack {
                        Image(systemName: e.available ? "checkmark.circle.fill" : "circle")
                            .foregroundColor(e.available ? .green : .secondary)
                        VStack(alignment: .leading) {
                            Text(e.title).font(.callout)
                            Text(e.detail).font(.caption).foregroundColor(.secondary)
                        }
                        Spacer()
                        if !store.enginesDefault.isEmpty && e.id == store.enginesDefault {
                            TagBadge(text: "по умолчанию", color: .accentColor)
                        }
                        TagBadge(text: e.available ? "есть" : "нет",
                                 color: e.available ? .green : .gray)
                    }
                }

                HStack(spacing: 8) {
                    Text("Движок по умолчанию:").font(.callout)
                    Picker("", selection: Binding(
                        get: { store.enginesDefault },
                        set: { v in
                            guard v != store.enginesDefault else { return }
                            Task { _ = await store.setDefaultEngine(v) }
                        }
                    )) {
                        ForEach(defaultOptions, id: \.id) { o in
                            Text(o.title).tag(o.id)
                        }
                    }
                    .labelsHidden()
                    .frame(width: 230)
                    .disabled(store.enginesLoading || store.engineChecking)
                    if store.enginesLoading { ProgressView().controlSize(.small) }
                    Spacer()
                }
                Text("Ключ engine_default в shav.conf — движок сканов CLI. Демон без явно указанного движка сканирует через py.")
                    .font(.caption).foregroundColor(.secondary)

                if !store.engineChecks.isEmpty || store.engineChecking {
                    Divider()
                    Text("Самопроверка ядер").font(.subheadline.weight(.semibold))
                    if store.engineChecking {
                        HStack(spacing: 8) {
                            ProgressView().controlSize(.small)
                            Text("Выполняется selftest…").font(.callout).foregroundColor(.secondary)
                        }
                    } else {
                        ForEach(store.engineChecks) { c in
                            HStack(alignment: .top, spacing: 6) {
                                Image(systemName: c.ok ? "checkmark.circle.fill" : "xmark.circle.fill")
                                    .foregroundColor(c.ok ? .green : .red)
                                Text(c.title).font(.callout)
                                Spacer()
                                Text(c.detail).font(.caption).foregroundColor(.secondary)
                                    .multilineTextAlignment(.trailing)
                            }
                        }
                    }
                }
            }
        }
        .padding(12)
        .background(Color.gray.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))
    }

    private var filesCard: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text("Ядра в общем каталоге SHAV").font(.headline)
                Spacer()
                if appDir != nil {
                    Button("Открыть каталог") {
                        NSWorkspace.shared.open(URL(fileURLWithPath: appDir ?? ""))
                    }
                    .controlSize(.small)
                }
            }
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
}
