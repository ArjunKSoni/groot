// Finding a button, link or field by its name, through Accessibility.
//
// The model clicks in screenshot pixels, and a guess a few pixels off misses a
// small button. When it also names what it means ("Reply", the "To" field), the
// helper looks for that control in the window it aimed at and acts on its exact
// middle. The name only picks the control: the click still goes through the
// same checks (ControlRules) as any other, and password fields are never chosen.

import AppKit
import ApplicationServices

@MainActor
enum Elements {
    /// Controls a click can mean.
    static let clickable = Set([
        "AXButton", "AXLink", "AXMenuItem", "AXMenuButton", "AXPopUpButton", "AXCheckBox", "AXRadioButton",
        "AXTab", "AXDisclosureTriangle", "AXCell", "AXRow", "AXStaticText", "AXImage",
    ]).union(fields)
    /// Places to type into.
    static let fields: Set<String> = ["AXTextField", "AXTextArea", "AXSearchField", "AXComboBox"]
    /// Never read further into a window than this many elements.
    private static let searchLimit = 4000
    /// Apps already asked to expose their web content (Chrome, Electron apps).
    private static var opened: Set<pid_t> = []
    /// Of those, the ones Groot switched it on for: set back when the question
    /// ends, so an app is left as Groot found it (the setting costs it speed).
    private static var switchedOn: Set<pid_t> = []

    struct Found {
        let element: AXUIElement
        /// The control's middle, in screen points.
        let center: CGPoint
    }

    /// The control named `name` among `roles` in `window`, nearest `point`,
    /// that nothing covers. An exact name beats one that only contains it.
    static func named(_ name: String, roles: Set<String>, in window: ControlWindow, near point: CGPoint)
        async throws -> Found
    {
        let wanted = normal(name)
        guard !wanted.isEmpty else { throw HelperError("The name is empty.") }
        let app = AXUIElementCreateApplication(window.pid)
        var candidates = search(app, for: wanted, roles: roles, in: window)
        if candidates.isEmpty, !opened.contains(window.pid) {
            // Chrome and Electron apps build their web content's tree only when asked.
            opened.insert(window.pid)
            let wasOn = (AX.value(app, "AXManualAccessibility") as? Bool) == true
            if !wasOn,
                AXUIElementSetAttributeValue(app, "AXManualAccessibility" as CFString, kCFBooleanTrue) == .success
            {
                switchedOn.insert(window.pid)
            }
            // The tree is built in the background: look again until it shows up.
            for _ in 0..<8 where candidates.isEmpty {
                try await Task.sleep(for: .milliseconds(50))
                candidates = search(app, for: wanted, roles: roles, in: window)
            }
        }
        let ranked = candidates.sorted {
            ($0.score, hypot($0.center.x - point.x, $0.center.y - point.y))
                < ($1.score, hypot($1.center.x - point.x, $1.center.y - point.y))
        }
        let visible = ControlWindow.visible()
        for candidate in ranked
        where visible.first(where: { $0.frame.contains(candidate.center) }) == window
            && hits(candidate.element, at: candidate.center, in: app)
        {
            return Found(element: candidate.element, center: candidate.center)
        }
        throw HelperError(
            ranked.isEmpty
                ? "There is no control named “\(name)” in that window. Click by its position alone."
                : "The control named “\(name)” is covered or off screen. Take a new screenshot.")
    }

    /// Switches web content's tree back off in the apps Groot switched it on in.
    static func restore() {
        for pid in switchedOn where NSRunningApplication(processIdentifier: pid)?.isTerminated == false {
            AXUIElementSetAttributeValue(
                AXUIElementCreateApplication(pid), "AXManualAccessibility" as CFString, kCFBooleanFalse)
        }
        switchedOn.removeAll()
        opened.removeAll()
    }

    private struct Candidate {
        let element: AXUIElement
        let center: CGPoint
        /// Lower is better: an exact name first, then a control before text.
        let score: Int
    }

    /// Every control in the window whose name matches, breadth first.
    private static func search(_ app: AXUIElement, for wanted: String, roles: Set<String>, in window: ControlWindow)
        -> [Candidate]
    {
        let windows = AX.value(app, kAXWindowsAttribute) as? [AXUIElement] ?? []
        var queue = [windows.first(where: { AX.frame($0) == window.frame }) ?? app]
        var found: [Candidate] = []
        var seen = 0
        while !queue.isEmpty, seen < searchLimit {
            let element = queue.removeFirst()
            seen += 1
            let role = AX.string(element, kAXRoleAttribute) ?? ""
            // Never a password field, nor anything inside one.
            if role == "AXSecureTextField" || AX.string(element, kAXSubroleAttribute) == kAXSecureTextFieldSubrole {
                continue
            }
            if roles.contains(role), let frame = AX.frame(element), frame.width > 0, frame.height > 0,
                window.frame.contains(CGPoint(x: frame.midX, y: frame.midY)),
                let closeness = names(of: element, role: role).compactMap({ match(normal($0), wanted) }).min()
            {
                // A control beats a bit of text or a picture with the same name.
                let score = closeness * 2 + (["AXStaticText", "AXImage"].contains(role) ? 1 : 0)
                found.append(Candidate(element: element, center: CGPoint(x: frame.midX, y: frame.midY), score: score))
            }
            queue += AX.children(element)
        }
        return found
    }

    /// What people call a control: its title, description, placeholder or the
    /// label beside it. A field's contents are not its name; a static text's are.
    private static func names(of element: AXUIElement, role: String) -> [String] {
        var names = [kAXTitleAttribute, kAXDescriptionAttribute, kAXPlaceholderValueAttribute]
            .compactMap { AX.string(element, $0) }
        if let label = AX.element(element, kAXTitleUIElementAttribute) {
            names += [kAXValueAttribute, kAXTitleAttribute].compactMap { AX.string(label, $0) }
        }
        if !fields.contains(role), let value = AX.string(element, kAXValueAttribute) { names.append(value) }
        return names
    }

    private static func match(_ name: String, _ wanted: String) -> Int? {
        if name == wanted { return 0 }
        return name.count <= wanted.count * 3 && name.contains(wanted) ? 1 : nil
    }

    /// Lower case, single spaces, without a trailing colon or ellipsis.
    static func normal(_ text: String) -> String {
        text.lowercased().split(whereSeparator: \.isWhitespace).joined(separator: " ")
            .trimmingCharacters(in: CharacterSet(charactersIn: ":…. "))
    }

    /// Whether a click at `point` reaches `element` (or something inside it),
    /// so a control hidden behind another is never pressed by name.
    private static func hits(_ element: AXUIElement, at point: CGPoint, in app: AXUIElement) -> Bool {
        var found: AXUIElement?
        guard AXUIElementCopyElementAtPosition(app, Float(point.x), Float(point.y), &found) == .success,
            var current = found
        else { return false }
        for _ in 0..<8 {
            if CFEqual(current, element) { return true }
            guard let parent = AX.element(current, kAXParentAttribute) else { return false }
            current = parent
        }
        return false
    }
}
