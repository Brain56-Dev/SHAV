import SwiftUI

/// Карантин: записи SHAV (журнал действий демона) и системная метка macOS
/// `com.apple.quarantine` (через URLResourceValues.quarantineProperties).
/// Системная метка и запись SHAV — разные вещи, страница их не отождествляет.
struct QuarantineView: View {
    @EnvironmentObject var store: ShavStore
    @State private var labelPath: String = ""
    @State private var label: QuarantineLabel?
    @State private var labelMessage: String = ""

    private var quarantines: [DaemonEvent] {
        Array(store.events.filter { $0.ev == "action" && $0.act == "quarantine" }.reversed())
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                Text("Карантин").font(.title2.weight(.semibold))

                VStack(alignment: .leading, spacing: 8) {
                    Text("Записи SHAV").font(.headline)
                    if quarantines.isEmpty {
                        Text("Записей о карантине в журнале действий нет")
                            .font(.callout).foregroundColor(.secondary)
                    } else {
                        ForEach(quarantines) { ev in
                            HStack {
                                Text(Fmt.clock(ev.ts)).font(.caption.monospaced()).foregroundColor(.secondary)
                                Text(ev.target ?? "—").font(.callout).lineLimit(1)
                                Spacer()
                                Button("Откатить (undo)") {
                                    Task { await store.performAction("undo", target: ev.target ?? "") }
                                }
                                .disabled(store.actionBusy)
                            }
                        }
                    }
                    if !store.actionMessage.isEmpty {
                        Text(store.actionMessage).font(.caption).foregroundColor(.secondary)
                    }
                }
                .padding(12)
                .background(Color.gray.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))

                VStack(alignment: .leading, spacing: 8) {
                    Text("Системная метка macOS (com.apple.quarantine)").font(.headline)
                    Text("Метку ставит сама macOS; SHAV её не путает со своими записями. Проверять только на выделенных файлах.")
                        .font(.caption).foregroundColor(.secondary)
                    HStack {
                        TextField("путь к файлу", text: $labelPath)
                            .textFieldStyle(RoundedBorderTextFieldStyle())
                        Button("Проверить метку") { checkLabel() }
                        Button("Поставить метку") { setLabel() }
                        Button("Снять метку") { clearLabel() }
                    }
                    if let l = label {
                        Text(l.summary).font(.callout)
                        if l.present {
                            ForEach(Array(l.rows.enumerated()), id: \.offset) { _, r in
                                KVRow(key: r.key, value: r.value)
                            }
                        }
                    }
                    if !labelMessage.isEmpty {
                        Text(labelMessage).font(.caption).foregroundColor(.secondary)
                    }
                }
                .padding(12)
                .background(Color.gray.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))
            }
            .padding(20)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .navigationTitle("Карантин")
    }

    private func checkLabel() {
        let p = labelPath.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !p.isEmpty else { labelMessage = "укажите путь"; return }
        label = QuarantineMeta.read(path: p)
        labelMessage = label?.present == true ? "" : "метки нет"
    }

    private func setLabel() {
        let p = labelPath.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !p.isEmpty else { labelMessage = "укажите путь"; return }
        // Обратимая операция: значение можно прочитать и снять (removeRaw).
        let value = "0081;\(UInt64(Date().timeIntervalSince1970));SHAV;\(UUID().uuidString)"
        if let err = QuarantineMeta.writeRaw(path: p, value: value) {
            labelMessage = "не удалось поставить метку: \(err)"
        } else {
            labelMessage = "метка поставлена (для контролируемого файла)"
            label = QuarantineMeta.read(path: p)
        }
    }

    private func clearLabel() {
        let p = labelPath.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !p.isEmpty else { labelMessage = "укажите путь"; return }
        if let err = QuarantineMeta.removeRaw(path: p) {
            labelMessage = "не удалось снять метку: \(err)"
        } else {
            labelMessage = "метка снята"
            label = QuarantineMeta.read(path: p)
        }
    }
}
