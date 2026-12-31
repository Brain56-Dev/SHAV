import SwiftUI

/// Форматирование дат, длительностей и хэшей в интерфейсе.
enum Fmt {
    static let timeOnly: DateFormatter = {
        let f = DateFormatter()
        f.dateFormat = "HH:mm:ss"
        return f
    }()

    static let dateTime: DateFormatter = {
        let f = DateFormatter()
        f.dateFormat = "dd.MM.yyyy HH:mm:ss"
        return f
    }()

    static func ts(_ v: Double?) -> String {
        guard let v = v else { return "—" }
        return dateTime.string(from: Date(timeIntervalSince1970: v))
    }

    static func clock(_ v: Double?) -> String {
        guard let v = v else { return "—" }
        return timeOnly.string(from: Date(timeIntervalSince1970: v))
    }

    static func uptime(_ sec: Int) -> String {
        if sec < 60 { return "\(sec) с" }
        if sec < 3600 { return "\(sec / 60) мин" }
        return "\(sec / 3600) ч \((sec % 3600) / 60) мин"
    }

    static func short(_ s: String?, _ n: Int = 12) -> String {
        let t = s ?? ""
        if t.count <= n { return t }
        return String(t.prefix(n)) + "…"
    }

    static func seconds(_ s: Double) -> String {
        return String(format: "%.2f с", s)
    }
}

/// Цвет и подпись серьёзности находки.
func severityColor(_ sev: String?) -> Color {
    switch (sev ?? "").lowercased() {
    case "critical": return .purple
    case "high": return .red
    case "medium": return .orange
    case "low": return .yellow
    default: return .gray
    }
}

/// Небольшой цветной бейдж.
struct TagBadge: View {
    let text: String
    let color: Color

    var body: some View {
        Text(text)
            .font(.caption.weight(.semibold))
            .padding(.horizontal, 6)
            .padding(.vertical, 2)
            .background(color.opacity(0.18), in: Capsule())
            .foregroundColor(color)
    }
}

/// Строка «подпись — значение» для карточек.
struct KVRow: View {
    let key: String
    let value: String

    var body: some View {
        HStack(alignment: .top) {
            Text(key).foregroundColor(.secondary)
            Spacer(minLength: 12)
            Text(value).multilineTextAlignment(.trailing).textSelection(.enabled)
        }
        .font(.callout)
    }
}

/// Ошибка/предупреждение в интерфейсе.
struct NoticeBar: View {
    let text: String
    var color: Color = .orange

    var body: some View {
        HStack(alignment: .top, spacing: 6) {
            Image(systemName: "exclamationmark.triangle")
            Text(text).font(.callout)
        }
        .foregroundColor(color)
        .padding(8)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(color.opacity(0.1), in: RoundedRectangle(cornerRadius: 8))
    }
}
