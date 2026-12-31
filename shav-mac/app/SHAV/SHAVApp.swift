import SwiftUI
import AppKit

/// Делегат приложения: строка меню (M3.5), уведомления, возврат окна.
final class AppDelegate: NSObject, NSApplicationDelegate {
    let menuBar = MenuBarController()

    func applicationDidFinishLaunching(_ notification: Notification) {
        Notifications.shared.configure()
        menuBar.install()
        menuBar.startRefresh()
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        if !flag {
            for w in NSApp.windows where w.canBecomeMain {
                w.makeKeyAndOrderFront(nil)
            }
        }
        return true
    }

    /// Остановить встроенный Python-канал (serve-процесс ядра) при выходе.
    func applicationWillTerminate(_ notification: Notification) {
        ShavBridge.shared.terminatePython()
    }
}

/// Точка входа: главное окно (12 страниц) и окно настроек (⌘,).
/// Имя файла сохранено от шаблона Xcode (SHAVApp.swift); тип — ShavApp.
@main
struct ShavApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) var appDelegate
    @StateObject private var store = ShavStore.shared

    var body: some Scene {
        WindowGroup {
            ContentView()
                .environmentObject(store)
                .frame(minWidth: 880, minHeight: 560)
        }
        Settings {
            SettingsView()
                .environmentObject(store)
        }
    }
}
