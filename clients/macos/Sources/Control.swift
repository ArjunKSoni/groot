// Doing what the user asked on this Mac, one step at a time, while they watch.
//
// Groot's `computer` tool server sends each step (click, type, key, scroll,
// open an app or a site) to a small endpoint here: loopback only, with a fresh
// token written to helper.json, readable only by the user. Steps run only while
// the helper is waiting for an answer to a question it sent, Esc stops them for
// good, and ControlRules decides what is refused or needs the user's yes. A drag
// presses, moves and releases within one step, so the button is never left held.
// Every
// step answers with a screenshot of the main display, without Groot's own
// windows or any off-limits app.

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
    /// The language spoken replies to a confirmation are heard in.
    var locale = Locale(identifier: "en-IN")
    /// Lets Esc through to an app while Groot presses it (Esc is Groot's stop key).
    var escapeHotkey: ((Bool) -> Void)?
    /// When Groot last pressed a key, so its own keys aren't taken for hotkeys.
    private(set) var lastKeyPosted = Date.distantPast

    init(panel: Panel) {
        self.panel = panel
    }

    /// A question was sent: steps may run until it is answered or stopped.
    func begin() {
        state = .active
        geometry = nil
    }

    func end() { state = .idle }

    /// Whether a confirmation is waiting for the user's answer.
    var isAsking: Bool { confirmation != nil }

    /// Esc: refuse every further step of this task, and answer a pending confirmation no.
    func stop() {
        if state == .active { state = .stopped }
        confirmation?.resolve(false)
    }

    func handle(_ command: JSON) async -> JSON {
        do {
            try checkActive()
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
        if action != "screenshot" && action != "wait" && !Permissions.accessibility {
            throw HelperError("Groot needs Accessibility to act on this Mac: grant it from Groot's menu.")
        }
        switch action {
        case "screenshot":
            return ""
        case "wait":
            try await Task.sleep(for: .seconds(min(10, max(0.5, try Self.number(command, "seconds")))))
            return "Waited."
        case "click":
            return try await click(command)
        case "drag":
            return try await drag(command)
        case "type":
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
        default:
            throw HelperError("Groot's helper doesn't know the step “\(action)”.")
        }
    }

    // MARK: Steps

    private func click(_ command: JSON) async throws -> String {
        let point = try self.point(command)
        let target = Target.at(point)
        if target.pid == getpid() { throw HelperError("That is Groot's own window.") }
        try await check(ControlRules.click(target.spot))
        let right = command["button"] as? String == "right"
        let clicks = min(3, max(1, Int(try Self.number(command, "clicks"))))
        let (down, up, button): (CGEventType, CGEventType, CGMouseButton) =
            right ? (.rightMouseDown, .rightMouseUp, .right) : (.leftMouseDown, .leftMouseUp, .left)
        post(CGEvent(mouseEventSource: nil, mouseType: .mouseMoved, mouseCursorPosition: point, mouseButton: button))
        try await Task.sleep(for: .milliseconds(40))
        for count in 1...clicks {
            for type in [down, up] {
                let event = CGEvent(mouseEventSource: nil, mouseType: type, mouseCursorPosition: point, mouseButton: button)
                event?.setIntegerValueField(.mouseEventClickState, value: Int64(count))
                post(event)
            }
        }
        try await settle()
        return clicks == 2 ? "Double-clicked." : "Clicked."
    }

    private func drag(_ command: JSON) async throws -> String {
        guard let pairs = command["points"] as? [[NSNumber]], pairs.count >= 2, pairs.allSatisfy({ $0.count == 2 })
        else { throw HelperError("A drag needs at least two [x, y] points.") }
        let path = try pairs.map { try point(x: $0[0].intValue, y: $0[1].intValue) }
        let (start, end) = (Target.at(path[0]), Target.at(path[path.count - 1]))
        if start.pid == getpid() || end.pid == getpid() { throw HelperError("That is Groot's own window.") }
        try await check(ControlRules.drag(from: start.spot, to: end.spot))
        let right = command["button"] as? String == "right"
        let (down, dragged, up, button): (CGEventType, CGEventType, CGEventType, CGMouseButton) =
            right
            ? (.rightMouseDown, .rightMouseDragged, .rightMouseUp, .right)
            : (.leftMouseDown, .leftMouseDragged, .leftMouseUp, .left)
        let flags = KeyCodes.flags(Set((command["modifiers"] as? [String]) ?? []))
        let strokes = Self.interpolated(path)
        let duration = min(10, max(0.1, (command["duration"] as? NSNumber)?.doubleValue ?? 0.5))
        let pause = max(0.001, duration / Double(strokes.count))

        post(mouse(.mouseMoved, at: path[0], button, flags: []))
        try await Task.sleep(for: .milliseconds(40))
        post(mouse(down, at: path[0], button, flags: flags))
        var reached = path[0]
        for point in strokes.dropFirst() {
            if state != .active { break }  // Esc: let go where the pointer is
            post(mouse(dragged, at: point, button, flags: flags))
            reached = point
            // Never thrown out of: whatever happens, the button is released below.
            try? await Task.sleep(for: .seconds(pause))
        }
        post(mouse(up, at: reached, button, flags: flags))
        try await settle()
        return state == .active ? "Dragged." : "Let go: the user stopped the task."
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

    private func mouse(_ type: CGEventType, at point: CGPoint, _ button: CGMouseButton, flags: CGEventFlags)
        -> CGEvent?
    {
        let event = CGEvent(mouseEventSource: nil, mouseType: type, mouseCursorPosition: point, mouseButton: button)
        event?.flags = flags
        event?.setIntegerValueField(.mouseEventClickState, value: 1)
        return event
    }

    private func type(_ text: String) async throws -> String {
        let front = try frontApp()
        let focused = FocusTarget.focusedElement()
        let role = focused.flatMap { AX.string($0, kAXRoleAttribute) } ?? ""
        let subrole = focused.flatMap { AX.string($0, kAXSubroleAttribute) }
        try await check(ControlRules.type(role: role, subrole: subrole, bundleID: front.bundleIdentifier ?? ""))
        // Short runs of UTF-16, never splitting a character, typed as they are.
        var run: [UniChar] = []
        for character in text.replacingOccurrences(of: "\n", with: " ") {
            run += Array(String(character).utf16)
            if run.count >= 16 {
                try await typeRun(run)
                run = []
            }
        }
        if !run.isEmpty { try await typeRun(run) }
        try await settle()
        return "Typed."
    }

    private func typeRun(_ units: [UniChar]) async throws {
        for keyDown in [true, false] {
            let event = CGEvent(keyboardEventSource: nil, virtualKey: 0, keyDown: keyDown)
            event?.keyboardSetUnicodeString(stringLength: units.count, unicodeString: units)
            post(event, key: true)
        }
        try await Task.sleep(for: .milliseconds(15))
    }

    private func press(_ key: String, modifiers: Set<String>) async throws -> String {
        guard let code = KeyCodes.code[key] else { throw HelperError("Groot can't press “\(key)”.") }
        let front = try frontApp()
        try await check(
            ControlRules.key(
                key, modifiers: modifiers, app: front.localizedName ?? "that app",
                bundleID: front.bundleIdentifier ?? ""))
        let flags = KeyCodes.flags(modifiers)
        let escape = key == "escape"
        if escape { escapeHotkey?(false) }
        for keyDown in [true, false] {
            let event = CGEvent(keyboardEventSource: nil, virtualKey: CGKeyCode(code), keyDown: keyDown)
            event?.flags = flags
            post(event, key: true)
        }
        try await settle()
        if escape { escapeHotkey?(true) }
        return "Pressed \((modifiers.sorted() + [key]).joined(separator: "+"))."
    }

    private func scroll(_ command: JSON) async throws -> String {
        let point = try self.point(command)
        let target = Target.at(point)
        if case .refuse(let reason) = ControlRules.app(target.bundleID) { throw HelperError(reason) }
        let amount = Int32(min(25, max(1, try Self.number(command, "amount"))))
        let (vertical, horizontal): (Int32, Int32) =
            switch command["direction"] as? String {
            case "up": (amount, 0)
            case "left": (0, amount)
            case "right": (0, -amount)
            default: (-amount, 0)
            }
        post(CGEvent(mouseEventSource: nil, mouseType: .mouseMoved, mouseCursorPosition: point, mouseButton: .left))
        post(
            CGEvent(
                scrollWheelEvent2Source: nil, units: .line, wheelCount: 2, wheel1: vertical, wheel2: horizontal,
                wheel3: 0))
        try await settle()
        return "Scrolled."
    }

    private func openApp(_ name: String) async throws -> String {
        let url = try Apps.find(name)
        let configuration = NSWorkspace.OpenConfiguration()
        configuration.activates = true
        _ = try await NSWorkspace.shared.openApplication(at: url, configuration: configuration)
        try await Task.sleep(for: .milliseconds(1500))
        return "Opened \(url.deletingPathExtension().lastPathComponent)."
    }

    private func openURL(_ address: String, in appName: String?) async throws -> String {
        guard let url = URL(string: address), ["http", "https"].contains(url.scheme?.lowercased() ?? "") else {
            throw HelperError("Groot opens only http and https addresses.")
        }
        let configuration = NSWorkspace.OpenConfiguration()
        configuration.activates = true
        if let appName, !appName.trimmingCharacters(in: .whitespaces).isEmpty {
            _ = try await NSWorkspace.shared.open([url], withApplicationAt: try Apps.find(appName), configuration: configuration)
        } else if !NSWorkspace.shared.open(url) {
            throw HelperError("No browser would open that address.")
        }
        try await Task.sleep(for: .milliseconds(2000))
        return "Opened the address."
    }

    // MARK: Seeing

    /// The main display as a JPEG no larger than the screen captures Groot sends,
    /// without Groot's own windows or any off-limits app.
    private func screenshot() async throws -> JSON {
        guard Permissions.screenRecording else {
            throw HelperError("Groot needs Screen Recording to see the screen: grant it from Groot's menu.")
        }
        let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
        guard let display = content.displays.first(where: { $0.displayID == CGMainDisplayID() }) ?? content.displays.first
        else { throw HelperError("Groot couldn't find a display.") }
        let hidden = content.applications.filter {
            $0.processID == getpid() || ControlRules.offLimits.contains($0.bundleIdentifier)
        }
        let filter = SCContentFilter(display: display, excludingApplications: hidden, exceptingWindows: [])
        let scale = Double(filter.pointPixelScale)
        let pixels = (width: Double(display.width) * scale, height: Double(display.height) * scale)
        let shrink = min(1, ScreenGrab.longestEdge / max(pixels.width, pixels.height, 1))
        let config = SCStreamConfiguration()
        config.width = Int(pixels.width * shrink)
        config.height = Int(pixels.height * shrink)
        config.showsCursor = true
        let image = try await SCScreenshotManager.captureImage(contentFilter: filter, configuration: config)
        guard
            let jpeg = NSBitmapImageRep(cgImage: image).representation(
                using: .jpeg, properties: [.compressionFactor: 0.7])
        else { throw HelperError("Groot couldn't encode the screenshot.") }
        geometry = Geometry(
            width: image.width, height: image.height,
            pointsPerPixel: Double(display.width) / Double(image.width),
            origin: CGDisplayBounds(display.displayID).origin)
        return [
            "image_base64": jpeg.base64EncodedString(), "width": image.width, "height": image.height,
            "app": NSWorkspace.shared.frontmostApplication?.localizedName ?? "",
        ]
    }

    // MARK: Asking the user

    /// Says and shows what Groot is about to do, and waits for Do it or Stop,
    /// clicked or said (Confirm.swift).
    private func ask(_ what: String) async -> Bool {
        let previous = NSWorkspace.shared.frontmostApplication
        let confirmation = Confirmation(what, panel: panel)
        self.confirmation = confirmation
        let approved = await confirmation.ask(locale: locale)
        self.confirmation = nil
        previous?.activate()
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

    private func frontApp() throws -> NSRunningApplication {
        guard let front = NSWorkspace.shared.frontmostApplication, front.processIdentifier != getpid() else {
            throw HelperError("Groot's own window is in front. Click the app first.")
        }
        return front
    }

    private func point(_ command: JSON) throws -> CGPoint {
        try point(x: Int(try Self.number(command, "x")), y: Int(try Self.number(command, "y")))
    }

    private func point(x: Int, y: Int) throws -> CGPoint {
        guard let geometry else {
            throw HelperError("Take a screenshot first: coordinates are pixels in the latest screenshot.")
        }
        return try geometry.point(x: x, y: y)
    }

    /// Posts input as if from the keyboard or mouse. Keys are noted, so the
    /// hotkeys they might match aren't taken for the user's.
    private func post(_ event: CGEvent?, key: Bool = false) {
        event?.post(tap: .cghidEventTap)
        if key { lastKeyPosted = Date() }
    }

    private func settle() async throws {
        try await Task.sleep(for: .milliseconds(600))
    }

    private static func string(_ command: JSON, _ key: String) throws -> String {
        guard let value = command[key] as? String, !value.isEmpty else { throw HelperError("“\(key)” is missing.") }
        return value
    }

    private static func number(_ command: JSON, _ key: String) throws -> Double {
        guard let value = command[key] as? NSNumber else { throw HelperError("“\(key)” is missing.") }
        return value.doubleValue
    }
}

/// Screenshot pixels to screen points, for the display the screenshot showed.
private struct Geometry {
    let width: Int
    let height: Int
    let pointsPerPixel: Double
    let origin: CGPoint

    func point(x: Int, y: Int) throws -> CGPoint {
        guard (0..<width).contains(x), (0..<height).contains(y) else {
            throw HelperError("(\(x), \(y)) is outside the screenshot, which is \(width)x\(height) pixels.")
        }
        return CGPoint(x: origin.x + Double(x) * pointsPerPixel, y: origin.y + Double(y) * pointsPerPixel)
    }
}

/// What is under a point: the app that owns the topmost window there, and the
/// label of the button (or link, or menu item) a click would press.
private struct Target {
    let pid: pid_t
    let bundleID: String
    let app: String
    let label: String?

    var spot: Spot { Spot(label: label, app: app, bundleID: bundleID) }

    private static let pressable: Set<String> = [
        "AXButton", "AXLink", "AXMenuItem", "AXMenuButton", "AXPopUpButton", "AXCheckBox", "AXRadioButton",
    ]

    @MainActor static func at(_ point: CGPoint) -> Target {
        let pid = windowOwner(at: point) ?? 0
        let app = NSRunningApplication(processIdentifier: pid)
        return Target(
            pid: pid, bundleID: app?.bundleIdentifier ?? "", app: app?.localizedName ?? "that app",
            label: label(at: point))
    }

    /// The owner of the topmost normal window containing `point`: the list is front to back.
    private static func windowOwner(at point: CGPoint) -> pid_t? {
        let windows =
            CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID)
            as? [[String: Any]] ?? []
        for window in windows where (window[kCGWindowLayer as String] as? Int) == 0 {
            guard let bounds = window[kCGWindowBounds as String] as? NSDictionary,
                let rect = CGRect(dictionaryRepresentation: bounds), rect.contains(point)
            else { continue }
            return window[kCGWindowOwnerPID as String] as? pid_t
        }
        return nil
    }

    private static func label(at point: CGPoint) -> String? {
        var found: AXUIElement?
        guard
            AXUIElementCopyElementAtPosition(AXUIElementCreateSystemWide(), Float(point.x), Float(point.y), &found)
                == .success, var element = found
        else { return nil }
        let own = text(of: element)
        for _ in 0..<4 {
            if pressable.contains(AX.string(element, kAXRoleAttribute) ?? "") { return text(of: element) ?? own }
            guard let parent = AX.element(element, kAXParentAttribute) else { break }
            element = parent
        }
        return own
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
