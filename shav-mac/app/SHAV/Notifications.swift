import Foundation
import AppKit
import UserNotifications

/// Уведомления macOS (M3.5): UNUserNotificationCenter вместо notify-send.
/// Категория «SHAV_VERDICT» с кнопками «Карантин», «Доверять», «Открыть анатомию».
/// Отказ в разрешении не ломает основное окно: статус показывается в настройках.
final class Notifications: NSObject, UNUserNotificationCenterDelegate {
    static let shared = Notifications()

    static let categoryId = "SHAV_VERDICT"
    static let actionQuarantine = "SHAV_QUARANTINE"
    static let actionTrust = "SHAV_TRUST"
    static let actionAnatomy = "SHAV_ANATOMY"

    /// Последний известный отказ/ошибка (для страницы настроек).
    private(set) var denied = false
    private(set) var lastError = ""
    private var configured = false

    /// Регистрация делегата и категорий. Вызывается при старте приложения.
    func configure() {
        guard !configured else { return }
        configured = true
        let center = UNUserNotificationCenter.current()
        center.delegate = self
        let q = UNNotificationAction(identifier: Self.actionQuarantine, title: "Карантин", options: [.destructive])
        let t = UNNotificationAction(identifier: Self.actionTrust, title: "Доверять", options: [])
        let a = UNNotificationAction(identifier: Self.actionAnatomy, title: "Открыть анатомию", options: [.foreground])
        let cat = UNNotificationCategory(identifier: Self.categoryId, actions: [q, t, a],
                                         intentIdentifiers: [], options: [])
        center.setNotificationCategories([cat])
    }

    /// Запросить разрешение. Результат — в denied/lastError, необязательный колбэк.
    func requestAuthorization(_ done: ((Bool) -> Void)? = nil) {
        configure()
        UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound]) { granted, err in
            DispatchQueue.main.async {
                self.denied = !granted
                self.lastError = err?.localizedDescription ?? ""
                done?(granted)
            }
        }
    }

    /// Уведомление о находках скана. Без находок уведомление не создаётся.
    func notifyFindings(path: String, report: ScanReport) {
        let threats = report.threatsCount
        guard threats > 0 else { return }
        configure()
        let content = UNMutableNotificationContent()
        content.title = "SHAV: находки — \(threats)"
        var names: [String] = []
        var firstPath = path
        for f in report.findingsList {
            if let n = f.name, !n.isEmpty, !names.contains(n) { names.append(n) }
            if let p = f.path, !p.isEmpty { firstPath = p }
        }
        content.body = (names.isEmpty ? "Обнаружены угрозы" : names.joined(separator: ", "))
            + " · " + firstPath
        content.sound = .default
        content.categoryIdentifier = Self.categoryId
        content.userInfo = ["path": firstPath, "scanPath": path]
        let req = UNNotificationRequest(identifier: "shav-\(UUID().uuidString)",
                                        content: content, trigger: nil)
        UNUserNotificationCenter.current().add(req) { err in
            if let err = err {
                DispatchQueue.main.async { self.lastError = err.localizedDescription }
            }
        }
    }

    // MARK: UNUserNotificationCenterDelegate

    func userNotificationCenter(_ center: UNUserNotificationCenter,
                                didReceive response: UNNotificationResponse,
                                withCompletionHandler completionHandler: @escaping () -> Void) {
        let info = response.notification.request.content.userInfo
        let path = (info["path"] as? String) ?? ""
        let store = ShavStore.shared
        switch response.actionIdentifier {
        case Self.actionQuarantine:
            // Действие выполняется без открытия главного окна.
            if !path.isEmpty {
                Task { await store.performAction("quarantine", target: path) }
            }
        case Self.actionTrust:
            // Доверие ведётся по sha256: считаем хэш файла и помечаем доверенным.
            if !path.isEmpty {
                if let sha = QuarantineMeta.sha256Hex(ofFile: path) {
                    Task { await store.performAction("trust", target: sha) }
                } else {
                    Task {
                        await store.onMain {
                            store.actionMessage = "trust: не удалось прочитать файл \(path)"
                        }
                    }
                }
            }
        case Self.actionAnatomy:
            NotificationCenter.default.post(name: .shavOpenAnatomy, object: nil)
            NSApp.activate(ignoringOtherApps: true)
            for w in NSApp.windows where w.canBecomeMain { w.makeKeyAndOrderFront(nil) }
        default:
            break
        }
        completionHandler()
    }

    func userNotificationCenter(_ center: UNUserNotificationCenter,
                                willPresent notification: UNNotification,
                                withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void) {
        completionHandler([.banner, .sound])
    }
}

extension Notification.Name {
    /// Показать страницу «Анатомия» в главном окне (из уведомления или строки меню).
    static let shavOpenAnatomy = Notification.Name("shav.openAnatomy")
    /// Показать страницу «Карантин».
    static let shavOpenQuarantine = Notification.Name("shav.openQuarantine")
    /// Показать страницу «Сканирование».
    static let shavOpenScan = Notification.Name("shav.openScan")
    /// Показать страницу «Движки».
    static let shavOpenEngines = Notification.Name("shav.openEngines")
}
