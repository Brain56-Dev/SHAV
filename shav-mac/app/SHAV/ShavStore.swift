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

/// Пути SHAV на macOS — те же правила, что у обвязки shav-mac/shav и
/// shavd-fg.sh: SHAV_MAC_DATA → ~/Library/Application Support/shav,
/// SHAV_STATE → <data>/state, SHAV_CONF → <data>/shav.conf,
/// плагины: пользовательские $SHAV_PLUGINS → <data>/plugins, системные
/// $SHAV_HOME → ~/.local/lib/shav (plugins/ и bin/).
enum ShavPaths {
    static var env: [String: String] { ProcessInfo.processInfo.environment }
    static var home: String { env["HOME"] ?? NSHomeDirectory() }

    static var dataDir: String {
        if let d = env["SHAV_MAC_DATA"], !d.isEmpty { return d }
        return home + "/Library/Application Support/shav"
    }

    static var stateDir: String {
        if let s = env["SHAV_STATE"], !s.isEmpty { return s }
        return dataDir + "/state"
    }

    static var confPath: String {
        if let c = env["SHAV_CONF"], !c.isEmpty { return c }
        return dataDir + "/shav.conf"
    }

    static var dbPath: String {
        if let d = env["SHAV_DB"], !d.isEmpty { return d }
        return dataDir + "/db/signatures.db"
    }

    /// Общий каталог SHAV с ядрами (shav, plugins/, bin/).
    static var appDir: String? {
        if let h = env["SHAV_HOME"], !h.isEmpty { return h }
        let local = home + "/.local/lib/shav"
        if FileManager.default.fileExists(atPath: local) { return local }
        return nil
    }

    static var systemPluginsDir: String {
        (appDir ?? home + "/.local/lib/shav") + "/plugins"
    }

    static var userPluginsDir: String {
        if let p = env["SHAV_PLUGINS"], !p.isEmpty { return p }
        return dataDir + "/plugins"
    }

    static var pluginsStateDir: String { stateDir + "/plugins" }
    static var disabledPluginsFile: String { pluginsStateDir + "/disabled" }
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
    /// Путь, который надо подставить на странице «Сканирование» при переходе
    /// с «Дашборда» (избранный каталог). Потребляется в ScanView.onAppear.
    @Published var pendingScanPath: String?

    // Паспорт файла
    @Published var passport: FileHistory?
    @Published var passportError = ""
    @Published var passportLoading = false

    // Действия (реакция, карантин)
    @Published var actionBusy = false
    @Published var actionMessage = ""

    // Каталог плагинов (файлы каталогов плагинов, API 2)
    @Published var plugins: [PluginInfo] = []
    @Published var pluginsTotal = 0
    @Published var pluginsEnabledCount = 0
    @Published var pluginsLoaded = false
    @Published var pluginsLoading = false
    @Published var pluginsError = ""
    @Published var pluginsNotice = ""
    @Published var pluginsNoticeIsError = false

    // Каталог движков (py / rs / cpp, ключ engine_default)
    @Published var engines: [EngineEntry] = []
    @Published var enginesDefault = ""
    @Published var enginesBanner = ""
    @Published var enginesLoaded = false
    @Published var enginesLoading = false
    @Published var enginesError = ""
    @Published var enginesNotice = ""
    @Published var enginesNoticeIsError = false
    @Published var engineChecks: [EngineCheckLine] = []
    @Published var engineChecking = false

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
                self.channel = self.bridge.channel
                self.channelNote = self.bridge.channelNote
            }
        } catch {
            await onMain {
                self.daemonOnline = false
                self.stats = nil
                self.events = []
                self.tasks = []
                self.errorText = Self.describe(error)
                self.refreshing = false
                self.channel = self.bridge.channel
                self.channelNote = self.bridge.channelNote
            }
        }
    }

    // MARK: Скан

    /// Скан через выбранный канал. Параметры (все необязательные): движок
    /// py/rs, профиль deep/fast, эвристики (`heur`, например "none"),
    /// предел размера файла в МБ (`max_mb`).
    func runScan(path: String, engine: String? = nil, profile: String? = nil,
                 heuristics: String? = nil, maxMB: Int? = nil) async {
        let p = path.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !p.isEmpty else {
            await onMain { self.scanError = "укажите путь для сканирования" }
            return
        }
        await onMain {
            self.scanRunning = true
            self.scanError = ""
            self.scanResponse = nil
            self.lastScanPath = p
        }
        var opts: [String: Any] = [:]
        if let e = engine, !e.isEmpty { opts["engine"] = e }
        if let pr = profile, !pr.isEmpty { opts["profile"] = pr }
        if let h = heuristics, !h.isEmpty { opts["heur"] = h }
        if let m = maxMB, m > 0 { opts["max_mb"] = m }
        do {
            let resp = try await bridge.scan(path: p, opts: opts)
            await onMain {
                self.scanResponse = resp
                self.scanRunning = false
            }
            UserDefaults.standard.set(Date().timeIntervalSince1970, forKey: "shav.lastScanAt")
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

    // MARK: Каталоги плагинов и движков

    /// Каталог плагинов читается напрямую из каталогов плагинов (быстро, без
    /// запуска медленной sh-обвязки): шапка `# shav-plugin: ключ=значение`,
    /// пользовательский каталог перекрывает системный по id, состояние
    /// «выключен» — файл `$SHAV_STATE/plugins/disabled` (как у `shav plugin`).
    func loadPlugins() async {
        await onMain {
            self.pluginsLoading = true
            self.pluginsError = ""
        }
        let res = await Task.detached { ShavStore.readPluginCatalog() }.value
        await onMain {
            self.plugins = res.plugins
            self.pluginsTotal = res.total
            self.pluginsEnabledCount = res.enabled
            self.pluginsError = res.error
            self.pluginsLoading = false
            self.pluginsLoaded = true
        }
    }

    /// Включить/выключить плагин: пишет id в `disabled` или убирает оттуда —
    /// та же запись, что делает `shav plugin on|off <id>`. Возвращает текст
    /// ошибки или nil.
    func setPluginEnabled(_ id: String, _ enabled: Bool) async -> String? {
        let err = await Task.detached { ShavStore.writePluginEnabled(id, enabled) }.value
        await loadPlugins()
        await onMain {
            self.pluginsNotice = err ?? (enabled ? "включён: \(id)" : "выключен: \(id)")
            self.pluginsNoticeIsError = (err != nil)
        }
        return err
    }

    /// Создать заготовку пользовательского плагина (как `shav plugin new <id>`).
    func createPlugin(_ id: String) async -> String? {
        let err = await Task.detached { ShavStore.writeNewPlugin(id) }.value
        await loadPlugins()
        await onMain {
            if let err = err {
                self.pluginsNotice = err
                self.pluginsNoticeIsError = true
            } else {
                self.pluginsNotice = "создан: \(ShavPaths.userPluginsDir)/\(id.trimmingCharacters(in: .whitespacesAndNewlines)).sh"
                self.pluginsNoticeIsError = false
            }
        }
        return err
    }

    /// Диагностика плагинов (аналог `shav plugin doctor`).
    func loadPluginDoctor() async -> [DoctorLine] {
        await Task.detached { ShavStore.pluginDoctor() }.value
    }

    /// Каталог движков: версии ядер читаются напрямую из `bin/* version`
    /// (быстро), движок по умолчанию — ключ `engine_default` из shav.conf.
    func loadEngines() async {
        await onMain {
            self.enginesLoading = true
            self.enginesError = ""
        }
        let res = await Task.detached { ShavStore.readEngineCatalog() }.value
        await onMain {
            self.engines = res.entries
            self.enginesDefault = res.def
            self.enginesBanner = res.banner
            self.enginesError = res.error
            self.enginesLoading = false
            self.enginesLoaded = true
        }
    }

    /// Сменить движок по умолчанию — запись ключа `engine_default` в shav.conf
    /// (как `shav conf set engine_default=<id>`): резервная копия `.bak`,
    /// замена строки ключа. Возвращает текст ошибки или nil.
    func setDefaultEngine(_ id: String) async -> String? {
        let err = await Task.detached { ShavStore.writeConfValue("engine_default", id) }.value
        await loadEngines()
        await onMain {
            self.enginesNotice = err ?? "движок по умолчанию: \(id) (ключ engine_default)"
            self.enginesNoticeIsError = (err != nil)
        }
        return err
    }

    /// Самопроверка ядер (`shav-core-py selftest --db …`, `shav-db selftest --db …`).
    func runEngineSelftest() async {
        await onMain {
            self.engineChecking = true
            self.engineChecks = []
            self.enginesNotice = ""
        }
        let res = await Task.detached { ShavStore.selftestEngines() }.value
        await onMain {
            self.engineChecks = res
            self.engineChecking = false
        }
    }

    // MARK: Каталог плагинов: чтение и запись

    static func readPluginCatalog() -> (plugins: [PluginInfo], total: Int, enabled: Int, error: String) {
        let fm = FileManager.default
        let disabled = readDisabledPlugins()
        let user = ShavPaths.userPluginsDir
        let sys = ShavPaths.systemPluginsDir
        var seen = Set<String>()
        var out: [PluginInfo] = []
        // Пользовательский каталог раньше системного: его файл перекрывает
        // системный плагин с тем же id (как в plugin_find обвязки).
        for (dir, src) in [(user, "пользователь"), (sys, "система")] {
            guard let items = try? fm.contentsOfDirectory(atPath: dir) else { continue }
            for file in items.sorted() where file.hasSuffix(".sh") {
                let id = String(file.dropLast(3))
                if id.isEmpty || seen.contains(id) { continue }
                seen.insert(id)
                let full = dir + "/" + file
                let meta = pluginMeta(full)
                out.append(PluginInfo(id: id,
                                      name: meta["name"] ?? id,
                                      version: meta["version"] ?? "0",
                                      api: Int(meta["api"] ?? "1") ?? 1,
                                      enabled: !disabled.contains(id),
                                      source: src,
                                      tags: meta["tags"] ?? "-",
                                      description: meta["description"] ?? "-",
                                      path: full))
            }
        }
        if out.isEmpty {
            return ([], 0, 0, "Плагины не найдены. Каталоги: \(user), \(sys)")
        }
        out.sort { $0.id < $1.id }
        let enabled = out.filter { ($0.enabled ?? true) }.count
        return (out, out.count, enabled, "")
    }

    /// Шапка плагина: первая строка `# shav-plugin: ключ=значение` на ключ.
    static func pluginMeta(_ file: String) -> [String: String] {
        guard let text = try? String(contentsOfFile: file, encoding: .utf8) else { return [:] }
        var meta: [String: String] = [:]
        let prefix = "# shav-plugin: "
        for raw in text.split(separator: "\n", omittingEmptySubsequences: false) {
            var line = String(raw)
            if line.hasSuffix("\r") { line.removeLast() }
            guard line.hasPrefix(prefix) else { continue }
            let kv = line.dropFirst(prefix.count)
            guard let eq = kv.firstIndex(of: "=") else { continue }
            let k = String(kv[..<eq])
            if meta[k] == nil { meta[k] = String(kv[kv.index(after: eq)...]) }
        }
        return meta
    }

    static func readDisabledPlugins() -> [String] {
        guard let text = try? String(contentsOfFile: ShavPaths.disabledPluginsFile, encoding: .utf8) else { return [] }
        return text.split(separator: "\n").map {
            $0.trimmingCharacters(in: .whitespacesAndNewlines)
        }.filter { !$0.isEmpty }
    }

    static func writePluginEnabled(_ id: String, _ enabled: Bool) -> String? {
        var ids = readDisabledPlugins()
        if enabled {
            ids.removeAll { $0 == id }
        } else if !ids.contains(id) {
            ids.append(id)
        }
        let fm = FileManager.default
        do {
            try fm.createDirectory(atPath: ShavPaths.pluginsStateDir, withIntermediateDirectories: true)
            let text = ids.isEmpty ? "" : ids.joined(separator: "\n") + "\n"
            try text.write(toFile: ShavPaths.disabledPluginsFile, atomically: true, encoding: .utf8)
            return nil
        } catch {
            return "не записано состояние плагина: \(error.localizedDescription)"
        }
    }

    static func writeNewPlugin(_ rawId: String) -> String? {
        let id = rawId.trimmingCharacters(in: .whitespacesAndNewlines)
        guard id.range(of: "^[a-z][a-z0-9_]*$", options: .regularExpression) != nil else {
            return "id: латиница, цифры и _, начиная с буквы"
        }
        let fm = FileManager.default
        let target = ShavPaths.userPluginsDir + "/" + id + ".sh"
        if fm.fileExists(atPath: target) || fm.fileExists(atPath: ShavPaths.systemPluginsDir + "/" + id + ".sh") {
            return "плагин уже есть: \(id)"
        }
        let template = "#!/bin/sh\n"
            + "# shav-plugin: name=\(id)\n"
            + "# shav-plugin: version=0.1\n"
            + "# shav-plugin: api=2\n"
            + "# shav-plugin: description=Мой плагин \(id)\n"
            + "# shav-plugin: tags=example\n"
            + "#\n"
            + "# Заготовка плагина shav: docs/PLUGINS.md, wiki «Plugin-API».\n"
            + "# События: init, scan_start, scan_file, on_detect, on_quarantine, post_scan.\n"
            + "\n"
            + "shav_plugin_\(id)_on_detect() {\n"
            + "  shav_log \(id) \"находка: $2 в $1 ($3)\"\n"
            + "}\n"
            + "shav_on on_detect shav_plugin_\(id)_on_detect\n"
        do {
            try fm.createDirectory(atPath: ShavPaths.userPluginsDir, withIntermediateDirectories: true)
            try template.write(toFile: target, atomically: true, encoding: .utf8)
            return nil
        } catch {
            return "не записан файл: \(error.localizedDescription)"
        }
    }

    /// Проверки те же, что в `shav plugin doctor`: каталоги, индекс, старый
    /// API, одинаковые имена, неизвестные выключенные id, запись состояния,
    /// ошибки обработчиков в runlog.
    static func pluginDoctor() -> [DoctorLine] {
        let fm = FileManager.default
        var out: [DoctorLine] = []
        let sys = ShavPaths.systemPluginsDir
        let user = ShavPaths.userPluginsDir
        if fm.fileExists(atPath: sys) {
            out.append(DoctorLine(level: "ok", text: "системный каталог: \(sys)"))
        } else {
            out.append(DoctorLine(level: "error", text: "нет системного каталога: \(sys)"))
        }
        if fm.fileExists(atPath: user) {
            out.append(DoctorLine(level: "ok", text: "пользовательский: \(user)"))
        } else {
            out.append(DoctorLine(level: "warn", text: "пользовательский каталог не создан: \(user) (не обязателен)"))
        }
        let cat = readPluginCatalog()
        let list = cat.plugins
        let off = list.filter { !($0.enabled ?? true) }.count
        out.append(DoctorLine(level: "ok", text: "проиндексировано: \(list.count) (выключено: \(off))"))
        let old = list.filter { ($0.api ?? 1) < 2 }.count
        if old == 0 {
            out.append(DoctorLine(level: "ok", text: "все плагины на API 2"))
        } else {
            out.append(DoctorLine(level: "warn", text: "плагинов на старом API: \(old) (работают, но без метаданных)"))
        }
        var names: [String: Int] = [:]
        for p in list { names[p.name ?? p.id, default: 0] += 1 }
        let dup = names.values.filter { $0 >= 2 }.count
        if dup == 0 {
            out.append(DoctorLine(level: "ok", text: "имена уникальны"))
        } else {
            out.append(DoctorLine(level: "warn", text: "одинаковые имена у \(dup) плагинов"))
        }
        let ids = Set(list.map { $0.id })
        let unknown = readDisabledPlugins().filter { !ids.contains($0) }
        for u in unknown {
            out.append(DoctorLine(level: "warn", text: "в списке выключенных неизвестный плагин: \(u)"))
        }
        let stateDir = ShavPaths.pluginsStateDir
        do {
            try fm.createDirectory(atPath: stateDir, withIntermediateDirectories: true)
            let probe = stateDir + "/.write"
            try "".write(toFile: probe, atomically: true, encoding: .utf8)
            try? fm.removeItem(atPath: probe)
            out.append(DoctorLine(level: "ok", text: "состояние записывается: \(stateDir)"))
        } catch {
            out.append(DoctorLine(level: "error", text: "нет записи в \(stateDir)"))
        }
        let runlog = stateDir + "/runlog"
        if let text = try? String(contentsOfFile: runlog, encoding: .utf8), !text.isEmpty {
            let errs = text.split(separator: "\n").filter { line in
                let f = line.split(separator: "\t", omittingEmptySubsequences: false)
                return f.count >= 3 && f[2] == "error"
            }.count
            out.append(DoctorLine(level: "ok", text: "журнал запусков обработчиков: \(text.split(separator: "\n").count) строк"))
            if errs > 0 {
                out.append(DoctorLine(level: "warn", text: "обработчиков с ошибкой: \(errs)"))
            }
        } else {
            out.append(DoctorLine(level: "warn", text: "плагины ещё не вызывались (runlog пуст)"))
        }
        let bad = out.filter { $0.level == "error" }.count
        let warns = out.filter { $0.level == "warn" }.count
        if bad > 0 {
            out.append(DoctorLine(level: "error", text: "итог: есть ошибки"))
        } else if warns > 0 {
            out.append(DoctorLine(level: "ok", text: "итог: замечаний \(warns), ошибок нет"))
        } else {
            out.append(DoctorLine(level: "ok", text: "итог: всё в порядке"))
        }
        return out
    }

    // MARK: Каталог движков: чтение и запись

    static func readEngineCatalog() -> (entries: [EngineEntry], def: String, banner: String, error: String) {
        guard let app = ShavPaths.appDir else {
            return ([], "", "", "Каталог SHAV не найден (SHAV_HOME или ~/.local/lib/shav)")
        }
        let bin = app + "/bin"
        let defs: [(String, String, String)] = [
            ("py", "Python-ядро (скан по умолчанию)", "shav-core-py"),
            ("rs", "Rust-ядро (shav-scan)", "shav-scan"),
            ("cpp", "C++ ядро базы (shav-db)", "shav-db")
        ]
        var entries: [EngineEntry] = []
        for (id, title, file) in defs {
            let p = bin + "/" + file
            if FileManager.default.isExecutableFile(atPath: p) {
                let r = Shell.run(p, ["version"], timeout: 8)
                let v = r.out.trimmingCharacters(in: .whitespacesAndNewlines)
                let detail = r.code == 0 && !v.isEmpty ? v : "версия не получена (код \(r.code))"
                entries.append(EngineEntry(id: id, title: title, detail: detail, available: r.code == 0))
            } else {
                entries.append(EngineEntry(id: id, title: title, detail: "не собрано", available: false))
            }
        }
        let def = confValue("engine_default") ?? "py"
        return (entries, def, "каталог: \(bin)", "")
    }

    static func confValue(_ key: String) -> String? {
        guard let text = try? String(contentsOfFile: ShavPaths.confPath, encoding: .utf8) else { return nil }
        var v: String?
        for raw in text.split(separator: "\n", omittingEmptySubsequences: false) {
            let line = String(raw)
            if line.hasPrefix(key + "=") { v = String(line.dropFirst(key.count + 1)) }
        }
        return v
    }

    /// Запись KEY=VALUE в shav.conf по правилам `shav conf set`: проверка
    /// ключа и значения, копия `.bak`, замена существующих строк ключа.
    static func writeConfValue(_ key: String, _ value: String) -> String? {
        guard key.range(of: "^[a-z][a-z0-9_]*$", options: .regularExpression) != nil else {
            return "неверное имя ключа: \(key)"
        }
        guard !value.contains("\n"), !value.contains("\r") else {
            return "значение не должно содержать перевод строки"
        }
        let path = ShavPaths.confPath
        let fm = FileManager.default
        let old = (try? String(contentsOfFile: path, encoding: .utf8)) ?? ""
        if !old.isEmpty {
            try? old.write(toFile: path + ".bak", atomically: true, encoding: .utf8)
        }
        var lines = old.components(separatedBy: "\n")
        while let last = lines.last, last.isEmpty { lines.removeLast() }
        let kept = lines.filter { !$0.hasPrefix(key + "=") }
        let text = (kept + ["\(key)=\(value)"]).joined(separator: "\n") + "\n"
        do {
            try fm.createDirectory(atPath: (path as NSString).deletingLastPathComponent,
                                   withIntermediateDirectories: true)
            try text.write(toFile: path, atomically: true, encoding: .utf8)
            return nil
        } catch {
            return "конфиг не записан: \(error.localizedDescription)"
        }
    }

    /// Самопроверка ядер напрямую (как `shav selftest`, но без медленной
    /// sh-обвязки): Python-ядро и C++ ядро базы с боевой базой; Rust-ядро,
    /// если оно собрано.
    static func selftestEngines() -> [EngineCheckLine] {
        guard let app = ShavPaths.appDir else {
            return [EngineCheckLine(title: "ядра", ok: false, detail: "каталог SHAV не найден")]
        }
        let bin = app + "/bin"
        let db = ShavPaths.dbPath
        let fm = FileManager.default
        var out: [EngineCheckLine] = []

        func lastLine(_ s: String) -> String {
            s.split(separator: "\n").map { $0.trimmingCharacters(in: .whitespaces) }
                .filter { !$0.isEmpty }.last.map { String($0) } ?? ""
        }
        func check(_ title: String, _ path: String, _ args: [String], timeout: TimeInterval, missing: String) {
            guard fm.isExecutableFile(atPath: path) else {
                out.append(EngineCheckLine(title: title, ok: false, detail: missing))
                return
            }
            let r = Shell.run(path, args, timeout: timeout)
            let tail = lastLine(r.out + "\n" + r.err)
            out.append(EngineCheckLine(title: title, ok: r.code == 0,
                                       detail: r.code == 0 ? (tail.isEmpty ? "ok" : tail)
                                                           : "код \(r.code)\(tail.isEmpty ? "" : ": \(tail)")"))
        }
        check("Python-ядро (shav-core-py)",
              bin + "/shav-core-py", ["selftest", "--db", db], timeout: 60,
              missing: "не собрано")
        check("C++ ядро базы (shav-db)",
              bin + "/shav-db", ["selftest", "--db", db], timeout: 30,
              missing: "не собрано")
        check("Rust-ядро (shav-scan)",
              bin + "/shav-scan", ["selftest", "--db", db], timeout: 60,
              missing: "не собрано — нужен rustc (bash build.sh)")
        return out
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
