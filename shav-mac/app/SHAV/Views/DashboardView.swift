import SwiftUI
import AppKit

/// Срез смены на «Дашборде» (G01-01): дневная 08–20, ночная 20–08 или всё время.
enum ShiftKind: String, CaseIterable, Identifiable {
    case day, night, all
    var id: String { rawValue }
    var title: String {
        switch self {
        case .day: return "Дневная смена 08–20"
        case .night: return "Ночная смена 20–08"
        case .all: return "Всё время"
        }
    }
}

/// Спарклайн на Canvas (без Charts — только macOS 12 API).
struct Sparkline: View {
    let values: [Double]
    var color: Color = .accentColor

    var body: some View {
        Canvas { ctx, size in
            guard values.count > 1 else { return }
            let maxV = max(values.max() ?? 1, 1)
            var path = Path()
            for (i, v) in values.enumerated() {
                let x = size.width * CGFloat(i) / CGFloat(values.count - 1)
                let y = size.height - (size.height - 4) * CGFloat(v / maxV) - 2
                if i == 0 { path.move(to: CGPoint(x: x, y: y)) }
                else { path.addLine(to: CGPoint(x: x, y: y)) }
            }
            ctx.stroke(path, with: .color(color),
                       style: StrokeStyle(lineWidth: 1.5, lineJoin: .round))
        }
    }
}

/// Дашборд: статус, показатели, срез смены (G01-01), расписание (G01-04),
/// избранные каталоги (G01-03), очереди (G01-14), заметка к смене (G01-10),
/// сводка первого запуска (G01-06) и спарклайн активности событий.
struct DashboardView: View {
    @EnvironmentObject var store: ShavStore

    @AppStorage("shav.favoritePaths") private var favoritesJSON = "[]"
    @AppStorage("shav.schedule.enabled") private var scheduleEnabled = false
    @AppStorage("shav.schedule.weekday") private var scheduleWeekday = 2
    @AppStorage("shav.schedule.hour") private var scheduleHour = 9
    @AppStorage("shav.lastScanAt") private var lastScanAt: Double = 0

    @State private var shift: ShiftKind = .day
    @State private var noteDraft = ""
    @State private var noteSavedAt: Double = 0
    @State private var noteNotice = ""

    private let weekdays: [(id: Int, name: String)] =
        [(1, "Вс"), (2, "Пн"), (3, "Вт"), (4, "Ср"), (5, "Чт"), (6, "Пт"), (7, "Сб")]

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                hero
                if !store.errorText.isEmpty {
                    NoticeBar(text: "Демон недоступен: \(store.errorText)")
                }
                if let s = store.stats {
                    if s.events == 0 && store.events.isEmpty && store.daemonOnline {
                        firstRunCard
                    }
                    metrics(s)
                    shiftCard
                    sparklineCard
                } else if store.daemonOnline {
                    NoticeBar(text: "Данных статистики нет", color: .yellow)
                }
                queueCard
                scheduleCard
                favoritesCard
                noteCard
                if let rep = store.scanResponse?.report {
                    lastScanCard(rep)
                }
            }
            .padding(20)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .navigationTitle("Дашборд")
        .task { await store.refresh(); loadNote() }
        .onAppear { loadNote() }
    }

    // MARK: Статус

    private var hero: some View {
        VStack(alignment: .leading, spacing: 6) {
            if !store.daemonOnline {
                Text("Нет связи с демоном — статус неизвестен")
                    .font(.title2.weight(.semibold))
                    .foregroundColor(.orange)
                Text(store.errorText).font(.callout).foregroundColor(.secondary)
            } else if let s = store.stats {
                if s.threats > 0 {
                    Text("Зарегистрированы угрозы: \(s.threats)")
                        .font(.title2.weight(.semibold)).foregroundColor(.red)
                } else {
                    Text("Активных угроз не зарегистрировано")
                        .font(.title2.weight(.semibold)).foregroundColor(.green)
                }
                Text(store.channel == .pythonKit
                     ? "PythonKit · общий daemon/shavd.py в процессе · v\(store.daemonVersion) · pid \(store.daemonPid) · работает \(Fmt.uptime(s.uptime_s))"
                     : "Демон shavd \(store.daemonVersion) · pid \(store.daemonPid) · работает \(Fmt.uptime(s.uptime_s))")
                    .font(.callout).foregroundColor(.secondary)
            } else {
                Text("Данных нет").font(.title2.weight(.semibold)).foregroundColor(.secondary)
            }
            HStack {
                Button("Обновить") { Task { await store.refresh() } }
                    .disabled(store.refreshing)
                if store.refreshing { ProgressView().controlSize(.small) }
            }
        }
    }

    private func metrics(_ s: DaemonStats) -> some View {
        HStack(spacing: 12) {
            metric("Вердикты", s.verdicts, .blue)
            metric("События", s.events, .purple)
            metric("Файлы", s.files, .teal)
            metric("Угрозы", s.threats, s.threats > 0 ? .red : .green)
        }
    }

    private func metric(_ title: String, _ value: Int, _ color: Color) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(title).font(.caption).foregroundColor(.secondary)
            Text("\(value)").font(.title2.weight(.bold)).foregroundColor(color)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(12)
        .background(Color.gray.opacity(0.1), in: RoundedRectangle(cornerRadius: 10))
    }

    // MARK: G01-06 · Сводка первого запуска

    private var firstRunCard: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("Первый запуск: история пуста").font(.headline)
            Text("Проверьте первый файл или каталог и убедитесь, что база сигнатур на месте. Кнопки ниже только открывают нужную страницу — активные действия запускаются лишь по вашему нажатию.")
                .font(.callout).foregroundColor(.secondary)
            HStack {
                Button("Открыть настройки скана") {
                    NotificationCenter.default.post(name: .shavOpenScan, object: nil)
                }
                Button("Проверить базу (движки)") {
                    NotificationCenter.default.post(name: .shavOpenEngines, object: nil)
                }
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.blue.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))
    }

    // MARK: G01-01 · Срез за смену

    /// Окно смены в локальном календаре: ночная смена через полночь — это
    /// [вчера 20:00, сегодня 08:00), поэтому записи обеих календарных дат целы.
    private func window(for kind: ShiftKind, now: Date = Date()) -> (start: Date, end: Date)? {
        if kind == .all { return nil }
        let cal = Calendar.current
        let dayStart = cal.startOfDay(for: now)
        let eight = cal.date(byAdding: .hour, value: 8, to: dayStart)!
        let twenty = cal.date(byAdding: .hour, value: 20, to: dayStart)!
        switch kind {
        case .day:
            if now >= eight && now < twenty { return (eight, twenty) }
            if now < eight {
                return (cal.date(byAdding: .day, value: -1, to: eight)!,
                        cal.date(byAdding: .day, value: -1, to: twenty)!)
            }
            return (eight, twenty)
        case .night:
            if now >= twenty {
                return (twenty, cal.date(byAdding: .day, value: 1, to: eight)!)
            }
            return (cal.date(byAdding: .day, value: -1, to: twenty)!, eight)
        case .all:
            return nil
        }
    }

    private var windowedEvents: [DaemonEvent] {
        guard let w = window(for: shift) else { return store.events }
        return store.events.filter { ev in
            guard let ts = ev.ts else { return false }
            let d = Date(timeIntervalSince1970: ts)
            return d >= w.start && d < w.end
        }
    }

    private var tzLabel: String {
        let tz = TimeZone.current
        let now = Date()
        let abbr = tz.abbreviation(for: now) ?? tz.identifier
        let secs = tz.secondsFromGMT(for: now)
        let sign = secs >= 0 ? "+" : "−"
        let h = abs(secs) / 3600
        let m = (abs(secs) % 3600) / 60
        return "\(abbr) (UTC\(sign)\(h):\(String(format: "%02d", m)))"
    }

    private var shiftCard: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("Срез за смену").font(.headline)
            HStack(spacing: 12) {
                Picker("Срез:", selection: $shift) {
                    ForEach(ShiftKind.allCases) { k in Text(k.title).tag(k) }
                }
                .frame(width: 300)
                Spacer()
                Text("Часовой пояс: \(tzLabel)").font(.caption).foregroundColor(.secondary)
            }
            if let w = window(for: shift) {
                Text("Окно: \(Fmt.ts(w.start.timeIntervalSince1970)) — \(Fmt.ts(w.end.timeIntervalSince1970))")
                    .font(.callout)
                Text("Ночная смена через полночь учитывается целиком: окно начинается накануне в 20:00.")
                    .font(.caption).foregroundColor(.secondary)
            } else {
                Text("Фильтр по времени выключен — показаны все события ленты.")
                    .font(.callout).foregroundColor(.secondary)
            }
            Text("Событий в срезе: \(windowedEvents.count) из \(store.events.count)")
                .font(.callout).foregroundColor(.secondary)
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.gray.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))
    }

    /// Ряд активности: число событий в 24 равных интервалах времени (по срезу).
    private var series: [Double] {
        let ts = windowedEvents.compactMap { $0.ts }.sorted()
        guard ts.count >= 2, let first = ts.first, let last = ts.last, last > first else {
            return ts.map { _ in 1 }
        }
        let buckets = 24
        var out = [Double](repeating: 0, count: buckets)
        for t in ts {
            let i = min(buckets - 1, max(0, Int((t - first) / (last - first) * Double(buckets))))
            out[i] += 1
        }
        return out
    }

    private var sparklineCard: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("Активность событий").font(.headline)
            if windowedEvents.isEmpty {
                Text(shift == .all
                     ? "Событий пока нет — спарклайн пуст"
                     : "В выбранном срезе событий нет").font(.callout).foregroundColor(.secondary)
            } else {
                Sparkline(values: series).frame(height: 70)
                Text("Событий в срезе: \(windowedEvents.count)")
                    .font(.caption).foregroundColor(.secondary)
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.gray.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))
    }

    // MARK: G01-14 · Состояние локальных очередей

    private var queueCard: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text("Локальные очереди").font(.headline)
            if !store.daemonOnline {
                Text("Неизвестно — нет связи с бэкендом (значения не показываются как нули).")
                    .font(.callout).foregroundColor(.orange)
            } else if store.tasks.isEmpty {
                Text("Принятых заданий нет.").font(.callout).foregroundColor(.secondary)
            } else {
                let byEngine = Dictionary(grouping: store.tasks) { t -> String in
                    let e = (t.engine ?? "").trimmingCharacters(in: .whitespaces)
                    return e.isEmpty ? "тип не указан" : e
                }
                let byStatus = Dictionary(grouping: store.tasks) { t -> String in
                    let s = (t.status ?? "").trimmingCharacters(in: .whitespaces)
                    return s.isEmpty ? "статус не указан" : s
                }
                Text("Принято заданий: \(store.tasks.count)").font(.callout)
                Text("по типам: " + byEngine.keys.sorted().map { "\($0) — \(byEngine[$0]!.count)" }.joined(separator: " · "))
                    .font(.caption).foregroundColor(.secondary)
                Text("по статусам: " + byStatus.keys.sorted().map { "\($0) — \(byStatus[$0]!.count)" }.joined(separator: " · "))
                    .font(.caption).foregroundColor(.secondary)
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.gray.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))
    }

    // MARK: G01-04 · Следующая проверка по расписанию

    private var nextScheduleDate: Date? {
        guard scheduleEnabled else { return nil }
        var c = DateComponents()
        c.weekday = scheduleWeekday
        c.hour = scheduleHour
        c.minute = 0
        c.second = 0
        return Calendar.current.nextDate(after: Date(), matching: c, matchingPolicy: .nextTime)
    }

    private var scheduleCard: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("Проверка по расписанию").font(.headline)
            Toggle("Еженедельный таймер-ориентир", isOn: $scheduleEnabled)
                .toggleStyle(SwitchToggleStyle())
            HStack(spacing: 12) {
                Picker("День недели:", selection: $scheduleWeekday) {
                    ForEach(weekdays, id: \.id) { w in Text(w.name).tag(w.id) }
                }
                .frame(width: 220)
                .disabled(!scheduleEnabled)
                Picker("Час:", selection: $scheduleHour) {
                    ForEach(0..<24, id: \.self) { h in Text(String(format: "%02d:00", h)).tag(h) }
                }
                .frame(width: 160)
                .disabled(!scheduleEnabled)
            }
            if let d = nextScheduleDate {
                Text("Прогноз следующего запуска: \(Fmt.ts(d.timeIntervalSince1970)) · \(tzLabel)")
                    .font(.callout)
                Text("Прогноз — расчёт по расписанию, а не факт запуска; фактическая дата ниже.")
                    .font(.caption).foregroundColor(.secondary)
            } else {
                Text("Таймер отключён — прогноз не показывается.")
                    .font(.callout).foregroundColor(.secondary)
            }
            if lastScanAt > 0 {
                Text("Последняя фактическая проверка: \(Fmt.ts(lastScanAt))")
                    .font(.callout)
            } else {
                Text("Фактических проверок в приложении ещё не было.")
                    .font(.callout).foregroundColor(.secondary)
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.gray.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))
    }

    // MARK: G01-03 · Избранные каталоги на Сводке

    private var favorites: [String] {
        guard let data = favoritesJSON.data(using: .utf8),
              let arr = try? JSONDecoder().decode([String].self, from: data) else { return [] }
        return arr
    }

    private func removeFavorite(_ p: String) {
        let rest = favorites.filter { $0 != p }
        if let data = try? JSONEncoder().encode(rest),
           let text = String(data: data, encoding: .utf8) {
            favoritesJSON = text
        }
    }

    private func lastTask(in dir: String) -> DaemonTask? {
        let prefix = dir.hasSuffix("/") ? dir : dir + "/"
        return store.tasks.filter { t in
            guard let p = t.path else { return false }
            return p == dir || p.hasPrefix(prefix)
        }.sorted { ($0.ts ?? 0) > ($1.ts ?? 0) }.first
    }

    private func reveal(_ path: String) {
        let url = URL(fileURLWithPath: path)
        if FileManager.default.fileExists(atPath: path) {
            NSWorkspace.shared.activateFileViewerSelecting([url])
        } else {
            let parent = url.deletingLastPathComponent().path
            if FileManager.default.fileExists(atPath: parent) {
                NSWorkspace.shared.open(URL(fileURLWithPath: parent))
            }
        }
    }

    private var favoritesCard: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("Избранные каталоги").font(.headline)
            if favorites.isEmpty {
                Text("Закреплённых каталогов нет. Добавьте каталог кнопкой «В избранное» на странице «Сканирование» — здесь появится последнее завершённое задание по нему.")
                    .font(.callout).foregroundColor(.secondary)
            } else {
                ForEach(favorites, id: \.self) { f in
                    VStack(alignment: .leading, spacing: 4) {
                        HStack(alignment: .top) {
                            Text(f).font(.callout).textSelection(.enabled)
                            Spacer()
                            Button("Сканировать") {
                                store.pendingScanPath = f
                                NotificationCenter.default.post(name: .shavOpenScan, object: nil)
                            }
                            .controlSize(.small)
                            Button("Показать в Finder") { reveal(f) }
                                .controlSize(.small)
                            Button("Убрать") { removeFavorite(f) }
                                .controlSize(.small)
                                .help("Удаляет только закладку — отчёт и история заданий остаются")
                        }
                        if let t = lastTask(in: f) {
                            let rep = t.report
                            Text("последнее задание: \(t.status ?? "—")\(rep.map { " · находок: \($0.threatsCount) · проверено: \($0.scannedCount)" } ?? "") · \(Fmt.ts(t.ts))")
                                .font(.caption).foregroundColor(.secondary)
                        } else if store.daemonOnline {
                            Text("заданий по каталогу нет")
                                .font(.caption).foregroundColor(.secondary)
                        } else {
                            Text("задания неизвестны — нет связи")
                                .font(.caption).foregroundColor(.orange)
                        }
                    }
                    .padding(8)
                    .background(Color.gray.opacity(0.05), in: RoundedRectangle(cornerRadius: 8))
                }
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.gray.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))
    }

    // MARK: G01-10 · Локальная заметка к смене

    private func loadNote() {
        noteDraft = UserDefaults.standard.string(forKey: "shav.shiftNote") ?? ""
        noteSavedAt = UserDefaults.standard.double(forKey: "shav.shiftNoteAt")
    }

    private var noteCard: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("Заметка к смене").font(.headline)
            TextEditor(text: $noteDraft)
                .font(.callout)
                .frame(minHeight: 64, maxHeight: 90)
                .overlay(RoundedRectangle(cornerRadius: 6).stroke(Color.gray.opacity(0.3)))
            HStack(spacing: 8) {
                Button("Сохранить заметку") {
                    UserDefaults.standard.set(noteDraft, forKey: "shav.shiftNote")
                    let now = Date().timeIntervalSince1970
                    UserDefaults.standard.set(now, forKey: "shav.shiftNoteAt")
                    noteSavedAt = now
                    noteNotice = "заметка сохранена локально"
                }
                Button("Очистить") {
                    noteDraft = ""
                    UserDefaults.standard.removeObject(forKey: "shav.shiftNote")
                    UserDefaults.standard.removeObject(forKey: "shav.shiftNoteAt")
                    noteSavedAt = 0
                    noteNotice = "заметка очищена"
                }
                if !noteNotice.isEmpty {
                    Text(noteNotice).font(.caption).foregroundColor(.secondary)
                }
            }
            Text("Хранится отдельно от журнала событий (UserDefaults, ключ shav.shiftNote) и не попадает в экспорт отчётов.\(noteSavedAt > 0 ? " Сохранена: \(Fmt.ts(noteSavedAt))" : "")")
                .font(.caption).foregroundColor(.secondary)
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.gray.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))
    }

    // MARK: Последний скан

    private func lastScanCard(_ rep: ScanReport) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text("Последний скан").font(.headline)
            Text(store.lastScanPath).font(.caption).foregroundColor(.secondary)
            Text("Проверено: \(rep.scannedCount) · угроз: \(rep.threatsCount) · пропущено: \(rep.skippedCount) · ошибок: \(rep.errorCount) · \(Fmt.seconds(rep.secondsValue))")
                .font(.callout)
            ForEach(rep.findingsList) { f in
                HStack {
                    TagBadge(text: (f.severity ?? "—").uppercased(), color: severityColor(f.severity))
                    Text(f.name ?? "—").font(.callout)
                    Spacer()
                    Text(f.path ?? "").font(.caption).foregroundColor(.secondary).lineLimit(1)
                }
            }
        }
        .padding(12)
        .background(Color.gray.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))
    }
}
