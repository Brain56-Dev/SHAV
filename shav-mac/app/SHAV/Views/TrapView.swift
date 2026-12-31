import SwiftUI

/// Ловушка: проверка движка безвредной тестовой строкой EICAR во временном
/// каталоге (каталог и файл удаляются после прогона).
struct TrapView: View {
    @EnvironmentObject var store: ShavStore
    @State private var running = false
    @State private var result: String = ""
    @State private var log: [String] = []

    private let eicar = "X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                Text("Ловушка").font(.title2.weight(.semibold))
                Text("Создаёт во временном каталоге безвредный тестовый файл EICAR и запускает скан через демон. Файл удаляется после проверки.")
                    .font(.callout).foregroundColor(.secondary)
                HStack {
                    Button(running ? "Проверка…" : "Запустить ловушку") {
                        Task { await runTrap() }
                    }
                    .disabled(running || !store.daemonOnline)
                    if running { ProgressView().controlSize(.small) }
                    if !store.daemonOnline {
                        Text("демон недоступен").font(.caption).foregroundColor(.orange)
                    }
                }
                if !result.isEmpty {
                    NoticeBar(text: result,
                              color: result.hasPrefix("Найдено") ? .green : .orange)
                }
                if !log.isEmpty {
                    VStack(alignment: .leading, spacing: 2) {
                        ForEach(Array(log.enumerated()), id: \.offset) { _, line in
                            Text(line).font(.caption.monospaced()).foregroundColor(.secondary)
                        }
                    }
                    .padding(10)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(Color.gray.opacity(0.08), in: RoundedRectangle(cornerRadius: 8))
                }
            }
            .padding(20)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .navigationTitle("Ловушка")
    }

    private func runTrap() async {
        running = true
        result = ""
        log = []
        let tmp = NSTemporaryDirectory() + "shav-trap-\(UUID().uuidString)"
        try? FileManager.default.createDirectory(atPath: tmp, withIntermediateDirectories: true)
        let file = tmp + "/eicar-test.txt"
        let created = FileManager.default.createFile(atPath: file, contents: Data(eicar.utf8))
        log.append("файл: \(file)")
        log.append("создан: \(created ? "да" : "нет")")
        let t0 = Date()
        await store.runScan(path: tmp)
        let dt = Date().timeIntervalSince(t0)
        if !store.scanError.isEmpty {
            result = "Ошибка скана: \(store.scanError)"
            log.append(result)
        } else {
            let rep = store.scanResponse?.report
            let threats = rep?.threatsCount ?? 0
            let names = rep?.findingsList.map { $0.name ?? "?" } ?? []
            if threats > 0 {
                result = "Найдено: \(threats) (\(names.joined(separator: ", "))) · за \(String(format: "%.2f", dt)) с"
            } else {
                result = "Угроз не найдено — проверьте настройки движка"
            }
            log.append(result)
        }
        try? FileManager.default.removeItem(atPath: tmp)
        log.append("временный каталог удалён")
        running = false
    }
}
