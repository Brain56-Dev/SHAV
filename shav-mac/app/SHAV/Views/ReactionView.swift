import SwiftUI

/// Реакция на находки: карантин, доверие и undo для выбранного объекта.
struct ReactionView: View {
    @EnvironmentObject var store: ShavStore
    @State private var target: String = ""

    private var verdicts: [DaemonEvent] {
        Array(store.events.filter { $0.ev == "verdict" }.reversed().prefix(20))
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                Text("Реакция").font(.title2.weight(.semibold))
                VStack(alignment: .leading, spacing: 8) {
                    TextField("путь файла или sha256", text: $target)
                        .textFieldStyle(RoundedBorderTextFieldStyle())
                    HStack {
                        Button("Карантин") { Task { await store.performAction("quarantine", target: target) } }
                        Button("Доверять") { Task { await store.performAction("trust", target: target) } }
                        Button("Отменить (undo)") { Task { await store.performAction("undo", target: target) } }
                        if store.actionBusy { ProgressView().controlSize(.small) }
                    }
                    .disabled(store.actionBusy)
                    if !store.actionMessage.isEmpty {
                        NoticeBar(text: store.actionMessage,
                                  color: store.actionMessage.contains("выполнено") || store.actionMessage.contains("доверенным") || store.actionMessage.contains("восстановлен") ? .green : .orange)
                    }
                }
                .padding(12)
                .background(Color.gray.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))

                VStack(alignment: .leading, spacing: 6) {
                    Text("Последние вердикты").font(.headline)
                    if verdicts.isEmpty {
                        Text("Вердиктов нет").font(.callout).foregroundColor(.secondary)
                    } else {
                        ForEach(verdicts) { ev in
                            HStack(alignment: .top, spacing: 8) {
                                TagBadge(text: ev.verdict ?? "?",
                                         color: (ev.verdict ?? "") == "threat" ? .red : .green)
                                VStack(alignment: .leading) {
                                    Text(ev.path ?? "—").font(.callout).lineLimit(1)
                                    Text(Fmt.short(ev.sha256, 16)).font(.caption.monospaced()).foregroundColor(.secondary)
                                }
                                Spacer()
                                Button("В поле") {
                                    target = (ev.path ?? "").isEmpty ? (ev.sha256 ?? "") : (ev.path ?? "")
                                }
                                .buttonStyle(.borderless)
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
        .navigationTitle("Реакция")
    }
}
