import SwiftUI

/// Паспорт файла: история вердиктов и доверие по sha256/md5 через демон.
struct PassportView: View {
    @EnvironmentObject var store: ShavStore
    @State private var hash: String = ""

    private var lastVerdictSha: String? {
        store.events.reversed().first(where: { $0.ev == "verdict" && !($0.sha256 ?? "").isEmpty })?.sha256
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                Text("Паспорт файла").font(.title2.weight(.semibold))
                Text("Введите sha256 (64 hex) или md5 (32 hex). История записывается демоном при сканировании.")
                    .font(.callout).foregroundColor(.secondary)
                HStack {
                    TextField("sha256 или md5", text: $hash)
                        .textFieldStyle(RoundedBorderTextFieldStyle())
                    if let s = lastVerdictSha {
                        Button("Последний вердикт") { hash = s }
                    }
                    Button("Открыть паспорт") { Task { await store.loadPassport(hash: hash) } }
                        .disabled(store.passportLoading)
                    if store.passportLoading { ProgressView().controlSize(.small) }
                }
                if !store.passportError.isEmpty {
                    NoticeBar(text: store.passportError)
                }
                if let p = store.passport {
                    passportCard(p)
                }
            }
            .padding(20)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .navigationTitle("Паспорт")
    }

    @ViewBuilder
    private func passportCard(_ p: FileHistory) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            VStack(alignment: .leading, spacing: 4) {
                Text("Идентификатор").font(.headline)
                KVRow(key: "хэш", value: p.sha256 ?? "—")
                KVRow(key: "вид", value: p.id_kind ?? "—")
                KVRow(key: "впервые", value: Fmt.ts(p.first_seen))
                KVRow(key: "последний раз", value: Fmt.ts(p.last_seen))
                KVRow(key: "изменений", value: "\(p.changes ?? 0)")
                HStack {
                    Text("доверие").foregroundColor(.secondary)
                    Spacer()
                    TagBadge(text: p.trust ?? "unknown",
                             color: (p.trust ?? "") == "trusted" ? .green : .gray)
                }
            }
            .padding(12)
            .background(Color.gray.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))

            let verdicts = p.verdicts ?? []
            VStack(alignment: .leading, spacing: 6) {
                Text("Вердикты (\(verdicts.count))").font(.headline)
                if verdicts.isEmpty {
                    Text("Вердиктов нет").font(.callout).foregroundColor(.secondary)
                } else {
                    ForEach(Array(verdicts.enumerated()), id: \.offset) { _, v in
                        HStack(alignment: .top, spacing: 8) {
                            Text(Fmt.clock(v.ts)).font(.caption.monospaced()).foregroundColor(.secondary)
                            TagBadge(text: v.verdict ?? "?",
                                     color: (v.verdict ?? "") == "threat" ? .red : .green)
                            VStack(alignment: .leading) {
                                Text("\(v.engine ?? "?") · score \(v.score ?? 0)").font(.callout)
                                if let sigs = v.signatures, !sigs.isEmpty {
                                    Text(sigs.joined(separator: ", ")).font(.caption).foregroundColor(.secondary)
                                }
                                Text(v.path ?? "").font(.caption).foregroundColor(.secondary).lineLimit(2)
                            }
                            Spacer()
                        }
                    }
                }
            }
            .padding(12)
            .background(Color.gray.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))
        }
    }
}
