import Foundation
#if canImport(PythonKit)
import PythonKit
#endif

/// Канал, через который приложение получает данные SHAV.
enum ShavChannel: String {
    case pythonKit = "PythonKit"
    case socket = "Unix-сокет shavd"
}

/// Ошибки PythonKit-канала.
enum PythonChannelError: LocalizedError {
    /// Канал не инициализирован: операция в Python не отправлялась.
    case notInitialized(String)
    /// Ошибка уже после инициализации (ответ не разобран и т.п.).
    case failed(String)

    var errorDescription: String? {
        switch self {
        case .notInitialized(let m): return "PythonKit не инициализирован: \(m)"
        case .failed(let m): return "PythonKit: \(m)"
        }
    }
}

/// Мост к бэкенду SHAV.
///
/// Канал по умолчанию на macOS — PythonKit: встроенный Python (Xcode
/// Python3.framework или Python.framework) поднимает общий Python-компонент
/// SHAV (`daemon/shavd.py`, класс `Shavd`) в процессе приложения — без
/// демона-процесса и без Unix-сокета. Резервный канал — async Unix-сокет к
/// shavd по действующему JSON-протоколу (если PythonKit недоступен или не
/// инициализировался). Канал выбирается один раз на операцию: уже отправленная
/// операция при смене канала не повторяется.
final class ShavBridge {
    static let shared = ShavBridge()

    private(set) var socket: SocketClient
    private(set) var channel: ShavChannel
    private(set) var channelNote: String

    #if canImport(PythonKit)
    /// Все вызовы PythonKit идут строго из одного потока (GIL PythonKit не
    /// освобождает), поэтому очередь последовательная.
    private let pyQueue = DispatchQueue(label: "dev.shav.pythonkit", qos: .userInitiated)
    private var pyReady = false
    private var pyVersion = ""
    #endif

    private init() {
        self.socket = SocketClient()
        #if canImport(PythonKit)
        self.channel = .pythonKit
        self.channelNote = "PythonKit — канал по умолчанию: общий daemon/shavd.py в процессе приложения (без демона и сокета)"
        #else
        self.channel = .socket
        self.channelNote = "PythonKit не подключён к проекту (нет зависимости PythonKit) — используется Unix-сокет shavd"
        #endif
    }

    /// Подключён ли PythonKit на этапе сборки.
    static var pythonKitAvailable: Bool {
        #if canImport(PythonKit)
        return true
        #else
        return false
        #endif
    }

    /// Пересоздать клиент сокета после изменения пути в настройках.
    func reloadSocket() {
        socket = SocketClient()
    }

    /// Завершение приложения: остановить serve-процесс ядра и закрыть цикл.
    func terminatePython() {
        #if canImport(PythonKit)
        pyQueue.sync {
            guard pyReady else { return }
            if let main = try? Python.attemptImport("__main__"),
               let fn = main.checking[dynamicMember: "shavkit_close"] {
                _ = try? fn.throwing.dynamicallyCall(withArguments: [])
            }
        }
        #endif
    }

    enum BridgeError: LocalizedError {
        case daemon(String)

        var errorDescription: String? {
            switch self {
            case .daemon(let m): return m
            }
        }
    }

    // MARK: Канал

    /// Запрос протокола shavd выбранным каналом. Если PythonKit не
    /// инициализировался (операция в Python не отправлялась), канал навсегда
    /// переключается на сокет, и запрос выполняется в сокете.
    private func call(_ request: [String: Any], timeout: TimeInterval) async throws -> [String: Any] {
        #if canImport(PythonKit)
        if channel == .pythonKit {
            do {
                return try await pythonCall(request, timeout: timeout)
            } catch PythonChannelError.notInitialized(let msg) {
                channel = .socket
                channelNote = "PythonKit недоступен: \(msg) — канал переключён на Unix-сокет shavd"
                return try await socket.call(request, timeout: timeout)
            }
        }
        #endif
        return try await socket.call(request, timeout: timeout)
    }

    // MARK: Операции протокола shavd

    func ping() async throws -> PingResponse {
        try decode(PingResponse.self, try await call(["cmd": "ping"], timeout: 3))
    }

    func stats() async throws -> DaemonStats {
        let r = try decode(StatsResponse.self, try await call(["cmd": "stats"], timeout: 5))
        guard let s = r.stats else { throw BridgeError.daemon(r.error ?? "stats: пустой ответ") }
        return s
    }

    func events(limit: Int = 200) async throws -> [DaemonEvent] {
        let r = try decode(EventsResponse.self,
                           try await call(["cmd": "events", "limit": limit], timeout: 10))
        if let e = r.error, !e.isEmpty { throw BridgeError.daemon(e) }
        return r.events ?? []
    }

    func history(sha256: String) async throws -> FileHistory {
        let r = try decode(HistoryResponse.self,
                           try await call(["cmd": "history", "sha256": sha256], timeout: 10))
        if let e = r.error, !e.isEmpty { throw BridgeError.daemon(e) }
        guard let h = r.history else { throw BridgeError.daemon("history: пустой ответ") }
        return h
    }

    /// Скан с опциями протокола shavd: `opts` (engine, profile, heur, max_mb,
    /// …) уходят в `opts` запроса и дальше в serve-ядро.
    func scan(path: String, opts: [String: Any] = [:]) async throws -> ScanResponse {
        var req: [String: Any] = ["cmd": "scan", "path": path]
        if !opts.isEmpty { req["opts"] = opts }
        let r = try decode(ScanResponse.self, try await call(req, timeout: 600))
        if let err = r.error, !err.isEmpty { throw BridgeError.daemon(err) }
        return r
    }

    func taskSubmit(path: String, engine: String = "py") async throws -> TaskSubmitResponse {
        let r = try decode(TaskSubmitResponse.self,
                           try await call(["cmd": "task_submit", "path": path, "engine": engine], timeout: 600))
        if let err = r.error, !err.isEmpty { throw BridgeError.daemon(err) }
        return r
    }

    func taskList() async throws -> [DaemonTask] {
        let r = try decode(TaskListResponse.self, try await call(["cmd": "task_list"], timeout: 10))
        if let e = r.error, !e.isEmpty { throw BridgeError.daemon(e) }
        return r.tasks ?? []
    }

    func taskGet(id: String) async throws -> DaemonTask? {
        let r = try decode(TaskGetResponse.self, try await call(["cmd": "task_get", "id": id], timeout: 10))
        if let e = r.error, !e.isEmpty { throw BridgeError.daemon(e) }
        return r.task
    }

    func taskCancel(id: String) async throws -> TaskSubmitResponse {
        let r = try decode(TaskSubmitResponse.self, try await call(["cmd": "task_cancel", "id": id], timeout: 10))
        if let err = r.error, !err.isEmpty { throw BridgeError.daemon(err) }
        return r
    }

    func action(_ act: String, target: String) async throws -> ActionResponse {
        try decode(ActionResponse.self,
                   try await call(["cmd": "action", "act": act, "id": target], timeout: 300))
    }

    func shutdown() async throws {
        _ = try await call(["cmd": "shutdown"], timeout: 5)
    }

    func record(kind: String, payload: [String: Any]) async throws {
        _ = try await call(["cmd": "record", "kind": kind, "payload": payload], timeout: 5)
    }

    // MARK: Декодирование

    private func decode<T: Decodable>(_ type: T.Type, _ dict: [String: Any]) throws -> T {
        let data = try JSONSerialization.data(withJSONObject: dict, options: [])
        return try JSONDecoder().decode(T.self, from: data)
    }

    // MARK: PythonKit-канал

    #if canImport(PythonKit)
    private func pythonCall(_ request: [String: Any], timeout: TimeInterval) async throws -> [String: Any] {
        let data = try JSONSerialization.data(withJSONObject: request, options: [])
        let raw = String(data: data, encoding: .utf8) ?? "{}"
        return try await withCheckedThrowingContinuation {
            (cont: CheckedContinuation<[String: Any], Error>) in
            pyQueue.async {
                do {
                    cont.resume(returning: try self.pythonCallSync(raw, timeout: timeout))
                } catch {
                    cont.resume(throwing: error)
                }
            }
        }
    }

    private func pythonCallSync(_ raw: String, timeout: TimeInterval) throws -> [String: Any] {
        if !pyReady {
            try pythonInit()
        }
        let main = try Python.attemptImport("__main__")
        guard let fn = main.checking[dynamicMember: "shavkit_call"] else {
            throw PythonChannelError.notInitialized("нет функции shavkit_call")
        }
        let res: PythonObject
        do {
            res = try fn.throwing.dynamicallyCall(withArguments: [raw, Double(timeout)])
        } catch {
            throw PythonChannelError.failed("вызов: \(error.localizedDescription)")
        }
        let text = String(res) ?? ""
        guard let data = text.data(using: .utf8),
              let obj = try? JSONSerialization.jsonObject(with: data),
              let dict = obj as? [String: Any] else {
            throw PythonChannelError.failed("ответ не JSON: \(text.prefix(200))")
        }
        return dict
    }

    /// Инициализация встроенного Python и общего Python-компонента SHAV
    /// (`daemon/shavd.py`): библиотека Python, помощник `shavkit_*`,
    /// экземпляр `Shavd` с циклом asyncio на этом же потоке.
    private func pythonInit() throws {
        do {
            guard let lib = Self.findPythonLibrary() else {
                throw PythonChannelError.notInitialized(
                    "не найдена библиотека Python (Python3.framework / Python.framework)")
            }
            if let home = Self.pythonHome(forLibrary: lib) {
                setenv("PYTHONHOME", home, 1)
            }
            PythonLibrary.useLibrary(at: lib)
            let builtins = try Python.attemptImport("builtins")
            let main = try Python.attemptImport("__main__")
            guard let execFn = builtins.checking[dynamicMember: "exec"],
                  let globals = main.checking[dynamicMember: "__dict__"] else {
                throw PythonChannelError.notInitialized("нет builtins.exec")
            }
            _ = try execFn.throwing.dynamicallyCall(withArguments: [Self.pythonHelperSource, globals])
            guard let initFn = main.checking[dynamicMember: "shavkit_init"] else {
                throw PythonChannelError.notInitialized("помощник shavkit не загружен")
            }
            guard let appDir = ShavPaths.appDir else {
                throw PythonChannelError.notInitialized(
                    "каталог SHAV не найден (SHAV_HOME или ~/.local/lib/shav)")
            }
            let res = try initFn.throwing.dynamicallyCall(
                withArguments: [appDir, ShavPaths.dataDir, ShavPaths.stateDir])
            let text = String(res) ?? ""
            if text.hasPrefix("ERR:") {
                throw PythonChannelError.notInitialized(
                    String(text.dropFirst(4)).trimmingCharacters(in: .whitespaces))
            }
            pyVersion = text
            pyReady = true
            channelNote = "PythonKit — канал по умолчанию: общий daemon/shavd.py в процессе приложения (Python \(text))"
        } catch let e as PythonChannelError {
            throw e
        } catch {
            throw PythonChannelError.notInitialized("\(error.localizedDescription)")
        }
    }

    /// Кандидаты libpython: SHAV_PYTHON_LIBRARY, затем фреймворки Python3
    /// (Xcode / Command Line Tools) и Python.framework (python.org, Homebrew).
    static func findPythonLibrary() -> String? {
        let fm = FileManager.default
        if let p = ProcessInfo.processInfo.environment["SHAV_PYTHON_LIBRARY"], !p.isEmpty,
           fm.isExecutableFile(atPath: p) {
            return p
        }
        let py3 = [
            "/Applications/Xcode.app/Contents/Developer/Library/Frameworks/Python3.framework/Versions",
            "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions"
        ]
        for base in py3 {
            guard let vers = try? fm.contentsOfDirectory(atPath: base) else { continue }
            for v in vers.filter({ $0 != "Current" }).sorted().reversed() {
                let p = base + "/" + v + "/Python3"
                if fm.isExecutableFile(atPath: p) { return p }
            }
        }
        let fw = [
            "/Library/Frameworks/Python.framework/Versions",
            "/usr/local/Frameworks/Python.framework/Versions",
            "/opt/homebrew/Frameworks/Python.framework/Versions"
        ]
        for base in fw {
            guard let vers = try? fm.contentsOfDirectory(atPath: base) else { continue }
            for v in vers.filter({ $0 != "Current" }).sorted().reversed() {
                let p = base + "/" + v + "/Python"
                if fm.isExecutableFile(atPath: p) { return p }
            }
        }
        return nil
    }

    /// PYTHONHOME для фреймворковой библиотеки (`…/Versions/X.Y/Python[3]`).
    static func pythonHome(forLibrary lib: String) -> String? {
        let dir = (lib as NSString).deletingLastPathComponent
        if FileManager.default.fileExists(atPath: dir + "/lib") { return dir }
        return nil
    }

    /// Встроенный помощник PythonKit: общий Python-компонент SHAV
    /// (`daemon/shavd.py`, класс `Shavd`) в процессе приложения.
    ///
    /// Цикл asyncio один и живёт на том же потоке (GIL PythonKit не
    /// освобождает): каждый запрос — `loop.run_until_complete(...)`.
    /// Протокол — как у shavd: `shavkit_call(raw JSON) -> JSON`.
    /// `task_submit` выполняет задачу синхронно (канал без фонового цикла).
    static let pythonHelperSource = #"""
import asyncio
import json
import os
import sys
import time

_state = {"svc": None, "loop": None, "mod": None}


def shavkit_init(shav_home, data_dir, state_dir):
    try:
        if _state["svc"] is not None:
            return str(_state["mod"].VERSION)
        daemon_dir = os.path.join(shav_home, "daemon")
        if not os.path.isfile(os.path.join(daemon_dir, "shavd.py")):
            return "ERR: нет общего Python-компонента: " + os.path.join(daemon_dir, "shavd.py")
        os.environ.setdefault("SHAV_HOME", shav_home)
        os.environ.setdefault("SHAV_DB", os.path.join(data_dir, "db"))
        os.environ.setdefault("SHAV_STATE", state_dir)
        os.environ.setdefault("SHAV_CONF", os.path.join(data_dir, "shav.conf"))
        # Совместимость утилит macOS для CLI (sha256sum, timeout) — как в обвязке.
        compat = os.path.join(shav_home, "compat")
        if os.path.isdir(compat):
            env_path = os.environ.get("PATH", "")
            if compat not in env_path.split(":"):
                os.environ["PATH"] = compat + ":" + env_path
        for sub in ("run", "logs", "quarantine", "plugins"):
            try:
                os.makedirs(os.path.join(state_dir, sub), exist_ok=True)
            except OSError:
                pass
        if daemon_dir not in sys.path:
            sys.path.insert(0, daemon_dir)
        import shavd as mod
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        db_path = os.path.join(state_dir, "history.db")
        sock_path = os.path.join(state_dir, "run", "pythonkit.sock")
        async def _make():
            return mod.Shavd(db_path, sock_path, 0)
        svc = loop.run_until_complete(_make())
        svc._started = time.time()
        _state.update({"svc": svc, "loop": loop, "mod": mod})
        return str(mod.VERSION)
    except Exception as e:
        return "ERR: %s: %s" % (type(e).__name__, e)


def _stop_children(svc):
    for attr in ("_serve_proc", "_rs_proc"):
        p = getattr(svc, attr, None)
        if p is not None and getattr(p, "returncode", None) is None:
            try:
                p.terminate()
            except Exception:
                pass


def shavkit_close():
    svc = _state.get("svc")
    if svc is not None:
        _stop_children(svc)
    _state["svc"] = None
    return "ok"


async def _dispatch(req):
    svc = _state["svc"]
    mod = _state["mod"]
    cmd = req.get("cmd", "")
    if cmd == "ping":
        return {"ok": True, "version": mod.VERSION, "proto": mod.PROTOCOL,
                "caps": mod.CAPS, "pid": os.getpid(), "started": svc._started}
    if cmd == "stats":
        return {"ok": True, "stats": svc._stats()}
    if cmd == "history":
        return {"ok": True, "history": svc._history(str(req.get("sha256", "") or ""))}
    if cmd == "history_path_mode":
        return {"ok": True, **svc.history_path_mode()}
    if cmd == "history_cleanup":
        try:
            ev_days = int(req.get("events_days", 0) or 0)
            ve_days = int(req.get("verdicts_days", 0) or 0)
            dry = bool(req.get("dry", True))
            res = svc.history_cleanup(ev_days, ve_days, dry=dry)
            return {"ok": True, "dry": dry, **res}
        except (ValueError, TypeError):
            return {"ok": False, "error": "нужны числа events_days/verdicts_days"}
    if cmd == "events":
        limit = max(1, min(int(req.get("limit", 100)), 1000))
        rows = svc.db.execute(
            "SELECT id, ts, kind, payload FROM events ORDER BY id DESC LIMIT ?",
            (limit,)).fetchall()
        evs = []
        for r in reversed(rows):
            ev = {"ev": r["kind"], "ts": r["ts"], "id": r["id"]}
            try:
                pl = json.loads(r["payload"])
            except Exception:
                pl = None
            if isinstance(pl, dict):
                ev.update(pl)
            elif pl is not None:
                ev["payload"] = pl
            evs.append(ev)
        return {"ok": True, "events": evs}
    if cmd == "record":
        return {"ok": True, **(await svc._record_q(req))}
    if cmd == "scan":
        return await svc._scan(req, None)
    if cmd == "action":
        return await svc._action(req)
    if cmd == "task_submit":
        path = str(req.get("path", "") or "")
        engine = str(req.get("engine", "py") or "py")
        if not path:
            return {"ok": False, "error": "нет path"}
        active = [t for t in svc.tasks.values() if t["status"] in ("queued", "running")]
        if active:
            return {"ok": False, "error": "задача уже выполняется: %s" % next(iter(svc.tasks.keys()))}
        tid = svc._task_submit(path, engine)
        svc.tasks[tid]["status"] = "running"
        await svc._task_runner(tid, path, engine)
        t = svc._task_get(tid) or {}
        return {"ok": True, "task_id": tid, "status": t.get("status", "done")}
    if cmd == "task_list":
        return {"ok": True, "tasks": svc._task_list()}
    if cmd == "task_get":
        tid = str(req.get("id", "") or req.get("task_id", "") or "")
        t = svc._task_get(tid)
        if t is None:
            return {"ok": False, "error": "нет задачи: %s" % tid}
        return {"ok": True, "task": t}
    if cmd == "task_cancel":
        tid = str(req.get("id", "") or req.get("task_id", "") or "")
        r = svc._task_cancel(tid)
        if r is None:
            return {"ok": False, "error": "нет задачи: %s" % tid}
        return {"ok": True, "task_id": tid, **r}
    if cmd == "shutdown":
        _stop_children(svc)
        return {"ok": True, "bye": True}
    return {"error": "неизвестная команда: %s" % cmd}


async def _call(req, timeout):
    try:
        return await asyncio.wait_for(_dispatch(req), timeout)
    except asyncio.TimeoutError:
        return {"error": "таймаут запроса (%.0f с)" % timeout}


def shavkit_call(raw, timeout=30.0):
    try:
        if _state["svc"] is None:
            return json.dumps({"error": "PythonKit-канал не инициализирован"}, ensure_ascii=False)
        req = json.loads(raw)
        res = _state["loop"].run_until_complete(_call(req, float(timeout)))
        return json.dumps(res, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": "%s: %s" % (type(e).__name__, e)}, ensure_ascii=False)
"""#
    #endif
}
