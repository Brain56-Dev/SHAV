import Foundation
import Combine

/// Запуск коротких системных команд (launchctl, CLI shav) для кнопок управления.
enum Shell {
    struct Result {
        let code: Int32
        let out: String
        let err: String
    }

    static func run(_ path: String, _ args: [String], timeout: TimeInterval = 10) -> Result {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: path)
        p.arguments = args
        let outPipe = Pipe()
        let errPipe = Pipe()
        p.standardOutput = outPipe
        p.standardError = errPipe
        let sem = DispatchSemaphore(value: 0)
        p.terminationHandler = { _ in sem.signal() }
        do { try p.run() } catch {
            return Result(code: -1, out: "", err: error.localizedDescription)
        }
        if sem.wait(timeout: .now() + timeout) == .timedOut {
            p.terminate()
            return Result(code: -2, out: "", err: "таймаут команды")
        }
        let outData = outPipe.fileHandleForReading.readDataToEndOfFile()
        let errData = errPipe.fileHandleForReading.readDataToEndOfFile()
        return Result(code: p.terminationStatus,
                      out: String(data: outData, encoding: .utf8) ?? "",
                      err: String(data: errData, encoding: .utf8) ?? "")
    }

    /// Кандидаты на CLI shav: SHAV_CLI, SHAV_HOME/shav, ~/.local/bin/shav, …
    static func shavCandidates() -> [String] {
        var list: [String] = []
        let env = ProcessInfo.processInfo.environment
        if let s = env["SHAV_CLI"], !s.isEmpty { list.append(s) }
        if let h = env["SHAV_HOME"], !h.isEmpty { list.append(h + "/shav") }
        list.append(NSHomeDirectory() + "/.local/bin/shav")
        list.append("/usr/local/bin/shav")
        list.append("/opt/homebrew/bin/shav")
        return list.filter { FileManager.default.isExecutableFile(atPath: $0) }
    }
}

/// Состояние приложения: одно на главное окно, строку меню и уведомления.
final class ShavStore: ObservableObject {
    static let shared = ShavStore()

    // Демон
    @Published var daemonOnline = false
    @Published var daemonVersion = ""
    @Published var daemonProto = 0
    @Published var daemonCaps: [String] = []
    @Published var daemonPid = 0
    @Published var stats: DaemonStats?
    @Published var events: [DaemonEvent] = []
    @Published var tasks: [DaemonTask] = []
    @Published var errorText = ""
    @Published var refreshing = false

    // Канал
    @Published var channel: ShavChannel
    @Published var channelNote: String
    @Published var socketPath: String

    // Скан
    @Published var scanRunning = false
    @Published var scanResponse: ScanResponse?
    @Published var scanError = ""
    @Published var lastScanPath = ""

    // Паспорт файла
    @Published var passport: FileHistory?
    @Published var passportError = ""
    @Published var passportLoading = false

    // Действия (реакция, карантин)
    @Published var actionBusy = false
    @Published var actionMessage = ""

    private var bridge: ShavBridge { ShavBridge.shared }

    init() {
        channel = ShavBridge.shared.channel
        channelNote = ShavBridge.shared.channelNote
        socketPath = ShavBridge.shared.socket.path
    }

    // MARK: Обновление

    /// Статус демона, статистика, лента событий, задачи. При недоступности
    /// демона данные сбрасываются: «нет данных» не показывается как «чисто».
    func refresh() async {
        await onMain { self.refreshing = true }
        do {
            let ping = try await bridge.ping()
            let st = try await bridge.stats()
            let evs = try await bridge.events(limit: 200)
            let tks = (try? await bridge.taskList()) ?? []
            await onMain {
                self.daemonOnline = (ping.ok ?? false)
                self.daemonVersion = ping.version ?? ""
                self.daemonProto = ping.proto ?? 0
                self.daemonCaps = ping.caps ?? []
                self.daemonPid = ping.pid ?? 0
                self.stats = st
                self.events = evs
                self.tasks = tks
                self.errorText = ""
                self.refreshing = false
            }
        } catch {
            await onMain {
                self.daemonOnline = false
                self.stats = nil
                self.events = []
                self.tasks = []
                self.errorText = Self.describe(error)
                self.refreshing = false
            }
        }
    }

    // MARK: Скан

    func runScan(path: String) async {
        let p = path.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !p.isEmpty else {
            await onMain { self.scanError = "укажите путь для сканирования" }
            return
        }
        await onMain {
            self.scanRunning = true
            self.scanError = ""
            self.lastScanPath = p
        }
        do {
            let resp = try await bridge.scan(path: p)
            await onMain {
                self.scanResponse = resp
                self.scanRunning = false
            }
            await refresh()
            if let rep = resp.report, rep.threatsCount > 0 {
                Notifications.shared.notifyFindings(path: p, report: rep)
            }
        } catch {
            await onMain {
                self.scanRunning = false
                self.scanError = Self.describe(error)
            }
        }
    }

    // MARK: Паспорт

    func loadPassport(hash: String) async {
        let h = hash.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        guard !h.isEmpty else {
            await onMain { self.passportError = "укажите sha256 или md5" }
            return
        }
        await onMain {
            self.passportLoading = true
            self.passportError = ""
            self.passport = nil
        }
        do {
            let info = try await bridge.history(sha256: h)
            await onMain {
                self.passportLoading = false
                if let e = info.error, !e.isEmpty {
                    self.passportError = e
                } else {
                    self.passport = info
                }
            }
        } catch {
            await onMain {
                self.passportLoading = false
                self.passportError = Self.describe(error)
            }
        }
    }

    // MARK: Действия

    func performAction(_ act: String, target: String) async {
        let t = target.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !t.isEmpty else {
            await onMain { self.actionMessage = "\(act): не указан объект" }
            return
        }
        await onMain {
            self.actionBusy = true
            self.actionMessage = "\(act): выполняется…"
        }
        do {
            let r = try await bridge.action(act, target: t)
            let ok = r.ok ?? false
            let msg: String
            if ok {
                if act == "undo" && (r.restored ?? false) { msg = "undo: файл восстановлен из карантина" }
                else if act == "trust" { msg = "trust: файл помечен доверенным" }
                else { msg = "\(act): выполнено" }
            } else {
                msg = "\(act): \(r.error ?? "не выполнено")"
            }
            await onMain {
                self.actionBusy = false
                self.actionMessage = msg
            }
            if ok { await refresh() }
        } catch {
            await onMain {
                self.actionBusy = false
                self.actionMessage = "\(act): \(Self.describe(error))"
            }
        }
    }

    // MARK: Управление демоном

    func startDaemon() async {
        await onMain { self.actionMessage = "запуск демона…" }
        let uid = getuid()
        let r = Shell.run("/bin/launchctl", ["kickstart", "gui/\(uid)/dev.shav.shavd"])
        if r.code == 0 {
            try? await Task.sleep(nanoseconds: 1_500_000_000)
            await refresh()
            await onMain {
                self.actionMessage = self.daemonOnline
                    ? "демон запущен через launchd (dev.shav.shavd)"
                    : "launchctl kickstart выполнен, но демон не ответил — проверьте журнал"
            }
            return
        }
        for cli in Shell.shavCandidates() {
            let r2 = Shell.run(cli, ["daemon", "start"])
            if r2.code == 0 {
                try? await Task.sleep(nanoseconds: 800_000_000)
                await refresh()
                await onMain {
                    self.actionMessage = self.daemonOnline
                        ? "демон запущен: \(cli) daemon start"
                        : "процесс запущен, но демон не ответил"
                }
                return
            }
        }
        await onMain {
            self.actionMessage = "демон не запущен: агент dev.shav.shavd не установлен (shavctl install) и CLI shav не найден"
        }
    }

    func stopDaemon() async {
        await onMain { self.actionMessage = "остановка демона…" }
        do {
            try await bridge.shutdown()
            try? await Task.sleep(nanoseconds: 500_000_000)
            await refresh()
            await onMain {
                self.actionMessage = self.daemonOnline ? "демон всё ещё отвечает" : "демон остановлен"
            }
        } catch {
            await onMain { self.actionMessage = "остановка: \(Self.describe(error))" }
        }
    }

    // MARK: Настройки

    func applySocketPath(_ value: String) async {
        let v = value.trimmingCharacters(in: .whitespacesAndNewlines)
        if v.isEmpty { UserDefaults.standard.removeObject(forKey: "shav.socketPath") }
        else { UserDefaults.standard.set(v, forKey: "shav.socketPath") }
        bridge.reloadSocket()
        await onMain { self.socketPath = self.bridge.socket.path }
        await refresh()
    }

    // MARK: Служебное

    func onMain(_ block: @escaping () -> Void) async {
        await withCheckedContinuation { (cont: CheckedContinuation<Void, Never>) in
            DispatchQueue.main.async {
                block()
                cont.resume()
            }
        }
    }

    static func describe(_ e: Error) -> String {
        if let le = e as? LocalizedError, let d = le.errorDescription, !d.isEmpty { return d }
        return (e as NSError).localizedDescription
    }
}
