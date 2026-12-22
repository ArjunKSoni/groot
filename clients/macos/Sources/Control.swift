// Doing what the user asked on this Mac, one step at a time, while they watch.
//
// Groot's `computer` tool server sends each step (click, type, key, scroll,
// open an app or a site) to a small endpoint here: loopback only, with a fresh
// token written to helper.json, readable only by the user. Steps run only while
// the helper is waiting for an answer to a question it sent, Esc stops them for
// good, and ControlRules decides what is refused or needs the user's yes. A drag
// presses, moves and releases within one step, so the button is never left held.
//
// A task works in one app at a time: the one in front when the user asked, or
// the one Groot opened or last clicked. Before each step that app is brought to
// the front (to its desktop, if it is on another), because macOS drops clicks
// on windows of an app that isn't. The user's own pointer is never moved.
// Every step waits until the screen has answered it (ControlScreen.swift), then
// answers with a screenshot of the display that app is on, without Groot's own
// windows or any off-limits app. With several displays, the model may look at
// another one or move the task's window to it.

import AppKit
import ApplicationServices
import Carbon.HIToolbox
import Network
import ScreenCaptureKit

typealias JSON = [String: Any]

@MainActor
final class Controller {
    private enum State { case idle, active, stopped }

    private var state = State.idle
    /// Where confirmations show, and what steps aside while a step runs.
    private let panel: Panel
    /// How screenshot pixels map to screen points; set by the latest screenshot.
    private var geometry: Geometry?
    /// The confirmation on screen, if any: Esc or a click or a spoken reply answers it.
    private var confirmation: Confirmation?
    weak var voice: VoiceLink?
    private let pointer = ControlPointer()
    /// The app the task works in, kept in front while steps run.
    private var targetApp: NSRunningApplication? {
        didSet { chosenDisplay = nil }
    }
    /// A display the model asked to see; screenshots follow the task's app again
    /// once a step picks an app.
    private var chosenDisplay: CGDirectDisplayID?
    private(set) var didControl = false

    init(panel: Panel) {
        self.panel = panel
    }

    /// A question was sent: steps may run until it is answered or stopped.
    func begin() {
        state = .active
        didControl = false
        geometry = nil
        targetApp = Self.controllable(NSWorkspace.shared.frontmostApplication)
    }

    func end() {
        state = .idle
        pointer.hide()
        targetApp = nil
        geometry = nil
    }

    /// Whether a confirmation is waiting for the user's answer.
    var isAsking: Bool { confirmation != nil }

    /// Esc: refuse every further step of this task, and answer a pending confirmation no.
    func stop() {
        if state == .active { state = .stopped }
        pointer.hide()
        confirmation?.resolve(false)
    }

    func handle(_ command: JSON) async -> JSON {
        do {
            try checkActive()
            didControl = true
            let action = command["action"] as? String ?? ""
            if action == "confirm" {
                let approved = await ask(try Self.string(command, "text"))
                try checkActive()
                let note = approved ? "The user said yes: go ahead." : "The user said no: stop and tell them."
                return ["ok": true, "note": note]
            }
            panel.stepAside()
            let note = try await perform(action, command)
            try checkActive()
            try await bringForward()
            return ["ok": true, "note": note, "screen": try await screenshot()]
        } catch {
            return ["ok": false, "error": (error as? HelperError)?.description ?? "That step failed: \(error)"]
        }
    }

    private func checkActive() throws {
        switch state {
        case .idle: throw HelperError("Groot acts on this Mac only while answering a question from the helper.")
        case .stopped: throw HelperError("The user stopped the task with Esc. Stop and say so.")
        case .active: break
        }
    }

    private func perform(_ action: String, _ command: JSON) async throws -> String {
        if !["screenshot", "wait"].contains(action) && !Permissions.accessibility {
            throw HelperError("Groot needs Accessibility to act on this Mac: grant it from Groot's menu.")
        }
        if action == "type" || action == "key" { try await bringForward() }
        switch action {
        case "screenshot":
            if let number = command["display"] as? NSNumber { try choose(display: number.intValue) }
            return ""
        case "wait":
            try await Task.sleep(for: .seconds(min(10, max(0.5, try Self.number(command, "seconds")))))
            return "Waited."
        case "click":
            return try await click(command)
        case "drag":
            return try await drag(command)
        case "type":
            if let field = Self.optionalString(command, "field") { try await focus(field: field) }
            return try await type(try Self.string(command, "text"))
        case "key":
            let modifiers = Set((command["modifiers"] as? [String]) ?? [])
            return try await press(try Self.string(command, "key"), modifiers: modifiers)
        case "scroll":
            return try await scroll(command)
        case "open_app":
            return try await openApp(try Self.string(command, "name"))
        case "open_url":
            return try await openURL(try Self.string(command, "url"), in: command["app"] as? String)
        case "move_window":
            return try await moveWindow(to: command["display"])
        default:
            throw HelperError("Groot's helper doesn't know the step “\(action)”.")
        }
    }

    // MARK: Steps

    private func click(_ command: JSON) async throws -> String {
        let pixel = try Self.pixel(command)
        let name = Self.optionalString(command, "element")
        let original = try await aim(at: pixel, named: name)
        try await check(ControlRules.click(original.spot))
        let target = try await verified(original, at: pixel, named: name)
        let right = command["button"] as? String == "right"
        let clicks = min(3, max(1, Int(try Self.number(command, "clicks"))))
        let window = target.window, point = target.point
        let down: NSEvent.EventType = right ? .rightMouseDown : .leftMouseDown
        let up: NSEvent.EventType = right ? .rightMouseUp : .leftMouseUp
        pointer.show(at: point)
        defer { pointer.hide() }
        let watch = try await watching()
        // An open menu tracks the real pointer and ignores posted clicks, but
        // its items take a press. Never retry a press that may have succeeded.
        if !right, clicks == 1, let item = target.menuItem {
            let result = AXUIElementPerformAction(item, kAXPressAction as CFString)
            if result == .success {
                return try await settled(watch, "Chose the menu item.")
            }
            guard result == .actionUnsupported else { throw HelperError("Groot couldn't verify the click.") }
        }
        try Self.post(clicks: clicks, down, up, at: point, in: window)
        return try await settled(watch, clicks == 2 ? "Double-clicked." : "Clicked.")
    }

    private static func post(
        clicks: Int, _ down: NSEvent.EventType, _ up: NSEvent.EventType, at point: CGPoint, in window: ControlWindow
    ) throws {
        for count in 1...clicks {
            let press = try window.mouse(down, at: point, clicks: count)
            let release = try window.mouse(up, at: point, clicks: count)
            window.post(press)
            window.post(release)
        }
    }

    /// Clicks into the task app's field named `name`, so typing lands there.
    private func focus(field name: String) async throws {
        guard let app = targetApp, !app.isTerminated else {
            throw HelperError("There is no app to type in. Click into it, then ask again.")
        }
        try await bringForward()
        guard let window = ControlWindow.visible().first(where: { $0.pid == app.processIdentifier && $0.layer == 0 })
        else { throw HelperError("\(app.localizedName ?? "That app") has no window to type in.") }
        let found = try await Elements.named(
            name, roles: Elements.fields, in: window, near: CGPoint(x: window.frame.midX, y: window.frame.midY))
        let target = try Target(at: found.center, window: window, app: app)
        try await check(ControlRules.click(target.spot))
        try checkActive()
        pointer.show(at: found.center)
        defer { pointer.hide() }
        try Self.post(clicks: 1, .leftMouseDown, .leftMouseUp, at: found.center, in: window)
        try await Task.sleep(for: .milliseconds(150))
    }

    private func drag(_ command: JSON) async throws -> String {
        guard let pairs = command["points"] as? [[NSNumber]], pairs.count >= 2, pairs.allSatisfy({ $0.count == 2 })
        else { throw HelperError("A drag needs at least two [x, y] points.") }
        let pixels = pairs.map { (x: $0[0].intValue, y: $0[1].intValue) }
        let first = pixels[0], last = pixels[pixels.count - 1]
        let start = try await target(at: first), end = try await target(at: last)
        try await check(ControlRules.drag(from: start.spot, to: end.spot))
        let source = try await verified(start, at: first)
        _ = try await verified(end, at: last)
        let window = source.window
        let current = ControlWindow.visible()
        let path = try pixels.map { pixel in
            guard let geometry, let spot = ControlWindow.locate(
                try geometry.point(x: pixel.x, y: pixel.y), captured: geometry.windows, current: current),
                spot.window == window
            else { throw HelperError("Groot can only drag within one window.") }
            return spot.point
        }
        let right = command["button"] as? String == "right"
        let down: NSEvent.EventType = right ? .rightMouseDown : .leftMouseDown
        let dragged: NSEvent.EventType = right ? .rightMouseDragged : .leftMouseDragged
        let up: NSEvent.EventType = right ? .rightMouseUp : .leftMouseUp
        let flags = KeyCodes.flags(Set((command["modifiers"] as? [String]) ?? []))
        let strokes = Self.interpolated(path)
        let duration = min(10, max(0.1, (command["duration"] as? NSNumber)?.doubleValue ?? 0.5))
        let pause = max(0.001, duration / Double(strokes.count))
        let origin = path[0]

        pointer.show(at: origin)
        defer { pointer.hide() }
        let watch = try await watching()
        // Always have a matching release ready, even on cancellation or Esc.
        var release = try window.mouse(up, at: origin, flags: flags)
        do {
            window.post(try window.mouse(down, at: origin, flags: flags))
            defer { window.post(release) }
            for point in strokes.dropFirst() {
                try checkActive()
                let move = try window.mouse(dragged, at: point, flags: flags)
                release = try window.mouse(up, at: point, flags: flags)
                pointer.show(at: point)
                window.post(move)
                try await Task.sleep(for: .seconds(pause))
            }
        }
        return try await settled(watch, "Dragged.")
    }

    /// The path with a point at least every few screen points, so a stroke is
    /// continuous however far apart the model's points are.
    private static func interpolated(_ path: [CGPoint]) -> [CGPoint] {
        let spacing = 3.0
        var points = [path[0]]
        for (from, to) in zip(path, path.dropFirst()) {
            let steps = max(1, Int((hypot(to.x - from.x, to.y - from.y) / spacing).rounded(.up)))
            for step in 1...steps {
                let t = Double(step) / Double(steps)
                points.append(CGPoint(x: from.x + (to.x - from.x) * t, y: from.y + (to.y - from.y) * t))
            }
        }
        return points
    }

    private func type(_ text: String) async throws -> String {
        let app = try keyboardTarget(typing: true)
        let watch = try await watching()
        // Short runs of UTF-16, never splitting a character, typed as they are.
        var run: [UniChar] = []
        for character in text.replacingOccurrences(of: "\n", with: " ") {
            run += Array(String(character).utf16)
            if run.count >= 16 {
                try await typeRun(run, in: app)
                run = []
            }
        }
        if !run.isEmpty { try await typeRun(run, in: app) }
        return try await settled(watch, "Typed.")
    }

    private func typeRun(_ units: [UniChar], in app: NSRunningApplication) async throws {
        try checkActive()
        guard try keyboardTarget(typing: true) == app else { throw HelperError("The typing target changed.") }
        for keyDown in [true, false] {
            let event = CGEvent(keyboardEventSource: nil, virtualKey: 0, keyDown: keyDown)
            event?.flags = []
            event?.keyboardSetUnicodeString(stringLength: units.count, unicodeString: units)
            event?.postToPid(app.processIdentifier)
        }
        try await Task.sleep(for: .milliseconds(15))
    }

    private func press(_ key: String, modifiers: Set<String>) async throws -> String {
        guard let code = KeyCodes.code[key] else { throw HelperError("Groot can't press “\(key)”.") }
        let app = try keyboardTarget(typing: false)
        try await check(
            ControlRules.key(
                key, modifiers: modifiers, app: app.localizedName ?? "that app",
                bundleID: app.bundleIdentifier ?? ""))
        let flags = KeyCodes.flags(modifiers)
        try await bringForward()
        guard try keyboardTarget(typing: false) == app else { throw HelperError("The keyboard target changed.") }
        let watch = try await watching()
        for keyDown in [true, false] {
            let event = CGEvent(keyboardEventSource: nil, virtualKey: CGKeyCode(code), keyDown: keyDown)
            event?.flags = flags
            event?.postToPid(app.processIdentifier)
        }
        return try await settled(watch, "Pressed \((modifiers.sorted() + [key]).joined(separator: "+")).")
    }

    private func scroll(_ command: JSON) async throws -> String {
        let window: ControlWindow, point: CGPoint
        if command["x"] == nil {
            (window, point) = try await middleOfFrontWindow()
        } else {
            let target = try await target(at: try Self.pixel(command))
            (window, point) = (target.window, target.point)
        }
        let amount = Int32(min(25, max(1, try Self.number(command, "amount"))))
        let (vertical, horizontal): (Int32, Int32) =
            switch command["direction"] as? String {
            case "up": (amount, 0)
            case "left": (0, amount)
            case "right": (0, -amount)
            default: (-amount, 0)
            }
        pointer.show(at: point)
        defer { pointer.hide() }
        let watch = try await watching()
        window.post(try window.wheel(at: point, vertical: vertical, horizontal: horizontal))
        return try await settled(watch, "Scrolled.")
    }

    private func openApp(_ name: String) async throws -> String {
        let url = try Apps.find(name)
        let watch = try await watching(everyDisplay: true)
        let app = try await NSWorkspace.shared.openApplication(at: url, configuration: NSWorkspace.OpenConfiguration())
        targetApp = app
        return try await settled(watch, "Opened \(url.deletingPathExtension().lastPathComponent).", .opening)
    }

    private func openURL(_ address: String, in appName: String?) async throws -> String {
        guard let url = URL(string: address), ["http", "https"].contains(url.scheme?.lowercased() ?? "") else {
            throw HelperError("Groot opens only http and https addresses.")
        }
        let browser: URL
        if let appName, !appName.trimmingCharacters(in: .whitespaces).isEmpty {
            browser = try Apps.find(appName)
        } else if let handler = NSWorkspace.shared.urlForApplication(toOpen: url) {
            browser = handler
        } else {
            throw HelperError("No browser would open that address.")
        }
        if case .refuse(let reason) = ControlRules.app(Bundle(url: browser)?.bundleIdentifier ?? "") {
            throw HelperError(reason)
        }
        let watch = try await watching(everyDisplay: true)
        let app = try await NSWorkspace.shared.open(
            [url], withApplicationAt: browser, configuration: NSWorkspace.OpenConfiguration())
        targetApp = app
        return try await settled(watch, "Opened the address.", .opening)
    }

    /// Moves the task app's front window to display `choice` (a number, or
    /// "next" for the one after its own), centred and shrunk to fit.
    private func moveWindow(to choice: Any?) async throws -> String {
        guard let app = targetApp, !app.isTerminated else {
            throw HelperError("There is no app window to move. Click into it, then ask again.")
        }
        let name = app.localizedName ?? "That app"
        try await bringForward()
        let element = AXUIElementCreateApplication(app.processIdentifier)
        guard
            let window = AX.element(element, kAXFocusedWindowAttribute) ?? AX.element(element, kAXMainWindowAttribute),
            let frame = AX.frame(window)
        else { throw HelperError("\(name) has no window to move.") }
        let displays = Display.all()
        guard displays.count > 1 else { throw HelperError("This Mac has only one display.") }
        let current = Display.most(of: frame, in: displays)
        let destination: Display
        switch choice {
        case let number as NSNumber:
            guard let found = displays.first(where: { $0.number == number.intValue }) else {
                throw HelperError("There is no display \(number.intValue): this Mac has \(displays.count).")
            }
            destination = found
        case "next" as String:
            destination = displays[(current?.number ?? 0) % displays.count]
        default:
            throw HelperError("“display” must be a display number or \"next\".")
        }
        if destination == current {
            throw HelperError("\(name) is already on display \(destination.number) (\(destination.name)).")
        }
        let place = destination.placement(for: frame.size)
        let watch = try await watching(everyDisplay: true)
        var origin = place.origin, size = place.size
        guard let position = AXValueCreate(.cgPoint, &origin), let extent = AXValueCreate(.cgSize, &size),
            AXUIElementSetAttributeValue(window, kAXPositionAttribute as CFString, position) == .success
        else { throw HelperError("Groot couldn't move \(name)'s window. Is it full screen?") }
        if size != frame.size {
            AXUIElementSetAttributeValue(window, kAXSizeAttribute as CFString, extent)
            AXUIElementSetAttributeValue(window, kAXPositionAttribute as CFString, position)
        }
        guard let moved = AX.frame(window), Display.most(of: moved, in: displays) == destination else {
            throw HelperError("\(name)'s window didn't move. Is it full screen?")
        }
        return try await settled(watch, "Moved \(name) to display \(destination.number) (\(destination.name)).")
    }

    // MARK: Seeing

    /// The display the task's app is on (else the one with the user's pointer)
    /// as a JPEG no larger than the screen captures Groot sends, without
    /// Groot's own windows or any off-limits app.
    private func screenshot() async throws -> JSON {
        guard Permissions.screenRecording else {
            throw HelperError("Groot needs Screen Recording to see the screen: grant it from Groot's menu.")
        }
        let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
        let windows = ControlWindow.visible()
        let displays = Display.all()
        guard let shown = taskDisplay(displays, windows: windows),
            let display = content.displays.first(where: { $0.displayID == shown.id })
        else { throw HelperError("Groot couldn't find a display.") }
        let hidden = content.applications.filter(Self.hidden)
        let filter = SCContentFilter(display: display, excludingApplications: hidden, exceptingWindows: [])
        let scale = Double(filter.pointPixelScale)
        let pixels = (width: Double(display.width) * scale, height: Double(display.height) * scale)
        let shrink = min(1, ScreenGrab.longestEdge / max(pixels.width, pixels.height, 1))
        let config = SCStreamConfiguration()
        config.width = Int(pixels.width * shrink)
        config.height = Int(pixels.height * shrink)
        config.showsCursor = false
        let image = try await SCScreenshotManager.captureImage(contentFilter: filter, configuration: config)
        guard
            let jpeg = NSBitmapImageRep(cgImage: image).representation(
                using: .jpeg, properties: [.compressionFactor: 0.7])
        else { throw HelperError("Groot couldn't encode the screenshot.") }
        try checkActive()
        geometry = Geometry(
            windows: windows,
            width: image.width, height: image.height,
            pointsPerPixel: Double(display.width) / Double(image.width),
            display: shown.id, bounds: shown.bounds)
        return [
            "image_base64": jpeg.base64EncodedString(), "width": image.width, "height": image.height,
            "app": NSWorkspace.shared.frontmostApplication?.localizedName ?? "",
            "display": shown.number, "displays": displays.count, "display_name": shown.name,
        ]
    }

    /// The display a task step is about: the one the model asked to see, else
    /// the one holding most of the task app's front window, else the one with
    /// the user's pointer.
    private func taskDisplay(_ displays: [Display], windows: [ControlWindow]) -> Display? {
        if let chosen = displays.first(where: { $0.id == chosenDisplay }) { return chosen }
        if let app = targetApp,
            let window = windows.first(where: { $0.pid == app.processIdentifier && $0.layer == 0 }),
            let display = Display.most(of: window.frame, in: displays)
        {
            return display
        }
        let pointer = CGEvent(source: nil)?.location ?? .zero
        return displays.first { $0.bounds.contains(pointer) } ?? displays.first
    }

    /// Screenshots show display `number` until a step picks an app.
    private func choose(display number: Int) throws {
        let displays = Display.all()
        guard let display = displays.first(where: { $0.number == number }) else {
            throw HelperError("There is no display \(number): this Mac has \(displays.count).")
        }
        chosenDisplay = display.id
    }

    /// Never in a screenshot: Groot's own windows and off-limits apps.
    private static func hidden(_ app: SCRunningApplication) -> Bool {
        app.processID == getpid() || ControlRules.offLimits.contains(app.bundleIdentifier)
    }

    /// Starts watching the task's display (or every display, for a step that
    /// may put a window on any of them) just before a step acts. Nil without
    /// Screen Recording: the step then waits a fixed time.
    private func watching(everyDisplay: Bool = false) async throws -> ScreenWatch? {
        guard Permissions.screenRecording else { return nil }
        let displays = Display.all()
        let watched =
            everyDisplay
            ? displays.map(\.id) : taskDisplay(displays, windows: ControlWindow.visible()).map { [$0.id] } ?? []
        return try await ScreenWatch.start(watched, hidden: Self.hidden)
    }

    /// `note` once the screen has answered the step, saying so when nothing
    /// changed, so the model doesn't take a step that did nothing as done.
    private func settled(_ watch: ScreenWatch?, _ note: String, _ patience: Patience = .input) async throws
        -> String
    {
        guard let watch else {
            try await Task.sleep(for: patience == .input ? .milliseconds(600) : .seconds(2))
            return note
        }
        let changed = try await watch.settle(
            on: { [self] in taskDisplay(Display.all(), windows: ControlWindow.visible())?.id }, patience: patience,
            check: { [self] in try checkActive() })
        return changed ? note : "\(note) The screen didn't change."
    }

    // MARK: Asking the user

    /// Says and shows what Groot is about to do, and waits for Do it or Stop,
    /// clicked or said (Confirm.swift).
    private func ask(_ what: String) async -> Bool {
        let confirmation = Confirmation(what, panel: panel)
        self.confirmation = confirmation
        let approved = await confirmation.ask(voice: voice)
        self.confirmation = nil
        try? await Task.sleep(for: .milliseconds(300))
        return approved
    }

    private func check(_ decision: ControlDecision) async throws {
        switch decision {
        case .allow: return
        case .refuse(let reason): throw HelperError(reason)
        case .confirm(let what):
            guard await ask(what) else { throw HelperError("The user said no to: \(what). Stop and tell them.") }
            try checkActive()
        }
    }

    // MARK: Plumbing

    /// An app Groot may work in: not Groot itself and not off limits.
    private static func controllable(_ app: NSRunningApplication?) -> NSRunningApplication? {
        guard let app, !app.isTerminated, app.processIdentifier != getpid(),
            ControlRules.app(app.bundleIdentifier ?? "") == .allow
        else { return nil }
        return app
    }

    /// Brings the task's app to the front, switching to its desktop if it is on
    /// another one, unless it is there already. macOS doesn't let an app in the
    /// background activate another, so this goes through Accessibility.
    private func bringForward() async throws {
        guard let app = targetApp, Permissions.accessibility else { return }
        let name = app.localizedName ?? "The app"
        guard !app.isTerminated else {
            targetApp = nil
            throw HelperError("\(name) has quit.")
        }
        let pid = app.processIdentifier
        let inFront = { NSWorkspace.shared.frontmostApplication?.processIdentifier == pid }
        if inFront() { return }
        let element = AXUIElementCreateApplication(pid)
        guard AXUIElementSetAttributeValue(element, kAXFrontmostAttribute as CFString, kCFBooleanTrue) == .success
        else { throw HelperError("Groot couldn't bring \(name) to the front.") }
        var waited = 0
        while !inFront() {
            guard waited < 40 else { throw HelperError("Groot couldn't bring \(name) to the front.") }
            try await Task.sleep(for: .milliseconds(50))
            waited += 1
        }
        // Switching desktops animates: wait for the app's windows, then for them to settle.
        waited = 0
        while waited < 20, !ControlWindow.visible().contains(where: { $0.pid == pid }) {
            try await Task.sleep(for: .milliseconds(50))
            waited += 1
        }
        try await Task.sleep(for: .milliseconds(300))
    }

    /// Puts `window` above its app's other windows, so it takes the click
    /// instead of handing it to the window that was in front of it.
    private func raise(_ window: ControlWindow) async throws {
        guard window.layer == 0,
            ControlWindow.visible().first(where: { $0.pid == window.pid && $0.layer == 0 }) != window
        else { return }
        let windows = AX.value(AXUIElementCreateApplication(window.pid), kAXWindowsAttribute) as? [AXUIElement] ?? []
        guard let match = windows.first(where: { AX.frame($0) == window.frame }) else { return }
        AXUIElementPerformAction(match, kAXRaiseAction as CFString)
        try await Task.sleep(for: .milliseconds(150))
    }

    /// The task's app, in front. Text goes only into a field Groot can see
    /// is not a password field; a key, also when nothing is focused.
    private func keyboardTarget(typing: Bool) throws -> NSRunningApplication {
        guard let app = targetApp, !app.isTerminated,
            NSWorkspace.shared.frontmostApplication?.processIdentifier == app.processIdentifier
        else { throw HelperError("Groot couldn't verify the keyboard target. Stop and tell the user.") }
        let focus = AX.element(AXUIElementCreateApplication(app.processIdentifier), kAXFocusedUIElementAttribute)
        if typing, focus == nil {
            throw HelperError("Nothing is focused in \(app.localizedName ?? "that app"). Click the field first.")
        }
        let decision = ControlRules.type(
            role: focus.flatMap { AX.string($0, kAXRoleAttribute) } ?? "",
            subrole: focus.flatMap { AX.string($0, kAXSubroleAttribute) }, bundleID: app.bundleIdentifier ?? "")
        if case .refuse(let reason) = decision { throw HelperError(reason) }
        return app
    }

    /// What the latest screenshot showed at `pixel`, and where it is now. Its
    /// app becomes the task's app and comes to the front, with that window on top.
    private func target(at pixel: (x: Int, y: Int)) async throws -> Target {
        guard let geometry else {
            throw HelperError("Take a screenshot first: coordinates are pixels in the latest screenshot.")
        }
        let seen = try geometry.point(x: pixel.x, y: pixel.y)
        guard let window = geometry.windows.first(where: { $0.frame.contains(seen) }) else {
            throw HelperError("There is no app window at that point.")
        }
        guard let app = NSRunningApplication(processIdentifier: window.pid), let bundleID = app.bundleIdentifier
        else { throw HelperError("Groot couldn't tell which app is at that point.") }
        if case .refuse(let reason) = ControlRules.app(bundleID) { throw HelperError(reason) }
        targetApp = app
        try await bringForward()
        try await raise(window)
        guard let spot = ControlWindow.locate(seen, captured: geometry.windows, current: ControlWindow.visible())
        else { throw HelperError("That window has closed, changed size or is covered. Take a new screenshot.") }
        return try Target(at: spot.point, window: spot.window, app: app)
    }

    /// The middle of the task app's front window: where a scroll without a
    /// point goes, so "scroll down" needs no screenshot first.
    private func middleOfFrontWindow() async throws -> (ControlWindow, CGPoint) {
        guard let app = targetApp, !app.isTerminated else {
            throw HelperError("There is no app to scroll. Click into it, then ask again.")
        }
        try await bringForward()
        guard let window = ControlWindow.visible().first(where: { $0.pid == app.processIdentifier && $0.layer == 0 })
        else { throw HelperError("\(app.localizedName ?? "That app") has no window to scroll.") }
        return (window, CGPoint(x: window.frame.midX, y: window.frame.midY))
    }

    /// The spot at `pixel` or, given a name, the control so named nearest it
    /// in the same window (ControlElements.swift).
    private func aim(at pixel: (x: Int, y: Int), named name: String?) async throws -> Target {
        let spot = try await target(at: pixel)
        guard let name else { return spot }
        let found = try await Elements.named(name, roles: Elements.clickable, in: spot.window, near: spot.point)
        return try Target(at: found.center, window: spot.window, app: spot.app)
    }

    private func verified(_ original: Target, at pixel: (x: Int, y: Int), named name: String? = nil)
        async throws -> Target
    {
        try checkActive()
        let latest = try await aim(at: pixel, named: name)
        // By name, the same control must still be where it was: not another one
        // with that name that moved closer.
        guard original.window.id == latest.window.id, original.label == latest.label,
            name == nil || hypot(original.point.x - latest.point.x, original.point.y - latest.point.y) < 2
        else {
            throw HelperError("The target changed before Groot could act.")
        }
        return latest
    }

    private static func pixel(_ command: JSON) throws -> (x: Int, y: Int) {
        (Int(try number(command, "x")), Int(try number(command, "y")))
    }

    private static func string(_ command: JSON, _ key: String) throws -> String {
        guard let value = command[key] as? String, !value.isEmpty else { throw HelperError("“\(key)” is missing.") }
        return value
    }

    private static func optionalString(_ command: JSON, _ key: String) -> String? {
        guard let value = command[key] as? String, !value.trimmingCharacters(in: .whitespaces).isEmpty else {
            return nil
        }
        return value
    }

    private static func number(_ command: JSON, _ key: String) throws -> Double {
        guard let value = command[key] as? NSNumber else { throw HelperError("“\(key)” is missing.") }
        return value.doubleValue
    }
}

/// Screenshot pixels to screen points, for the display the screenshot showed.
private struct Geometry {
    let windows: [ControlWindow]
    let width: Int
    let height: Int
    let pointsPerPixel: Double
    /// The display the screenshot showed, and where it was then.
    let display: CGDirectDisplayID
    let bounds: CGRect

    func point(x: Int, y: Int) throws -> CGPoint {
        guard (0..<width).contains(x), (0..<height).contains(y) else {
            throw HelperError("(\(x), \(y)) is outside the screenshot, which is \(width)x\(height) pixels.")
        }
        guard CGDisplayIsActive(display) != 0, CGDisplayBounds(display) == bounds else {
            throw HelperError("The display changed since that screenshot. Take a new one.")
        }
        return CGPoint(
            x: bounds.minX + Double(x) * pointsPerPixel, y: bounds.minY + Double(y) * pointsPerPixel)
    }
}

/// What is under a point now: the window there and its app, and the label of
/// the button (or link, or menu item) a click would press.
private struct Target {
    let window: ControlWindow
    /// Where on the screen that spot is now.
    let point: CGPoint
    let app: NSRunningApplication
    let label: String?
    /// The item, when the point is on an open menu or pop-up's item.
    let menuItem: AXUIElement?

    var spot: Spot {
        Spot(label: label, app: app.localizedName ?? "that app", bundleID: app.bundleIdentifier ?? "")
    }

    private static let pressable: Set<String> = [
        "AXButton", "AXLink", "AXMenuItem", "AXMenuButton", "AXPopUpButton", "AXCheckBox", "AXRadioButton",
    ]

    init(at point: CGPoint, window: ControlWindow, app: NSRunningApplication) throws {
        self.window = window
        self.point = point
        self.app = app
        // Asked of the app itself, so Groot's own click-through windows never answer.
        var found: AXUIElement?
        guard
            AXUIElementCopyElementAtPosition(
                AXUIElementCreateApplication(window.pid), Float(point.x), Float(point.y), &found) == .success,
            var element = found
        else {
            label = nil
            menuItem = nil
            return
        }
        if AX.string(element, kAXRoleAttribute) == "AXSecureTextField"
            || AX.string(element, kAXSubroleAttribute) == kAXSecureTextFieldSubrole
        {
            throw HelperError("Groot doesn't control password fields.")
        }
        let own = Self.text(of: element)
        for _ in 0..<4 {
            let role = AX.string(element, kAXRoleAttribute) ?? ""
            if Self.pressable.contains(role) {
                label = Self.text(of: element) ?? own
                menuItem = role == "AXMenuItem" && window.layer > 0 ? element : nil
                return
            }
            guard let parent = AX.element(element, kAXParentAttribute) else { break }
            element = parent
        }
        label = own
        menuItem = nil
    }

    private static func text(of element: AXUIElement) -> String? {
        [kAXTitleAttribute, kAXDescriptionAttribute, kAXValueAttribute]
            .lazy.compactMap { AX.string(element, $0) }
            .first { !$0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }
    }
}

/// Finding an installed app by the name the user would say.
private enum Apps {
    private static let folders = [
        "/Applications", "/Applications/Utilities", "/System/Applications", "/System/Applications/Utilities",
        NSHomeDirectory() + "/Applications",
    ]

    /// The app called `name` (or whose name contains it), unless it is off limits.
    @MainActor static func find(_ name: String) throws -> URL {
        let wanted = name.lowercased().replacingOccurrences(of: ".app", with: "")
            .trimmingCharacters(in: .whitespaces)
        let running = NSWorkspace.shared.runningApplications.first { $0.localizedName?.lowercased() == wanted }
        let installed = folders.flatMap { folder in
            ((try? FileManager.default.contentsOfDirectory(atPath: folder)) ?? [])
                .filter { $0.hasSuffix(".app") }
                .map { URL(fileURLWithPath: folder).appendingPathComponent($0) }
        }
        let named = { (url: URL) in url.deletingPathExtension().lastPathComponent.lowercased() }
        guard
            let url = running?.bundleURL ?? installed.first(where: { named($0) == wanted })
                ?? installed.first(where: { named($0).contains(wanted) })
        else { throw HelperError("There is no app called “\(name)” on this Mac.") }
        if case .refuse(let reason) = ControlRules.app(Bundle(url: url)?.bundleIdentifier ?? "") {
            throw HelperError(reason)
        }
        return url
    }
}

private enum KeyCodes {
    private static let modifiers: [(String, CGEventFlags)] = [
        ("command", .maskCommand), ("shift", .maskShift), ("option", .maskAlternate), ("control", .maskControl),
    ]

    static func flags(_ names: Set<String>) -> CGEventFlags {
        var flags = CGEventFlags()
        for (name, flag) in modifiers where names.contains(name) { flags.insert(flag) }
        return flags
    }

    static let code: [String: Int] = {
        var codes: [String: Int] = [
            "return": kVK_Return, "tab": kVK_Tab, "escape": kVK_Escape, "space": kVK_Space,
            "delete": kVK_Delete, "forward_delete": kVK_ForwardDelete, "up": kVK_UpArrow,
            "down": kVK_DownArrow, "left": kVK_LeftArrow, "right": kVK_RightArrow, "home": kVK_Home,
            "end": kVK_End, "page_up": kVK_PageUp, "page_down": kVK_PageDown,
            "f1": kVK_F1, "f2": kVK_F2, "f3": kVK_F3, "f4": kVK_F4, "f5": kVK_F5, "f6": kVK_F6,
            "f7": kVK_F7, "f8": kVK_F8, "f9": kVK_F9, "f10": kVK_F10, "f11": kVK_F11, "f12": kVK_F12,
            "0": kVK_ANSI_0, "1": kVK_ANSI_1, "2": kVK_ANSI_2, "3": kVK_ANSI_3, "4": kVK_ANSI_4,
            "5": kVK_ANSI_5, "6": kVK_ANSI_6, "7": kVK_ANSI_7, "8": kVK_ANSI_8, "9": kVK_ANSI_9,
            "[": kVK_ANSI_LeftBracket, "]": kVK_ANSI_RightBracket,
        ]
        let letters = [
            kVK_ANSI_A, kVK_ANSI_B, kVK_ANSI_C, kVK_ANSI_D, kVK_ANSI_E, kVK_ANSI_F, kVK_ANSI_G, kVK_ANSI_H,
            kVK_ANSI_I, kVK_ANSI_J, kVK_ANSI_K, kVK_ANSI_L, kVK_ANSI_M, kVK_ANSI_N, kVK_ANSI_O, kVK_ANSI_P,
            kVK_ANSI_Q, kVK_ANSI_R, kVK_ANSI_S, kVK_ANSI_T, kVK_ANSI_U, kVK_ANSI_V, kVK_ANSI_W, kVK_ANSI_X,
            kVK_ANSI_Y, kVK_ANSI_Z,
        ]
        for (letter, code) in zip("abcdefghijklmnopqrstuvwxyz", letters) { codes[String(letter)] = code }
        return codes
    }()
}

/// The loopback endpoint Groot's computer server sends steps to.
final class ControlServer {
    private static let maxRequest = 64 * 1024
    private let listener: NWListener
    private let token = (0..<32).map { _ in String(format: "%02x", UInt8.random(in: .min ... .max)) }.joined()
    private let linkPath: URL
    private let queue = DispatchQueue(label: "local.groot.control")
    private let handle: @MainActor (JSON) async -> JSON

    init?(linkPath: URL, handle: @escaping @MainActor (JSON) async -> JSON) {
        let parameters = NWParameters.tcp
        parameters.requiredLocalEndpoint = .hostPort(host: .ipv4(.loopback), port: .any)
        guard let listener = try? NWListener(using: parameters) else { return nil }
        self.listener = listener
        self.linkPath = linkPath
        self.handle = handle
        listener.stateUpdateHandler = { [weak self] state in
            if case .ready = state { self?.publish() }
        }
        listener.newConnectionHandler = { [weak self] connection in self?.accept(connection) }
        listener.start(queue: queue)
    }

    func stop() {
        listener.cancel()
        try? FileManager.default.removeItem(at: linkPath)
    }

    /// The port and token, readable only by the user, for the computer server.
    private func publish() {
        guard let port = listener.port?.rawValue,
            let data = try? JSONSerialization.data(withJSONObject: ["port": Int(port), "token": token])
        else { return }
        try? FileManager.default.removeItem(at: linkPath)
        FileManager.default.createFile(atPath: linkPath.path, contents: data, attributes: [.posixPermissions: 0o600])
    }

    private func accept(_ connection: NWConnection) {
        connection.start(queue: queue)
        receive(connection, buffer: Data())
    }

    private func receive(_ connection: NWConnection, buffer: Data) {
        connection.receive(minimumIncompleteLength: 1, maximumLength: Self.maxRequest) {
            [weak self] data, _, done, error in
            guard let self else { return }
            var buffer = buffer
            if let data { buffer.append(data) }
            if buffer.count > Self.maxRequest { return self.refuse(connection, 413, "Too large.") }
            guard let request = HTTPRequest(buffer) else {
                if done || error != nil { connection.cancel() } else { self.receive(connection, buffer: buffer) }
                return
            }
            self.serve(request, on: connection)
        }
    }

    private func serve(_ request: HTTPRequest, on connection: NWConnection) {
        guard request.method == "POST", request.path == "/control" else {
            return refuse(connection, 404, "Not found.")
        }
        guard request.headers["authorization"] == "Bearer \(token)" else {
            return refuse(connection, 401, "Wrong token.")
        }
        guard let command = (try? JSONSerialization.jsonObject(with: request.body)) as? JSON else {
            return refuse(connection, 400, "Not a JSON object.")
        }
        Task { @MainActor in
            let reply = await self.handle(command)
            self.respond(connection, 200, reply)
        }
    }

    private func refuse(_ connection: NWConnection, _ status: Int, _ reason: String) {
        respond(connection, status, ["ok": false, "error": reason])
    }

    private func respond(_ connection: NWConnection, _ status: Int, _ body: JSON) {
        let data = (try? JSONSerialization.data(withJSONObject: body)) ?? Data("{}".utf8)
        let head =
            "HTTP/1.1 \(status) \(status == 200 ? "OK" : "Error")\r\nContent-Type: application/json\r\n"
            + "Content-Length: \(data.count)\r\nConnection: close\r\n\r\n"
        connection.send(content: Data(head.utf8) + data, completion: .contentProcessed { _ in connection.cancel() })
    }
}

/// One HTTP/1.1 request with a Content-Length body; nil until it has all arrived.
private struct HTTPRequest {
    let method: String
    let path: String
    let headers: [String: String]
    let body: Data

    init?(_ buffer: Data) {
        guard let end = buffer.range(of: Data("\r\n\r\n".utf8)) else { return nil }
        let lines = String(decoding: buffer[..<end.lowerBound], as: UTF8.self).components(separatedBy: "\r\n")
        let start = lines.first?.split(separator: " ") ?? []
        guard start.count >= 2 else { return nil }
        var headers: [String: String] = [:]
        for line in lines.dropFirst() {
            guard let colon = line.firstIndex(of: ":") else { continue }
            headers[line[..<colon].lowercased()] = line[line.index(after: colon)...]
                .trimmingCharacters(in: .whitespaces)
        }
        let length = Int(headers["content-length"] ?? "0") ?? 0
        let body = buffer[end.upperBound...]
        guard body.count >= length else { return nil }
        method = String(start[0])
        path = String(start[1])
        self.headers = headers
        self.body = Data(body.prefix(length))
    }
}
