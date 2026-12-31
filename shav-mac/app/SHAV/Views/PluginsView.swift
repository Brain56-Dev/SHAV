import SwiftUI

/// Плагины: содержимое каталогов плагинов (SHAV_PLUGINS, данные, общий каталог).
struct PluginsView: View {
    @EnvironmentObject var store: ShavStore

    private struct PluginEntry: Identifiable {
        let id: String
        let name: String
        let kind: String
        let source: String
    }

    private func candidateDirs() -> [String] {
        let env = ProcessInfo.processInfo.environment
        var dirs: [String] = []
        if let p = env["SHAV_PLUGINS"], !p.isEmpty { dirs.append(p) }
        let state = SocketClient.stateDir(env)
        let data = (state as NSString).deletingLastPathComponent
        dirs.append(data + "/plugins")
        if let h = env["SHAV_HOME"], !h.isEmpty { dirs.append(h + "/plugins") }
        dirs.append(NSHomeDirectory() + "/.local/lib/shav/plugins")
        return dirs
    }

    private func entries() -> [PluginEntry] {
        var out: [PluginEntry] = []
        for dir in candidateDirs() {
            guard let items = try? FileManager.default.contentsOfDirectory(atPath: dir) else { continue }
            for name in items.sorted() where !name.hasPrefix(".") {
                let full = dir + "/" + name
                var isDir: ObjCBool = false
                FileManager.default.fileExists(atPath: full, isDirectory: &isDir)
                out.append(PluginEntry(id: full, name: name, kind: isDir.boolValue ? "папка" : "файл", source: dir))
            }
            if !out.isEmpty { break }
        }
        return out
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                Text("Плагины").font(.title2.weight(.semibold))
                let list = entries()
                if list.isEmpty {
                    Text("Плагины не найдены. Каталоги: \(candidateDirs().joined(separator: ", "))")
                        .font(.callout).foregroundColor(.secondary)
                } else {
                    ForEach(list) { p in
                        HStack {
                            Image(systemName: p.kind == "папка" ? "folder" : "doc")
                                .foregroundColor(.secondary)
                            VStack(alignment: .leading) {
                                Text(p.name).font(.callout)
                                Text(p.source).font(.caption).foregroundColor(.secondary)
                            }
                            Spacer()
                            TagBadge(text: p.kind, color: .blue)
                        }
                        .padding(8)
                        .background(Color.gray.opacity(0.06), in: RoundedRectangle(cornerRadius: 8))
                    }
                }
            }
            .padding(20)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .navigationTitle("Плагины")
    }
}
