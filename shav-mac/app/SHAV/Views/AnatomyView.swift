import SwiftUI

/// Анатомия: находки последнего скана с живым слайдером порога серьёзности.
struct AnatomyView: View {
    @EnvironmentObject var store: ShavStore
    @State private var threshold: Double = 0.0

    private var all: [Finding] { store.scanResponse?.report?.findingsList ?? [] }
    private var filtered: [Finding] { all.filter { $0.weight >= threshold } }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Анатомия находок").font(.title2.weight(.semibold))
            if all.isEmpty {
                Text("Находок нет: выполните скан (например, на странице «Ловушка» или через shav scan).")
                    .font(.callout).foregroundColor(.secondary)
                Spacer()
            } else {
                VStack(alignment: .leading, spacing: 4) {
                    Text("Порог серьёзности: \(Int((threshold * 100).rounded()))%")
                        .font(.callout)
                    Slider(value: $threshold, in: 0...1, step: 0.05)
                    Text("Показано \(filtered.count) из \(all.count) · скан: \(store.lastScanPath)")
                        .font(.caption).foregroundColor(.secondary)
                }
                .padding(12)
                .background(Color.gray.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))

                List(filtered) { f in
                    HStack(alignment: .top, spacing: 8) {
                        TagBadge(text: (f.severity ?? "—").uppercased(), color: severityColor(f.severity))
                        VStack(alignment: .leading, spacing: 2) {
                            Text(f.name ?? "—").font(.callout.weight(.medium))
                            Text(f.path ?? "").font(.caption).foregroundColor(.secondary)
                            HStack(spacing: 8) {
                                if let r = f.rule_id { Text(r).font(.caption.monospaced()) }
                                if let d = f.detail { Text("· \(d)").font(.caption) }
                                if let t = f.type { Text("· \(t)").font(.caption) }
                            }
                            .foregroundColor(.secondary)
                        }
                        Spacer()
                    }
                }
            }
        }
        .padding(20)
        .navigationTitle("Анатомия")
    }
}
