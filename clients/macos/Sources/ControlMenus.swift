// The menu bar of the app in front, through Accessibility.
//
// The menu bar belongs to no app window, and it ignores clicks posted to an
// app, so its menus are pressed instead. Its Window menu also reaches what
// nothing else does: Accessibility lists only the windows of the desktop that
// is showing, but an app's Window menu names all of them, and choosing one
// switches to its desktop.

import AppKit
import ApplicationServices

@MainActor
enum MenuBar {
    /// The menu of `pid` whose name in the menu bar is at `point`. Every display
    /// shows the same menu bar, but Accessibility places it on one of them.
    static func item(at point: CGPoint, of pid: pid_t) -> AXUIElement? {
        let displays = Display.all()
        guard let clicked = displays.first(where: { $0.bounds.contains(point) }) else { return nil }
        return items(of: pid).first { item in
            guard let frame = AX.frame(item), let home = Display.most(of: frame, in: displays) else { return false }
            return frame.contains(
                CGPoint(
                    x: point.x - clicked.bounds.minX + home.bounds.minX,
                    y: point.y - clicked.bounds.minY + home.bounds.minY))
        }
    }

    /// The menu of `pid` called `name`: "File", "Apple menu".
    static func item(named name: String, of pid: pid_t) -> AXUIElement? {
        items(of: pid).first { MenuNames.isMenu(title($0), called: name) }
    }

    /// Opens a menu. False when it did not open.
    static func open(_ item: AXUIElement, of pid: pid_t) async throws -> Bool {
        guard press(item) else { return false }
        for _ in 0..<20 {
            if openMenu(of: pid) != nil { return true }
            try await Task.sleep(for: .milliseconds(30))
        }
        return false
    }

    /// The menu or pop-up `pid` has open, on top of its windows.
    static func openMenu(of pid: pid_t) -> ControlWindow? {
        ControlWindow.visible().first { $0.pid == pid && $0.layer > 0 }
    }

    /// Chooses a window called `name` in the app's Window menu, which brings it
    /// forward from whatever desktop it is on. False when the menu has none.
    static func chooseWindow(_ name: String, of pid: pid_t) -> Bool {
        let menus = items(of: pid)
        // Whatever the language, it comes last but for Help.
        guard let menu = menus.last(where: { title($0) == "Window" }) ?? menus.dropLast().last,
            let list = AX.children(menu).first
        else { return false }
        // The windows are at the bottom, below the menu's commands.
        let entries = Array(AX.children(list).reversed())
        let ranks = entries.map { MenuNames.rank(title($0), window: name) }
        guard let best = ranks.compactMap({ $0 }).min(), let index = ranks.firstIndex(of: best) else { return false }
        return press(entries[index])
    }

    /// Presses a menu or an item in one. An app busy showing what the press
    /// opened answers only afterwards: no answer in time is not a no.
    static func press(_ item: AXUIElement) -> Bool {
        AXUIElementSetMessagingTimeout(item, 0.3)
        return [.success, .cannotComplete].contains(AXUIElementPerformAction(item, kAXPressAction as CFString))
    }

    static func title(_ element: AXUIElement) -> String { AX.string(element, kAXTitleAttribute) ?? "" }

    private static func items(of pid: pid_t) -> [AXUIElement] {
        AX.element(AXUIElementCreateApplication(pid), kAXMenuBarAttribute).map(AX.children) ?? []
    }
}

/// Which menu, or window in the Window menu, a name means.
@MainActor
enum MenuNames {
    /// "Apple menu" and "apple" are the menu "Apple"; "Edit" is not "Editor".
    static func isMenu(_ title: String, called name: String) -> Bool {
        let title = Elements.normal(title), name = Elements.normal(name)
        return !title.isEmpty && (name == title || name == title + " menu")
    }

    /// How well a Window menu entry answers to a window's title, lower being
    /// better, or nil: some apps cut long titles, or leave their own name off.
    static func rank(_ entry: String, window: String) -> Int? {
        let entry = Elements.normal(entry), window = Elements.normal(window)
        if entry == window { return entry.isEmpty ? nil : 0 }
        guard min(entry.count, window.count) >= 4, entry.hasPrefix(window) || window.hasPrefix(entry) else {
            return nil
        }
        return 1
    }

    /// Whether a window's title is the one asked for: any part of it, and as
    /// the window list gives it, cut short with "…".
    static func isWindow(_ title: String, called name: String) -> Bool {
        let name = Elements.normal(name)
        return !name.isEmpty && Elements.normal(title).contains(name)
    }

    /// Part of `Groot --self-test`.
    static func selfTest() -> Bool {
        let checks = [
            ("the Apple menu", isMenu("Apple", called: "Apple menu")),
            ("a menu by its name", isMenu("File", called: "file")),
            ("not another menu", !isMenu("Editor", called: "Edit")),
            ("a window's exact title", rank("groot — .env", window: "groot — .env") == 0),
            ("the menu leaves the app's name off", rank("Inbox (3)", window: "Inbox (3) - Google Chrome") == 1),
            ("a command is not a window", rank("Zoom", window: "Zoning plan") == nil),
            ("too short to tell", rank("Fi", window: "Finder settings") == nil),
            ("an empty entry", rank("", window: "") == nil),
            ("a title the list cut short", isWindow("Domains to renew this month - Mail", called: "Domains to renew…")),
            ("another window", !isWindow("Inbox", called: "Sent")),
        ]
        for (name, ok) in checks { print("\(ok ? "ok  " : "FAIL") menu: \(name)") }
        return checks.allSatisfy { $0.1 }
    }
}
