import SwiftUI

/// Камера — лента времени событий демона с обновлением потягиванием (`refreshable`).
struct CameraView: View {
    @EnvironmentObject var store: ShavStore

    private var events: [DaemonEvent] {
        Array(store.events.reversed())
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack {
                Text("Лента времени").font(.headline)
                Spacer()
                Text("событий: \(store.events.count)")
                    .font(.caption).foregroundColor(.secondary)
            }
            .padding(.horizontal, 20)
            .padding(.top, 16)
            .padding(.bottom, 8)

            if !store.daemonOnline {
                NoticeBar(text: "Демон недоступен — лента событий недоступна")
                    .padding(.horizontal, 20)
            } else if events.isEmpty {
                Text("Событий пока нет — демон не записывал журнал")
                    .font(.callout).foregroundColor(.secondary)
                    .padding(20)
                Spacer()
            } else {
                List {
                    ForEach(events) { ev in
                        EventRow(ev: ev)
                    }
                }
                .refreshable { await store.refresh() }
            }
        }
        .navigationTitle("Камера")
        .task { await store.refresh() }
    }
}

/// Строка ленты событий.
struct EventRow: View {
    let ev: DaemonEvent

    var body: some View {
        HStack(alignment: .top, spacing: 10) {
            Text(Fmt.clock(ev.ts))
                .font(.caption.monospaced())
                .foregroundColor(.secondary)
                .frame(width: 64, alignment: .leading)
            TagBadge(text: ev.kind, color: color(for: ev.kind))
            VStack(alignment: .leading, spacing: 2) {
                Text(summary).font(.callout)
                if let detail = extra {
                    Text(detail).font(.caption).foregroundColor(.secondary).lineLimit(2)
                }
            }
            Spacer()
        }
        .padding(.vertical, 2)
    }

    private func color(for kind: String) -> Color {
        switch kind {
        case "verdict": return ev.verdict == "threat" ? .red : .green
        case "done", "scan": return .blue
        case "action": return .purple
        case "task_submit", "task_done": return .teal
        default: return .gray
        }
    }

    private var summary: String {
        switch ev.kind {
        case "verdict":
            return "\(ev.verdict ?? "вердикт") · \(ev.path ?? "")"
        case "done":
            if let r = ev.report {
                return "скан: проверено \(r.scannedCount), угроз \(r.threatsCount), \(Fmt.seconds(r.secondsValue))"
            }
            return "скан завершён"
        case "scan":
            return "скан \(ev.path ?? "")"
        case "action":
            return "действие: \(ev.act ?? "?") · \(ev.target ?? "")"
        case "task_submit":
            return "задача \(ev.task_id ?? "?") поставлена · \(ev.path ?? "")"
        case "task_done":
            return "задача \(ev.task_id ?? "?") завершена"
        default:
            return ev.kind
        }
    }

    private var extra: String? {
        if ev.ev == "verdict" {
            let sha = ev.sha256 ?? ""
            let eng = ev.engine ?? ""
            return (eng.isEmpty ? "" : "движок: \(eng) · ") + "sha256: \(Fmt.short(sha, 16))"
        }
        if let e = ev.error, !e.isEmpty { return "ошибка: \(e)" }
        return nil
    }
}
