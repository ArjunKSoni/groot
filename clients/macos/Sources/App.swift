// Groot's hold-to-talk helper: a menu bar app whose one window is the Groot
// panel (Panel.swift).
//
// Hold ⌥/, speak, let go. Apple's on-device recognizer turns the speech into
// text on this Mac, then the question goes to Groot exactly like a typed one
// (`groot ask --client voice --speak`), and the answer is spoken with `say`.
// Hold ⌥⇧S instead to send the front window along (its text and a
// screenshot). ⌥⇧/ starts a conversation session: Groot keeps listening,
// answers each thing said when the user pauses, all in one conversation, and
// stops at ⌥⇧/ again. ⌥⇧Space opens the panel for a typed question, ⌥⇧T the
// to-do list, ⌥⇧B shows or hides the buddy, and Esc stops an answer. When Groot answers with
// text to fill, it is typed into the field you had focused, never submitted.
// Asked to do something on the Mac ("open YouTube in Chrome and play..."),
// Groot does it step by step while you watch (Control.swift); Esc stops it.
// The menu lists writes waiting for confirmation; each is shown in full in the
// panel before it runs.
//
// It holds no logic of Groot's: every action is a `groot` command run from the
// repo's own virtualenv. At launch it starts the Groot service (and OCP, when
// Groot uses it) unless they already run, restarts them if they exit, and stops
// what it started when you quit it. Built by build.sh; nothing leaves this Mac
// but what `groot ask` itself sends to the model.

import AVFoundation
import AppKit
import ServiceManagement

@MainActor
final class App: NSObject, NSApplicationDelegate, NSMenuDelegate {
    private let statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
    private var hotkeys: Hotkeys?
    private var locale = Locale(identifier: "en-IN")
    private var tmpDir: URL?
    private var listening: Listening?
    private var starting: Task<Void, Never>?
    private var holding: Hotkeys.Key?
    private var pressedAt = Date.distantPast
    /// Captured at the press of ⌥⇧S, while the user speaks.
    private var screenCapture: Task<URL?, Never>?
    /// The field focused at the press: where a fill goes.
    private var focus: FocusTarget?
    private var answering: Process?
    /// The conversation session (⌥⇧/): listening and answering in turn until ⌥⇧/ again.
    private var session: Task<Void, Never>?
    /// Whether ⌥⇧/ is still down, so a held key toggles the session only once.
    private var sessionKeyDown = false
    /// The helper's own last spoken message, which a session must not hear.
    private var helperSpeech: Process?
    /// Bumped by every question, so a stopped one can't touch the newer one's state.
    private var currentAsk = 0
    private var stopped = false
    private var status = BuddyState.idle
    private var proposals: [Proposal] = []
    private var services: [Supervised] = []
    /// Groot's state, shown by every seedling: the buddy, the panel's and the menu bar's.
    private let seedling = SeedlingModel()
    private let buddy: Buddy
    private let panel: Panel
    private let control: Controller
    private var controlServer: ControlServer?
    /// Where a typed question came from: the app in front and the field it had
    /// focused, noted as the panel opened.
    private var typedFront: pid_t?
    private var typedTarget: FocusTarget?
    private static let shortestHold: TimeInterval = 0.3

    override init() {
        buddy = Buddy(model: seedling)
        panel = Panel(model: PanelModel(seedling: seedling))
        control = Controller(panel: panel)
        super.init()
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        panel.model.actions = PanelActions(
            ask: { [weak self] question, includeWindow in self?.submitTyped(question, includeWindow: includeWindow) },
            review: { [weak self] proposal in self?.panel.show(.review(proposal)) },
            decide: { [weak self] proposal, run in self?.decide(proposal, run: run) },
            close: { [weak self] in self?.panel.hide() })
        setStatus(.idle)
        statusItem.menu = NSMenu()
        statusItem.menu?.delegate = self
        hotkeys = Hotkeys(
            // Carbon delivers hotkey events on the main thread.
            onPress: { [weak self] key in MainActor.assumeIsolated { self?.pressed(key) } },
            onRelease: { [weak self] key in MainActor.assumeIsolated { self?.released(key) } })
        AVCaptureDevice.requestAccess(for: .audio) { _ in }
        Task {
            let output = await Groot.run(["client-settings"])
            guard output.status == 0, let data = output.stdout.data(using: .utf8),
                let settings = try? JSONDecoder().decode(ClientSettings.self, from: data)
            else {
                fail("Groot could not read its settings. \(output.error)")
                return
            }
            locale = Locale(identifier: settings.voiceLocale)
            control.locale = locale
            tmpDir = URL(fileURLWithPath: settings.tmpDir)
            startControl(URL(fileURLWithPath: settings.helperLinkPath))
            await startServices(settings)
            await refreshProposals()
        }
    }

    func applicationWillTerminate(_ notification: Notification) {
        services.forEach { $0.stop() }
        controlServer?.stop()
    }

    /// The endpoint Groot's steps on this Mac arrive at, and Esc's part in them.
    private func startControl(_ linkPath: URL) {
        let control = control
        control.escapeHotkey = { [weak self] on in self?.hotkeys?.setEscape(on) }
        controlServer = ControlServer(linkPath: linkPath) { command in await control.handle(command) }
        if controlServer == nil { fail("Groot can't act on this Mac: its control endpoint didn't start.") }
    }

    /// OCP first (when Groot reaches the model through it), then the service.
    private func startServices(_ settings: ClientSettings) async {
        let ocpServer = Groot.repo + "/.ocp/src/server.mjs"
        if let url = settings.ocpHealthUrl.flatMap(URL.init(string:)),
            FileManager.default.fileExists(atPath: ocpServer)
        {
            services.append(
                Supervised(
                    name: "Claude (OCP)", health: url,
                    command: ["/bin/bash", Groot.repo + "/deploy/ocp/start.sh"],
                    log: URL(fileURLWithPath: Groot.repo + "/.ocp/ocp.log")))
        }
        if settings.startService, let url = URL(string: settings.serviceHealthUrl) {
            services.append(
                Supervised(
                    name: "Groot service", health: url,
                    command: [Groot.repo + "/.venv/bin/groot", "serve"],
                    log: URL(fileURLWithPath: settings.logDir + "/serve.log")))
        }
        for service in services {
            await service.ensureRunning()
        }
    }

    // MARK: Hotkeys

    private func pressed(_ key: Hotkeys.Key) {
        // Keys Groot itself just pressed during a task are not the user's hotkeys.
        guard Date().timeIntervalSince(control.lastKeyPosted) > 0.3 else { return }
        switch key {
        // While a confirmation is on screen Groot is already listening for its
        // answer: holding the talk keys must not stop the task instead.
        case .talk, .talkScreen: if session == nil, !control.isAsking { startListening(key) }
        case .session:
            guard !sessionKeyDown else { return }
            sessionKeyDown = true
            toggleSession()
        case .type: askTyped()
        case .todos: toggleTodos()
        case .buddy: buddy.toggle()
        case .escape: stopAnswer()
        }
    }

    private func startListening(_ key: Hotkeys.Key) {
        guard listening == nil, starting == nil else { return }
        stopAnswer()  // a new question stops the last answer mid-sentence
        holding = key
        focus = FocusTarget.current()
        screenCapture = nil
        if key == .talkScreen, let pid = ScreenGrab.frontApp(), let tmpDir {
            screenCapture = Task { await ScreenGrab.capture(pid: pid, into: tmpDir) }
        }
        pressedAt = Date()
        chime("Tink")
        setStatus(.listening)
        starting = Task {
            do {
                listening = try await Listening.start(locale: locale) { [weak self] level in
                    MainActor.assumeIsolated { self?.seedling.level = level }
                }
            } catch {
                fail("Groot cannot listen: \(error)")
            }
            starting = nil
        }
    }

    private func released(_ key: Hotkeys.Key) {
        if key == .session { sessionKeyDown = false }
        guard key == holding else { return }
        holding = nil
        let withScreen = key == .talkScreen
        let capture = screenCapture
        screenCapture = nil
        Task {
            await starting?.value
            guard let listening else {
                Self.discard(await capture?.value)
                return
            }
            self.listening = nil
            if Date().timeIntervalSince(pressedAt) < Self.shortestHold {
                await listening.cancel()
                Self.discard(await capture?.value)
                setStatus(.idle)
                return
            }
            chime("Pop")
            setStatus(.thinking)
            do {
                let question = try await listening.finish()
                let screen = await capture?.value
                if question.isEmpty {
                    Self.discard(screen)
                    setStatus(.idle)
                    speak("I didn't catch that.")
                    return
                }
                if withScreen && screen == nil {
                    fail("Groot couldn't see your screen. Grant Accessibility or Screen Recording from its menu.")
                    return
                }
                await ask(question, client: "voice", speak: true, screen: screen, target: focus)
            } catch {
                Self.discard(await capture?.value)
                fail("Groot did not understand: \(error)")
            }
        }
    }

    // MARK: Conversation session

    private func toggleSession() {
        if session != nil {
            endSession()
            return
        }
        guard holding == nil, listening == nil, starting == nil else { return }
        stopAnswer()
        session = Task { await converse() }
    }

    /// Listen, answer, listen again: every turn follows up on the one before,
    /// however long the pause. The microphone is closed while Groot answers,
    /// so it never hears itself.
    private func converse() async {
        chime("Glass")
        // A session is a conversation of its own, not a follow-up to an earlier question.
        let reset = await Groot.run(["new-conversation"])
        guard !Task.isCancelled else { return }
        if reset.status != 0 {
            session = nil
            fail("Groot can't start a conversation. \(reset.error)")
            return
        }
        while !Task.isCancelled {
            await untilHelperQuiet()
            guard !Task.isCancelled else { return }
            chime("Tink")
            setStatus(.listening)
            let question: String
            do {
                question = try await Listening.hearOne(locale: locale) { [weak self] level in
                    MainActor.assumeIsolated { self?.seedling.level = level }
                }
            } catch {
                guard !Task.isCancelled else { return }
                session = nil
                fail("Groot cannot listen: \(error)")
                return
            }
            guard !Task.isCancelled else { return }
            guard !question.isEmpty else { continue }
            chime("Pop")
            await ask(
                question, client: "voice", speak: true, screen: nil, target: FocusTarget.current(),
                inSession: true)
        }
    }

    private func endSession() {
        session?.cancel()
        session = nil
        stopAnswer()
        chime("Bottle")
        setStatus(.idle)
        // The next ⌥/ question starts fresh instead of following up on the session.
        Task {
            let output = await Groot.run(["new-conversation"])
            if output.status != 0 { fail(output.error) }
        }
    }

    private func untilHelperQuiet() async {
        while helperSpeech?.isRunning == true, !Task.isCancelled {
            try? await Task.sleep(for: .milliseconds(100))
        }
    }

    @objc private func toggleSessionItem() { toggleSession() }

    /// Esc, or a new question: stop speaking, stop waiting, skip any fill.
    private func stopAnswer() {
        guard let answering else { return }
        control.stop()
        stopped = true
        answering.interrupt()
        hotkeys?.setEscape(false)
        setStatus(.stopped)
    }

    // MARK: Asking

    private func ask(
        _ question: String, client: String, speak: Bool, screen: URL?, target: FocusTarget?,
        inSession: Bool = false
    ) async {
        currentAsk += 1
        let ask = currentAsk
        stopped = false
        setStatus(.thinking)
        var args = ["ask", "--client", client, "--json", "--control"]
        if speak { args.append("--speak") }
        if inSession { args.append("--session") }
        if target != nil { args.append("--fill") }
        if let screen { args += ["--screen", screen.path] }
        hotkeys?.setEscape(true)
        control.begin()
        var reply: Reply?
        var filling: Task<String, Never>?
        let output = await Groot.run(
            args + ["--", question], started: { [weak self] process in self?.answering = process }
        ) { [weak self] line in
            MainActor.assumeIsolated {
                guard let self, !self.stopped, ask == self.currentAsk else { return }
                reply = try? JSONDecoder().decode(Reply.self, from: Data(line.utf8))
                if speak { self.setStatus(.speaking) }
                if let text = reply?.fill, let target {
                    filling = Task { await Filler.perform(text, into: target) }
                }
            }
        }
        Self.discard(screen)  // `groot ask` deletes it; this covers a run that never started
        let filled = await filling?.value
        guard ask == currentAsk else { return }
        control.end()
        answering = nil
        hotkeys?.setEscape(false)
        if stopped {
            if !speak { panel.hide() }
            await refreshProposals()
            return
        }
        if output.status == 0, let reply {
            setStatus(.idle)
            if speak {
                if let filled, filled != "Filled." { self.speak(filled) }
            } else {
                panel.model.draft = ""
                let note = filled.map { $0 == "Filled." ? "Typed into the field you were in." : $0 }
                let answer = Answer(question: question, text: reply.answer, note: note, waiting: reply.proposals)
                // After a fill the keyboard stays in that field.
                panel.show(.answer(answer), focus: filled == nil)
            }
        } else if output.status != SIGINT && output.status != 130 {
            if speak {
                fail("Groot could not answer. \(output.error)")
            } else {
                problem("Groot couldn't answer. \(output.error)")
            }
        } else {
            setStatus(.idle)
            if !speak { panel.hide() }
        }
        await refreshProposals()
    }

    private static func discard(_ file: URL?) {
        if let file { try? FileManager.default.removeItem(at: file) }
    }

    /// ⌥⇧Space: the panel, ready for a question; pressed again, it closes.
    private func askTyped() {
        let model = panel.model
        if panel.isVisible {
            if model.mode.isThinking { return }
            if model.mode.hasField {
                panel.hide()
                return
            }
        }
        // Noted before the panel takes the keyboard: which window, and which field.
        typedFront = ScreenGrab.frontApp()
        typedTarget = FocusTarget.current()
        model.frontApp = typedFront.flatMap { NSRunningApplication(processIdentifier: $0)?.localizedName }
        model.includeWindow = false
        model.draft = ""
        panel.show(.ask)
    }

    /// The panel's question, asked: it stays on screen while Groot thinks, but
    /// hands the keyboard back so a fill or a step lands in the app you were in.
    private func submitTyped(_ question: String, includeWindow: Bool) {
        stopAnswer()
        panel.show(.thinking(question), focus: false)
        panel.releaseFocus()
        let front = typedFront
        let target = typedTarget
        Task {
            var screen: URL?
            if includeWindow {
                setStatus(.thinking)
                guard let front, let tmpDir, let captured = await ScreenGrab.capture(pid: front, into: tmpDir) else {
                    problem("Groot couldn't see that window. Allow Accessibility and Screen Recording from Groot's menu.")
                    return
                }
                screen = captured
            }
            await ask(question, client: "helper", speak: false, screen: screen, target: target)
        }
    }

    private func toggleTodos() {
        if panel.isVisible, case .todos = panel.model.mode {
            panel.hide()
            return
        }
        panel.show(.todos)
        Task { await panel.model.todos.refresh() }
    }

    /// Runs or rejects a reviewed write, exactly as it was shown, and says how it went.
    private func decide(_ proposal: Proposal, run: Bool) {
        panel.model.busy = true
        Task {
            let output = await Groot.run(run ? ["confirm", proposal.id, "--yes"] : ["reject", proposal.id])
            panel.model.busy = false
            if output.status == 0 {
                let outcome = output.stdout.split(separator: "\n").last.map(String.init) ?? ""
                panel.show(.result(title: run ? "Done" : "Rejected", text: outcome, failed: false))
            } else {
                let title = run ? "Couldn't run it" : "Couldn't reject it"
                panel.show(.result(title: title, text: output.error, failed: true))
            }
            await refreshProposals()
        }
    }

    // MARK: Menu

    func menuNeedsUpdate(_ menu: NSMenu) {
        menu.removeAllItems()
        menu.addItem(note(statusLine))
        for (tag, kind) in [Permissions.Kind.accessibility, .screenRecording].enumerated()
        where !Permissions.granted(kind) {
            let grant = item("Allow \(kind.name)…", #selector(grant(_:)))
            grant.tag = tag
            menu.addItem(grant)
        }
        if !proposals.isEmpty {
            menu.addItem(.separator())
            menu.addItem(.sectionHeader(title: "Waiting for Your OK"))
            for proposal in proposals {
                let item = item("\(proposal.title)…", #selector(review(_:)))
                item.representedObject = proposal.id
                menu.addItem(item)
            }
        }
        menu.addItem(.separator())
        menu.addItem(item("Ask Groot…", #selector(typeQuestion), hotkey: .type))
        menu.addItem(
            item(
                session == nil ? "Start Conversation" : "End Conversation", #selector(toggleSessionItem),
                hotkey: .session))
        menu.addItem(item("New Conversation", #selector(newConversation)))
        menu.addItem(item("To-dos", #selector(showTodos), hotkey: .todos))
        menu.addItem(item("Changes in the Last Day", #selector(showHistory)))
        if let hotkeys {
            menu.addItem(.separator())
            menu.addItem(note("Hold \(hotkeys.label(.talk)) to talk"))
            menu.addItem(note("Hold \(hotkeys.label(.talkScreen)) to talk about your screen"))
            menu.addItem(note("Esc stops Groot"))
        }
        menu.addItem(.separator())
        let buddyItem = item("Show Buddy While Working", #selector(toggleBuddy), hotkey: .buddy)
        buddyItem.state = buddy.isEnabled ? .on : .off
        menu.addItem(buddyItem)
        let login = item("Open at Login", #selector(toggleLogin))
        login.state = SMAppService.mainApp.status == .enabled ? .on : .off
        menu.addItem(login)
        let quit = item("Quit Groot", #selector(quit))
        quit.keyEquivalent = "q"
        menu.addItem(quit)
        Task { await refreshProposals() }
    }

    /// The menu's first line: ready, in a conversation, or what is wrong.
    private var statusLine: String {
        if let trouble = services.first(where: { $0.state != .running }) { return trouble.statusLine }
        return session == nil ? "Groot is ready" : "Groot is in a conversation"
    }

    /// A menu item; with `hotkey`, it shows that hotkey's real combination.
    private func item(_ title: String, _ action: Selector, hotkey: Hotkeys.Key? = nil) -> NSMenuItem {
        let item = NSMenuItem(title: title, action: action, keyEquivalent: "")
        item.target = self
        if let hotkey, let shortcut = hotkeys?.shortcuts[hotkey] {
            item.keyEquivalent = shortcut.key
            item.keyEquivalentModifierMask = shortcut.modifiers
        }
        return item
    }

    private func note(_ title: String) -> NSMenuItem {
        let item = NSMenuItem(title: title, action: nil, keyEquivalent: "")
        item.isEnabled = false
        return item
    }

    @objc private func typeQuestion() { askTyped() }
    @objc private func showTodos() { toggleTodos() }

    /// What Groot changed in the last day: reminders, to-dos, memory, fills and holds.
    @objc private func showHistory() {
        panel.show(.history(nil))
        Task {
            let output = await Groot.run(["history", "--days", "1", "--json"])
            guard case .history = panel.model.mode else { return }
            guard output.status == 0, let data = output.stdout.data(using: .utf8),
                let entries = try? JSONDecoder().decode([HistoryEntry].self, from: data)
            else {
                let why = "Groot couldn't load what it changed. \(output.error)"
                panel.show(.result(title: "Changes in the last day", text: why, failed: true))
                return
            }
            panel.model.mode = .history(entries)
        }
    }

    /// The next question starts fresh instead of following up on the last answer.
    @objc private func newConversation() {
        Task {
            let output = await Groot.run(["new-conversation"])
            if output.status != 0 { fail(output.error) }
        }
    }
    @objc private func toggleBuddy() { buddy.toggle() }

    @objc private func grant(_ sender: NSMenuItem) {
        Permissions.request(sender.tag == 0 ? .accessibility : .screenRecording)
    }

    @objc private func review(_ sender: NSMenuItem) {
        guard let id = sender.representedObject as? String,
            let proposal = proposals.first(where: { $0.id == id })
        else { return }
        panel.show(.review(proposal))
    }

    @objc private func toggleLogin() {
        do {
            if SMAppService.mainApp.status == .enabled {
                try SMAppService.mainApp.unregister()
            } else {
                try SMAppService.mainApp.register()
            }
        } catch {
            fail("Could not change Open at Login: \(error.localizedDescription)")
        }
    }

    @objc private func quit() { NSApp.terminate(nil) }

    private func refreshProposals() async {
        let output = await Groot.run(["actions", "--json"])
        guard output.status == 0, let data = output.stdout.data(using: .utf8) else { return }
        proposals = (try? JSONDecoder().decode([Proposal].self, from: data)) ?? []
        statusItem.button?.title = proposals.isEmpty ? "" : " \(proposals.count)"
        statusItem.length = proposals.isEmpty ? NSStatusItem.squareLength : NSStatusItem.variableLength
    }

    // MARK: Feedback

    /// The menu bar glyph, the buddy and the panel's seedling always show the same state.
    private func setStatus(_ state: BuddyState) {
        status = state
        seedling.state = state
        if state != .listening { seedling.level = 0 }
        buddy.update()
        statusItem.button?.image = Seedling.glyph(state)
        guard state == .error || state == .stopped else { return }
        DispatchQueue.main.asyncAfter(deadline: .now() + 2) { [weak self] in
            MainActor.assumeIsolated {
                if self?.status == state { self?.setStatus(.idle) }
            }
        }
    }

    /// A typed question went wrong: said in the panel, under the question, which
    /// stays in the field to ask again.
    private func problem(_ message: String) {
        setStatus(.error)
        chime("Basso")
        panel.show(.problem(message))
    }

    private func fail(_ message: String) {
        setStatus(.error)
        chime("Basso")
        speak(message)
    }

    private func speak(_ text: String) {
        helperSpeech = say(text)
    }
}

// MARK: - Entry point

@main
enum Main {
    static func main() {
        let arguments = CommandLine.arguments
        if arguments.count >= 2, arguments[1] == "--self-test" {
            let fill = FillRules.selfTest()
            let control = ControlRules.selfTest()
            let session = Endpointer.selfTest()
            let confirm = SpokenAnswer.selfTest()
            exit(fill && control && session && confirm ? 0 : 1)
        }
        if arguments.count >= 3, arguments[1] == "--transcribe" {
            let locale = Locale(identifier: arguments.count > 3 ? arguments[3] : "en-IN")
            Task {
                let started = Date()
                do {
                    print(try await transcribe(file: arguments[2], locale: locale))
                    let seconds = String(format: "%.2fs\n", Date().timeIntervalSince(started))
                    FileHandle.standardError.write(Data(seconds.utf8))
                    exit(0)
                } catch {
                    FileHandle.standardError.write(Data("transcribe failed: \(error)\n".utf8))
                    exit(1)
                }
            }
            dispatchMain()
        }
        MainActor.assumeIsolated {
            let app = NSApplication.shared
            let delegate = App()
            app.delegate = delegate
            app.setActivationPolicy(.accessory)
            app.run()
        }
    }
}
