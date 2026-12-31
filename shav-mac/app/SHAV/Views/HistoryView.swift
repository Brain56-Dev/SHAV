import SwiftUI

/// История: лента событий с поиском, часовым поясом просмотра (G14-04),
/// поиском по диапазону ID (G14-05) и группировкой по типу источника (G14-06).
struct HistoryView: View {
    @EnvironmentObject var store: ShavStore
    @State private var query = ""
    @State private var useUTC = false
    @State private var groupFilter = "all"

    private struct IDRange {
        let lo: Int
        let hi: Int
    }

    /// Все события ленты в обратном хронологическом порядке.
    private var allEvents: [DaemonEvent] {
        Array(store.events.reversed())
    }

    /// G14-06: тип источника — скан (verdict), действия (action), прочее
    /// (включая неизвестные типы — они остаются в отдельной группе).
    private func sourceKind(_ ev: DaemonEvent) -> String {
        switch (ev.ev ?? "").lowercased() {
        case "verdict": return "скан"
        case "action": return "действия"
        default: return "прочее"
        }
    }

    private let groupChoices: [(id: String, title: String)] = [
        ("all", "Все"),
        ("скан", "Скан (verdict)"),
        ("действия", "Действия (action)"),
        ("прочее", "Прочее / неизвестные типы")
    ]

    /// G14-05: числовой запрос «N» или диапазон «A-B» ищет по ID события.
    private var idRangeQuery: IDRange? {
        let q = query.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !q.isEmpty else { return nil }
        let parts = q.split(separator: "-", omittingEmptySubsequences: false)
        if parts.count == 1, let v = Int(parts[0]) { return IDRange(lo: v, hi: v) }
        if parts.count == 2, let a = Int(parts[0]), let b = Int(parts[1]) {
            return IDRange(lo: min(a, b), hi: max(a, b))
        }
        return nil
    }

    private var groupScoped: [DaemonEvent] {
        groupFilter == "all" ? allEvents : allEvents.filter { sourceKind($0) == groupFilter }
    }

    private var filtered: [DaemonEvent] {
        let q = query.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        if q.isEmpty { return groupScoped }
        if let r = idRangeQuery {
            return groupScoped.filter { ev in
                guard let id = ev.id else { return false }
                return id >= r.lo && id <= r.hi
            }
        }
        return groupScoped.filter {
            ($0.path ?? "").lowercased().contains(q)
                || ($0.sha256 ?? "").lowercased().contains(q)
                || ($0.target ?? "").lowercased().contains(q)
                || ($0.verdict ?? "").lowercased().contains(q)
        }
    }

    /// Ближайшие известные ID, если запрошенный диапазон отсутствует.
    private var idHint: String? {
        guard let r = idRangeQuery, filtered.isEmpty else { return nil }
        let ids = groupScoped.compactMap { $0.id }.sorted()
        guard let minID = ids.first, let maxID = ids.last else {
            return "В ленте нет событий с известными ID"
        }
        let below = ids.filter { $0 < r.lo }.max()
        let above = ids.filter { $0 > r.hi }.min()
        if let b = below, let a = above {
            return "ID \(r.lo)–\(r.hi) не найдены · ближайшие известные: \(b) и \(a) · известный диапазон: \(minID)–\(maxID)"
        } else if let b = below {
            return "ID \(r.lo)–\(r.hi) не найдены · ближайший известный: \(b) · диапазон: \(minID)–\(maxID)"
        } else if let a = above {
            return "ID \(r.lo)–\(r.hi) не найдены · ближайший известный: \(a) · диапазон: \(minID)–\(maxID)"
        }
        return "ID \(r.lo)–\(r.hi) не найдены · известный диапазон: \(minID)–\(maxID)"
    }

    private var tzName: String {
        let tz = useUTC ? TimeZone(secondsFromGMT: 0)! : TimeZone.current
        return "\(tz.abbreviation(for: Date()) ?? tz.identifier) (\(tz.identifier))"
    }

    /// G14-04: локальное время или UTC без изменения базы. Повторяющийся
    /// при переводе часов локальный час в UTC попадает на разные значения.
    private func stamp(_ ts: Double?) -> String {
        guard let ts = ts else { return "—" }
        let f = DateFormatter()
        f.locale = Locale(identifier: "ru_RU")
        f.dateFormat = "dd.MM.yyyy HH:mm:ss zzz"
        f.timeZone = useUTC ? TimeZone(secondsFromGMT: 0)! : TimeZone.current
        return f.string(from: Date(timeIntervalSince1970: ts))
    }

    private func kindColor(_ k: String) -> Color {
        switch k {
        case "скан": return .blue
        case "действия": return .orange
        default: return .gray
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            VStack(alignment: .leading, spacing: 8) {
                HStack {
                    Text("История событий").font(.title2.weight(.semibold))
                    Spacer()
                    TextField("поиск: путь, sha256, ID или A-B", text: $query)
                        .textFieldStyle(RoundedBorderTextFieldStyle())
                        .frame(width: 260)
                        .accessibilityLabel("Поиск по истории: путь, sha256, ID или диапазон ID")
                }
                HStack(spacing: 12) {
                    Picker("Источник:", selection: $groupFilter) {
                        ForEach(groupChoices, id: \.id) { g in Text(g.title).tag(g.id) }
                    }
                    .frame(width: 320)
                    .accessibilityLabel("Фильтр по типу источника события")
                    Picker("Время:", selection: $useUTC) {
                        Text("Локальное").tag(false)
                        Text("UTC").tag(true)
                    }
                    .pickerStyle(SegmentedPickerStyle())
                    .frame(width: 220)
                    .accessibilityLabel("Часовой пояс просмотра ленты")
                    Spacer()
                }
                Text("Показано: \(filtered.count) из \(allEvents.count) · часовой пояс: \(tzName)")
                    .font(.caption).foregroundColor(.secondary)
                if useUTC {
                    Text("В UTC повторяющийся при переводе часов локальный час показывается разными значениями.")
                        .font(.caption).foregroundColor(.secondary)
                }
                if let hint = idHint {
                    NoticeBar(text: hint, color: .orange)
                }
            }
            .padding(.horizontal, 20)
            .padding(.top, 16)
            .padding(.bottom, 8)

            if !store.daemonOnline {
                NoticeBar(text: "Демон недоступен — история недоступна")
                    .padding(.horizontal, 20)
                Spacer()
            } else if allEvents.isEmpty {
                Text("Событий пока нет")
                    .font(.callout).foregroundColor(.secondary)
                    .padding(20)
                Spacer()
            } else if filtered.isEmpty {
                Text(idRangeQuery == nil ? "Ничего не найдено по запросу" : "Событий с такими ID нет — см. подсказку выше")
                    .font(.callout).foregroundColor(.secondary)
                    .padding(20)
                Spacer()
            } else {
                List(filtered) { ev in
                    HStack(alignment: .top, spacing: 8) {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(stamp(ev.ts)).font(.caption.monospaced()).foregroundColor(.secondary)
                            Text("ID \(ev.id.map { String($0) } ?? "—")")
                                .font(.caption.monospaced()).foregroundColor(.secondary)
                        }
                        .frame(width: 195, alignment: .leading)
                        TagBadge(text: sourceKind(ev), color: kindColor(sourceKind(ev)))
                        if let v = ev.verdict, !v.isEmpty {
                            TagBadge(text: v, color: v == "threat" ? .red : .green)
                        } else {
                            TagBadge(text: ev.ev ?? "?", color: .gray)
                        }
                        VStack(alignment: .leading) {
                            Text(ev.path ?? ev.target ?? "—").font(.callout).lineLimit(2)
                            if ev.verdict != nil {
                                Text("движок: \(ev.engine ?? "—") · sha256: \(Fmt.short(ev.sha256, 20))")
                                    .font(.caption).foregroundColor(.secondary)
                            } else {
                                Text("событие: \(ev.ev ?? "—")\(ev.act.map { " · действие: \($0)" } ?? "")\(ev.error.map { " · ошибка: \($0)" } ?? "")")
                                    .font(.caption).foregroundColor(.secondary)
                            }
                        }
                        Spacer()
                    }
                }
                .refreshable { await store.refresh() }
            }
        }
        .navigationTitle("История")
        .task { await store.refresh() }
    }
}
