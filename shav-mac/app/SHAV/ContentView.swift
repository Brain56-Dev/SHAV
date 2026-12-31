import SwiftUI

/// Пункт сайдбара.
struct SidebarPage: Identifiable, Hashable {
    let id: String
    let title: String
    let icon: String
}

/// Страницы macOS-порта: 12 страниц паритета GTK4 6.1.1 + «Сканирование»
/// (как в GTK 6.3), без изменения Linux.
enum SidebarPages {
    static let all: [SidebarPage] = [
        SidebarPage(id: "dashboard", title: "Дашборд", icon: "gauge"),
        SidebarPage(id: "scan", title: "Сканирование", icon: "magnifyingglass"),
        SidebarPage(id: "camera", title: "Камера", icon: "video"),
        SidebarPage(id: "passport", title: "Паспорт", icon: "doc.text.magnifyingglass"),
        SidebarPage(id: "anatomy", title: "Анатомия", icon: "waveform.path.ecg"),
        SidebarPage(id: "quarantine", title: "Карантин", icon: "lock.square"),
        SidebarPage(id: "reaction", title: "Реакция", icon: "bolt"),
        SidebarPage(id: "engines", title: "Движки", icon: "cpu"),
        SidebarPage(id: "plugins", title: "Плагины", icon: "puzzlepiece"),
        SidebarPage(id: "history", title: "История", icon: "clock.arrow.circlepath"),
        SidebarPage(id: "settings", title: "Настройки", icon: "gearshape"),
        SidebarPage(id: "about", title: "О программе", icon: "info.circle"),
        SidebarPage(id: "trap", title: "Ловушка", icon: "shield.lefthalf.filled")
    ]
}

/// Корневое представление: сайдбар на NavigationLink + List (macOS 12, без
/// NavigationSplitView) и 12 страниц справа.
struct ContentView: View {
    @EnvironmentObject var store: ShavStore
    // SHAV_START_PAGE — страница при старте (по умолчанию «dashboard»);
    // используется для проверки, что каждая из 12 страниц открывается.
    @State private var selection: String? =
        ProcessInfo.processInfo.environment["SHAV_START_PAGE"] ?? "dashboard"

    var body: some View {
        NavigationView {
            List {
                ForEach(SidebarPages.all) { p in
                    NavigationLink(destination: page(for: p.id), tag: p.id, selection: $selection) {
                        Label(p.title, systemImage: p.icon)
                    }
                }
            }
            .listStyle(SidebarListStyle())
            .frame(minWidth: 200, idealWidth: 215, maxWidth: 260)
        }
        .onReceive(NotificationCenter.default.publisher(for: .shavOpenAnatomy)) { _ in
            selection = "anatomy"
        }
        .onReceive(NotificationCenter.default.publisher(for: .shavOpenQuarantine)) { _ in
            selection = "quarantine"
        }
        .onReceive(NotificationCenter.default.publisher(for: .shavOpenScan)) { _ in
            selection = "scan"
        }
        .onReceive(NotificationCenter.default.publisher(for: .shavOpenEngines)) { _ in
            selection = "engines"
        }
    }

    @ViewBuilder
    func page(for id: String) -> some View {
        switch id {
        case "dashboard": DashboardView()
        case "scan": ScanView()
        case "camera": CameraView()
        case "passport": PassportView()
        case "anatomy": AnatomyView()
        case "quarantine": QuarantineView()
        case "reaction": ReactionView()
        case "engines": EnginesView()
        case "plugins": PluginsView()
        case "history": HistoryView()
        case "settings": SettingsView()
        case "about": AboutView()
        case "trap": TrapView()
        default: DashboardView()
        }
    }
}
