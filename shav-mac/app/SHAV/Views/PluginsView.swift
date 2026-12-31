import SwiftUI
import AppKit

/// Плагины: каталог плагинов (шапки `# shav-plugin:` из каталогов плагинов),
/// поиск и фильтры, включение/выключение (`disabled`), карточка выбранного
/// плагина, создание заготовки и диагностика.
struct PluginsView: View {
    @EnvironmentObject var store: ShavStore
    @State private var query = ""
    @State private var stateFilter = 0      // 0 все · 1 включённые · 2 выключенные
    @State private var sourceFilter = 0     // 0 все · 1 пользователь · 2 система
    @State private var selectedId: String?
    @State private var showCreate = false
    @State private var newId = ""
    @State private var newError = ""
    @State private var showDoctor = false
    @State private var doctorLines: [DoctorLine] = []
    @State private var doctorLoading = false

    private var filtered: [PluginInfo] {
        var list = store.plugins
        switch stateFilter {
        case 1: list = list.filter { $0.enabled ?? true }
        case 2: list = list.filter { !($0.enabled ?? true) }
        default: break
        }
        switch sourceFilter {
        case 1: list = list.filter { ($0.source ?? "") == "пользователь" }
        case 2: list = list.filter { ($0.source ?? "") == "система" }
        default: break
        }
        let q = query.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        if !q.isEmpty {
            list = list.filter {
                $0.id.lowercased().contains(q)
                    || ($0.name ?? "").lowercased().contains(q)
                    || ($0.description ?? "").lowercased().contains(q)
                    || ($0.tags ?? "").lowercased().contains(q)
            }
        }
        return list
    }

    private var selectedPlugin: PluginInfo? {
        guard let id = selectedId else { return nil }
        return store.plugins.first { $0.id == id }
    }

    private var disabledCount: Int { max(0, store.pluginsTotal - store.pluginsEnabledCount) }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            header
            if !store.pluginsError.isEmpty { NoticeBar(text: store.pluginsError, color: .orange).padding(.horizontal, 20).padding(.bottom, 6) }
            if !store.pluginsNotice.isEmpty { NoticeBar(text: store.pluginsNotice, color: store.pluginsNoticeIsError ? .orange : .green).padding(.horizontal, 20).padding(.bottom, 6) }

            if (!store.pluginsLoaded || store.pluginsLoading) && store.plugins.isEmpty {
                HStack(spacing: 8) {
                    ProgressView().controlSize(.small)
                    Text("Чтение каталога плагинов…").font(.callout).foregroundColor(.secondary)
                }
                .padding(20)
                Spacer()
            } else if store.plugins.isEmpty {
                Text("Плагины не найдены. Каталоги: \(ShavPaths.userPluginsDir), \(ShavPaths.systemPluginsDir)")
                    .font(.callout).foregroundColor(.secondary).padding(20)
                Spacer()
            } else if filtered.isEmpty {
                Text("Ничего не найдено по заданным условиям").font(.callout).foregroundColor(.secondary).padding(20)
                Spacer()
            } else {
                List(selection: $selectedId) {
                    ForEach(filtered) { p in
                        row(p).tag(p.id)
                    }
                }
                .refreshable { await store.loadPlugins() }
            }

            if let p = selectedPlugin {
                detail(p)
            }
            footer
        }
        .navigationTitle("Плагины")
        .task { if !store.pluginsLoaded { await store.loadPlugins() } }
        .sheet(isPresented: $showCreate) { createSheet }
        .sheet(isPresented: $showDoctor) { doctorSheet }
    }

    // MARK: Заголовок и фильтры

    private var header: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 10) {
                Text("Каталог плагинов").font(.title2.weight(.semibold))
                if store.pluginsLoaded && !store.plugins.isEmpty {
                    Text("\(store.pluginsTotal) · вкл \(store.pluginsEnabledCount) · выкл \(disabledCount)")
                        .font(.caption).foregroundColor(.secondary)
                        .lineLimit(1)
                }
                Spacer()
                TextField("поиск: имя, описание, тег", text: $query)
                    .textFieldStyle(RoundedBorderTextFieldStyle())
                    .frame(width: 190)
                Button("Обновить") { Task { await store.loadPlugins() } }
                    .disabled(store.pluginsLoading)
            }
            HStack(spacing: 8) {
                Text("Состояние:").font(.caption).foregroundColor(.secondary)
                Picker("", selection: $stateFilter) {
                    Text("все").tag(0)
                    Text("включённые").tag(1)
                    Text("выключенные").tag(2)
                }
                .labelsHidden().frame(width: 130)
                Text("Источник:").font(.caption).foregroundColor(.secondary)
                Picker("", selection: $sourceFilter) {
                    Text("все").tag(0)
                    Text("пользователь").tag(1)
                    Text("система").tag(2)
                }
                .labelsHidden().frame(width: 130)
                Spacer()
                Button("Создать…") { newId = ""; newError = ""; showCreate = true }
                Button("Диагностика") { openDoctor() }
            }
        }
        .padding(.horizontal, 20)
        .padding(.top, 16)
        .padding(.bottom, 8)
    }

    // MARK: Строка и карточка плагина

    private func row(_ p: PluginInfo) -> some View {
        let on = p.enabled ?? true
        return HStack(alignment: .top, spacing: 8) {
            Image(systemName: on ? "puzzlepiece.extension.fill" : "puzzlepiece.extension")
                .foregroundColor(on ? .accentColor : .secondary)
            VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: 6) {
                    Text(p.name ?? p.id).font(.callout.weight(.medium))
                    if let v = p.version, !v.isEmpty { Text("v\(v)").font(.caption).foregroundColor(.secondary) }
                    if let api = p.api { Text("API \(api)").font(.caption).foregroundColor(.secondary) }
                }
                if let d = p.description, !d.isEmpty {
                    Text(d).font(.callout).foregroundColor(.secondary)
                }
                if let t = p.tags, !t.isEmpty {
                    Text(t.replacingOccurrences(of: ",", with: " · "))
                        .font(.caption).foregroundColor(.secondary)
                }
            }
            Spacer(minLength: 8)
            if let s = p.source, !s.isEmpty { TagBadge(text: s, color: .gray) }
            Toggle("", isOn: Binding(
                get: { p.enabled ?? true },
                set: { v in Task { _ = await store.setPluginEnabled(p.id, v) } }
            ))
            .labelsHidden()
            .toggleStyle(SwitchToggleStyle())
            .controlSize(.small)
            .help(on ? "Выключить плагин" : "Включить плагин")
        }
        .padding(.vertical, 2)
    }

    private func detail(_ p: PluginInfo) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(spacing: 8) {
                Text(p.name ?? p.id).font(.headline)
                TagBadge(text: (p.enabled ?? true) ? "вкл" : "выкл", color: (p.enabled ?? true) ? .green : .gray)
                Spacer()
                if let path = p.path, !path.isEmpty {
                    Button("Показать в Finder") {
                        NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: path)])
                    }
                    .controlSize(.small)
                }
                Button((p.enabled ?? true) ? "Выключить" : "Включить") {
                    Task { _ = await store.setPluginEnabled(p.id, !(p.enabled ?? true)) }
                }
                .controlSize(.small)
            }
            Text(p.description ?? "—").font(.callout)
            Text("id: \(p.id) · версия \(p.version ?? "—") · API \(p.api ?? 0) · теги: \(p.tags ?? "—") · источник: \(p.source ?? "—")")
                .font(.caption).foregroundColor(.secondary)
            if let path = p.path {
                Text(path).font(.caption.monospaced()).foregroundColor(.secondary).textSelection(.enabled)
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.gray.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))
        .padding(.horizontal, 20)
        .padding(.bottom, 8)
    }

    private var footer: some View {
        HStack(spacing: 10) {
            Text("системные: \(ShavPaths.systemPluginsDir)").font(.caption).foregroundColor(.secondary).lineLimit(1).truncationMode(.middle)
            Text("пользовательские: \(ShavPaths.userPluginsDir)").font(.caption).foregroundColor(.secondary).lineLimit(1).truncationMode(.middle)
            Spacer()
            Button("Пользовательский каталог") {
                try? FileManager.default.createDirectory(atPath: ShavPaths.userPluginsDir, withIntermediateDirectories: true)
                NSWorkspace.shared.open(URL(fileURLWithPath: ShavPaths.userPluginsDir))
            }
            .controlSize(.small)
            Button("Системный каталог") {
                NSWorkspace.shared.open(URL(fileURLWithPath: ShavPaths.systemPluginsDir))
            }
            .controlSize(.small)
        }
        .padding(.horizontal, 20)
        .padding(.vertical, 6)
    }

    // MARK: Лист «Новый плагин»

    private var createSheet: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("Новый плагин").font(.headline)
            Text("Заготовка появится в пользовательском каталоге:\n\(ShavPaths.userPluginsDir)")
                .font(.caption).foregroundColor(.secondary)
            TextField("id: латиница, цифры и _", text: $newId)
                .textFieldStyle(RoundedBorderTextFieldStyle())
                .frame(width: 320)
            if !newError.isEmpty {
                Text(newError).font(.callout).foregroundColor(.orange)
            }
            HStack {
                Spacer()
                Button("Отмена") { showCreate = false }
                Button("Создать") {
                    let id = newId.trimmingCharacters(in: .whitespacesAndNewlines)
                    Task {
                        let err = await store.createPlugin(id)
                        if let err = err {
                            newError = err
                        } else {
                            selectedId = id
                            showCreate = false
                        }
                    }
                }
                .keyboardShortcut(.defaultAction)
                .disabled(newId.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            }
        }
        .padding(20)
    }

    // MARK: Лист «Диагностика»

    private func openDoctor() {
        doctorLines = []
        showDoctor = true
    }

    private var doctorSheet: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("Диагностика плагинов").font(.headline)
            if doctorLoading {
                HStack(spacing: 8) {
                    ProgressView().controlSize(.small)
                    Text("Проверка…").font(.callout).foregroundColor(.secondary)
                }
            } else {
                ScrollView {
                    VStack(alignment: .leading, spacing: 5) {
                        ForEach(doctorLines) { line in
                            HStack(alignment: .top, spacing: 6) {
                                Image(systemName: icon(line.level)).foregroundColor(color(line.level))
                                Text(line.text).font(.callout).textSelection(.enabled)
                            }
                        }
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
            }
            HStack {
                Spacer()
                Button("Закрыть") { showDoctor = false }
                    .keyboardShortcut(.cancelAction)
            }
        }
        .padding(20)
        .frame(minWidth: 560, minHeight: 320)
        .onAppear {
            doctorLoading = true
            Task {
                let lines = await store.loadPluginDoctor()
                doctorLines = lines
                doctorLoading = false
            }
        }
    }

    private func icon(_ level: String) -> String {
        switch level {
        case "error": return "xmark.circle.fill"
        case "warn": return "exclamationmark.triangle.fill"
        default: return "checkmark.circle.fill"
        }
    }

    private func color(_ level: String) -> Color {
        switch level {
        case "error": return .red
        case "warn": return .orange
        default: return .green
        }
    }
}
