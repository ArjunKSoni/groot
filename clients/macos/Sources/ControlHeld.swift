// Keys, modifiers and a mouse button that a step pressed and left held.
//
// A hold spans steps ("hold shift", click, click, "let go"), so the helper must
// remember exactly what is down and where it went, and let it all go on Esc,
// at the end of a question, or when the service interrupts the task. Nothing
// may stay pressed after Groot stops: a stuck modifier would change every key
// the user types next.

import AppKit
import Carbon.HIToolbox

enum MouseButton: String {
    case left, right, middle

    var down: NSEvent.EventType {
        switch self {
        case .left: .leftMouseDown
        case .right: .rightMouseDown
        case .middle: .otherMouseDown
        }
    }

    var up: NSEvent.EventType {
        switch self {
        case .left: .leftMouseUp
        case .right: .rightMouseUp
        case .middle: .otherMouseUp
        }
    }

    var dragged: NSEvent.EventType {
        switch self {
        case .left: .leftMouseDragged
        case .right: .rightMouseDragged
        case .middle: .otherMouseDragged
        }
    }

    /// The button a command names; left when it names none.
    static func named(_ value: Any?) throws -> MouseButton {
        guard let name = value as? String else { return .left }
        guard let button = MouseButton(rawValue: name) else {
            throw HelperError("“button” must be left, right or middle.")
        }
        return button
    }
}

/// A key held down, and the app it went to, so its release goes there too.
struct HeldKey: Equatable {
    let name: String
    let pid: pid_t
}

/// The mouse button held down, in the window it was pressed in.
struct HeldButton: Equatable {
    let button: MouseButton
    let window: ControlWindow
    /// Where it is now: a move while held drags it here.
    var point: CGPoint
}

/// What is held right now. Pure bookkeeping: Controller posts the events.
struct HeldInputs: Equatable {
    static let modifierNames = ["command", "shift", "option", "control"]

    /// Modifiers in the order they were pressed.
    private(set) var modifiers: [HeldKey] = []
    /// Other keys in the order they were pressed.
    private(set) var keys: [HeldKey] = []
    var button: HeldButton?

    var isEmpty: Bool { modifiers.isEmpty && keys.isEmpty && button == nil }
    var modifierSet: Set<String> { Set(modifiers.map(\.name)) }
    var flags: CGEventFlags { KeyCodes.flags(modifierSet) }

    static func isModifier(_ name: String) -> Bool { modifierNames.contains(name) }

    mutating func press(_ name: String, in pid: pid_t) throws {
        guard !(modifiers + keys).contains(where: { $0.name == name }) else {
            throw HelperError("“\(name)” is already held.")
        }
        let key = HeldKey(name: name, pid: pid)
        if Self.isModifier(name) { modifiers.append(key) } else { keys.append(key) }
    }

    /// The key let go, so its release goes to the app that got the press.
    mutating func release(_ name: String) throws -> HeldKey {
        if let index = keys.firstIndex(where: { $0.name == name }) { return keys.remove(at: index) }
        if let index = modifiers.firstIndex(where: { $0.name == name }) { return modifiers.remove(at: index) }
        throw HelperError(isEmpty ? "Nothing is held." : "“\(name)” isn't held. Held: \(summary).")
    }

    /// Everything held, in the order to let go (button, keys newest first,
    /// then modifiers newest first, so a shortcut unwinds the way it was pressed),
    /// leaving nothing held.
    mutating func takeAll() -> HeldInputs {
        let all = self
        self = HeldInputs()
        return all
    }

    var releaseOrder: (button: HeldButton?, keys: [HeldKey], modifiers: [HeldKey]) {
        (button, keys.reversed(), modifiers.reversed())
    }

    /// "shift, left button": what a note says was held or let go.
    var summary: String {
        let order = releaseOrder
        let names = (order.button.map { ["\($0.button.rawValue) button"] } ?? [])
            + order.keys.map(\.name) + order.modifiers.map(\.name)
        return names.joined(separator: ", ")
    }

    /// The note for releasing `held`.
    static func releasedNote(_ held: HeldInputs) -> String {
        held.isEmpty ? "Nothing was held." : "Released \(held.summary)."
    }
}

enum KeyCodes {
    private static let modifierFlags: [(String, CGEventFlags)] = [
        ("command", .maskCommand), ("shift", .maskShift), ("option", .maskAlternate), ("control", .maskControl),
    ]

    static func flags(_ names: Set<String>) -> CGEventFlags {
        var flags = CGEventFlags()
        for (name, flag) in modifierFlags where names.contains(name) { flags.insert(flag) }
        return flags
    }

    /// Modifier keys, which only key_down and key_up take.
    static let modifier: [String: Int] = [
        "command": kVK_Command, "shift": kVK_Shift, "option": kVK_Option, "control": kVK_Control,
    ]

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
            "[": kVK_ANSI_LeftBracket, "]": kVK_ANSI_RightBracket, ",": kVK_ANSI_Comma, ".": kVK_ANSI_Period,
            "/": kVK_ANSI_Slash, ";": kVK_ANSI_Semicolon, "'": kVK_ANSI_Quote, "-": kVK_ANSI_Minus,
            "=": kVK_ANSI_Equal, "`": kVK_ANSI_Grave, "\\": kVK_ANSI_Backslash,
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

/// Where the user's own pointer is in an image of part of the screen: inside
/// it, or clamped to the nearest edge with `inside` false, so the model knows
/// the pointer is outside a crop rather than guessing from a missing cursor.
enum PointerSpot {
    static func locate(
        _ pointer: CGPoint, origin: CGPoint, pointsPerPixel: Double, width: Int, height: Int
    ) -> (x: Int, y: Int, inside: Bool) {
        let x = Int(((pointer.x - origin.x) / pointsPerPixel).rounded(.down))
        let y = Int(((pointer.y - origin.y) / pointsPerPixel).rounded(.down))
        let inside = (0..<width).contains(x) && (0..<height).contains(y)
        return (min(max(0, x), width - 1), min(max(0, y), height - 1), inside)
    }
}

/// Part of `Groot --self-test`: held inputs, key codes and pointer spots.
enum ControlHeldTests {
    static func run() -> Bool {
        // Arrange
        var held = HeldInputs()
        let window = ControlWindow(pid: 42, id: 7, layer: 0, frame: CGRect(x: 0, y: 0, width: 100, height: 100))
        try? held.press("shift", in: 42)
        try? held.press("a", in: 42)
        try? held.press("command", in: 42)
        held.button = HeldButton(button: .left, window: window, point: .zero)
        let twice = (try? held.press("shift", in: 42)) == nil
        let flags = held.flags
        var released = held
        let a = try? released.release("a")
        let missing = (try? released.release("z")) == nil

        // Act
        let all = held.takeAll()
        let order = all.releaseOrder

        // Assert
        let inside = PointerSpot.locate(
            CGPoint(x: 150, y: 120), origin: CGPoint(x: 100, y: 100), pointsPerPixel: 0.5, width: 200, height: 100)
        let outside = PointerSpot.locate(
            CGPoint(x: 50, y: 500), origin: CGPoint(x: 100, y: 100), pointsPerPixel: 0.5, width: 200, height: 100)
        let checks = [
            ("pressing a held key again is refused", twice),
            ("held modifiers become flags", flags.contains(.maskShift) && flags.contains(.maskCommand)),
            ("a key releases to its app", a == HeldKey(name: "a", pid: 42) && missing),
            ("take all leaves nothing held", held.isEmpty && !all.isEmpty),
            ("button first, then keys, then modifiers newest first",
             order.button?.button == .left && order.keys.map(\.name) == ["a"]
                && order.modifiers.map(\.name) == ["command", "shift"]),
            ("release note", HeldInputs.releasedNote(all) == "Released left button, a, command, shift."),
            ("nothing held note", HeldInputs.releasedNote(HeldInputs()) == "Nothing was held."),
            ("punctuation keys", [",", ".", "/", ";", "'", "-", "=", "`", "\\"].allSatisfy { KeyCodes.code[$0] != nil }),
            ("modifier keys only for holding", KeyCodes.code["shift"] == nil && KeyCodes.modifier["shift"] != nil),
            ("middle button", (try? MouseButton.named("middle")) == .middle && (try? MouseButton.named("x")) == nil),
            ("pointer inside a crop", inside.x == 100 && inside.y == 40 && inside.inside),
            ("pointer outside a crop is clamped", outside.x == 0 && outside.y == 99 && !outside.inside),
        ]
        for (name, ok) in checks { print("\(ok ? "ok  " : "FAIL") held: \(name)") }
        return checks.allSatisfy { $0.1 }
    }
}
