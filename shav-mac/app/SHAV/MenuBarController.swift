import AppKit
import SwiftUI
import Combine

/// Строка меню (M3.5): NSStatusItem + NSPopover с живым статусом и краткой
/// сводкой. Пока данных от демона нет, успешный статус не показывается.
final class MenuBarController: NSObject {
    private var statusItem: NSStatusItem?
    private var popover: NSPopover?
    private let store = ShavStore.shared
    private var timer: Timer?
    private var cancellables: Set<AnyCancellable> = []

    func install() {
        let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        item.button?.target = self
        item.button?.action = #selector(togglePopover(_:))
        item.button?.toolTip = "SHAV"
        statusItem = item

        let pop = NSPopover()
        pop.behavior = .transient
        pop.contentViewController = NSHostingController(rootView: MenuBarView().environmentObject(store))
        popover = pop

        store.$daemonOnline.sink { [weak self] _ in self?.updateIcon() }.store(in: &cancellables)
        store.$stats.sink { [weak self] _ in self?.updateIcon() }.store(in: &cancellables)
        updateIcon()
    }

    /// Живое обновление: раз в 5 секунд (демон может появиться или пропасть).
    func startRefresh() {
        let t = Timer(timeInterval: 5, repeats: true) { [weak self] _ in
            guard let self = self else { return }
            Task { await self.store.refresh() }
        }
        RunLoop.main.add(t, forMode: .common)
        timer = t
        Task { await store.refresh() }
    }

    /// Иконка отражает ФАКТИЧЕСКОЕ состояние: нет данных — не «щит».
    func updateIcon() {
        let name: String
        if !store.daemonOnline {
            name = "shield.slash"
        } else if (store.stats?.threats ?? 0) > 0 {
            name = "exclamationmark.shield"
        } else {
            name = "shield.lefthalf.filled"
        }
        let img = NSImage(systemSymbolName: name, accessibilityDescription: "SHAV")
        img?.isTemplate = true
        statusItem?.button?.image = img
    }

    @objc func togglePopover(_ sender: Any?) {
        guard let pop = popover, let button = statusItem?.button else { return }
        if pop.isShown {
            pop.performClose(sender)
        } else {
            pop.show(relativeTo: button.bounds, of: button, preferredEdge: .minY)
            pop.contentViewController?.view.window?.makeKey()
            NSApp.activate(ignoringOtherApps: true)
        }
    }
}

/// Содержимое поповера строки меню.
struct MenuBarView: View {
    @EnvironmentObject var store: ShavStore

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 6) {
                Image(systemName: store.daemonOnline ? "shield.lefthalf.filled" : "shield.slash")
                Text("SHAV").font(.headline)
                Spacer()
            }
            if store.daemonOnline, let s = store.stats {
                Text("Демон работает · v\(store.daemonVersion) · pid \(store.daemonPid)")
                    .font(.callout)
                Text("Вердиктов: \(s.verdicts) · угроз: \(s.threats) · файлов: \(s.files)")
                    .font(.callout)
                Text("Событий: \(s.events) · работает \(s.uptime_s / 60) мин")
                    .font(.caption).foregroundColor(.secondary)
            } else {
                Text("Демон недоступен — данных нет")
                    .font(.callout).foregroundColor(.orange)
                if !store.errorText.isEmpty {
                    Text(store.errorText).font(.caption).foregroundColor(.secondary)
                }
            }
            Divider()
            HStack {
                Button("Обновить") { Task { await store.refresh() } }
                Button("Открыть окно") { openMainWindow() }
                Spacer()
                Button("Выйти") { NSApp.terminate(nil) }
            }
            .buttonStyle(.borderless)
        }
        .padding(12)
        .frame(width: 320)
    }

    private func openMainWindow() {
        NSApp.activate(ignoringOtherApps: true)
        var found = false
        for w in NSApp.windows where w.canBecomeMain {
            let ident = w.identifier?.rawValue.lowercased() ?? ""
            if ident.contains("settings") || ident.contains("preferences") { continue }
            w.makeKeyAndOrderFront(nil)
            found = true
        }
        if !found {
            for w in NSApp.windows where w.title.contains("SHAV") {
                w.makeKeyAndOrderFront(nil)
            }
        }
    }
}
