import SwiftUI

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

/// Дашборд: статус, показатели и спарклайны активности событий.
struct DashboardView: View {
    @EnvironmentObject var store: ShavStore

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                hero
                if !store.errorText.isEmpty {
                    NoticeBar(text: "Демон недоступен: \(store.errorText)")
                }
                if let s = store.stats {
                    metrics(s)
                    sparklineCard
                } else if store.daemonOnline {
                    NoticeBar(text: "Данных статистики нет", color: .yellow)
                }
                if let rep = store.scanResponse?.report {
                    lastScanCard(rep)
                }
            }
            .padding(20)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .navigationTitle("Дашборд")
        .task { await store.refresh() }
    }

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

    /// Ряд активности: число событий в 24 равных интервалах времени.
    private var series: [Double] {
        let ts = store.events.compactMap { $0.ts }.sorted()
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
            if store.events.isEmpty {
                Text("Событий пока нет — спарклайн пуст").font(.callout).foregroundColor(.secondary)
            } else {
                Sparkline(values: series).frame(height: 70)
                Text("Событий в ленте: \(store.events.count)")
                    .font(.caption).foregroundColor(.secondary)
            }
        }
        .padding(12)
        .background(Color.gray.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))
    }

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
