import SwiftUI

/// История: последние вердикты из журнала событий с поиском по пути и хэшу.
struct HistoryView: View {
    @EnvironmentObject var store: ShavStore
    @State private var query = ""

    private var verdicts: [DaemonEvent] {
        Array(store.events.filter { $0.ev == "verdict" }.reversed())
    }

    private var filtered: [DaemonEvent] {
        let q = query.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        if q.isEmpty { return verdicts }
        return verdicts.filter {
            ($0.path ?? "").lowercased().contains(q) || ($0.sha256 ?? "").lowercased().contains(q)
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack {
                Text("История вердиктов").font(.title2.weight(.semibold))
                Spacer()
                TextField("поиск: путь или sha256", text: $query)
                    .textFieldStyle(RoundedBorderTextFieldStyle())
                    .frame(width: 260)
            }
            .padding(.horizontal, 20)
            .padding(.top, 16)
            .padding(.bottom, 8)

            if !store.daemonOnline {
                NoticeBar(text: "Демон недоступен — история недоступна")
                    .padding(.horizontal, 20)
            } else if filtered.isEmpty {
                Text(verdicts.isEmpty ? "Вердиктов пока нет" : "Ничего не найдено по запросу")
                    .font(.callout).foregroundColor(.secondary)
                    .padding(20)
                Spacer()
            } else {
                List(filtered) { ev in
                    HStack(alignment: .top, spacing: 8) {
                        Text(Fmt.clock(ev.ts)).font(.caption.monospaced()).foregroundColor(.secondary)
                        TagBadge(text: ev.verdict ?? "?",
                                 color: (ev.verdict ?? "") == "threat" ? .red : .green)
                        VStack(alignment: .leading) {
                            Text(ev.path ?? "—").font(.callout).lineLimit(2)
                            Text("движок: \(ev.engine ?? "—") · sha256: \(Fmt.short(ev.sha256, 20))")
                                .font(.caption).foregroundColor(.secondary)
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
