// The buddy: the seedling (Seedling.swift) by the cursor while Groot is
// working (listening, thinking, speaking, or showing an error or a stop). It
// hides when Groot is idle. Clicks pass straight through it; it never takes
// focus. On by default; ⌥⇧B turns it off or on, and the choice is remembered.

import AppKit
import SwiftUI

@MainActor
final class Buddy {
    private static let enabledKey = "buddyEnabled"
    private static let offset = CGPoint(x: 24, y: 24)
    private let model: SeedlingModel
    private var monitors: [Any] = []
    private var visible = false
    private lazy var panel: NSPanel = {
        let size = Seedling.size
        let panel = NSPanel(
            contentRect: NSRect(x: 0, y: 0, width: size, height: size),
            styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: true)
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.hasShadow = false
        panel.ignoresMouseEvents = true
        panel.level = .statusBar
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
        // A soft shadow keeps it readable on any window it passes over.
        panel.contentView = NSHostingView(
            rootView: SeedlingView(model: model).shadow(color: .black.opacity(0.3), radius: 2, y: 1))
        return panel
    }()

    init(model: SeedlingModel) {
        self.model = model
    }

    /// Whether the buddy appears at all; it is on until the user turns it off.
    var isEnabled: Bool { UserDefaults.standard.object(forKey: Self.enabledKey) as? Bool ?? true }

    func toggle() {
        UserDefaults.standard.set(!isEnabled, forKey: Self.enabledKey)
        update()
    }

    /// Shows or hides the buddy for Groot's state, which the model already holds.
    func update() {
        let wanted = isEnabled && model.state != .idle
        if wanted && !visible {
            show()
        } else if !wanted && visible {
            hide()
        }
    }

    private func show() {
        visible = true
        follow()
        panel.orderFrontRegardless()
        let events: NSEvent.EventTypeMask = [.mouseMoved, .leftMouseDragged, .rightMouseDragged]
        // Mouse movement needs no permission; keys are never watched here.
        if let global = NSEvent.addGlobalMonitorForEvents(matching: events, handler: { [weak self] _ in
            MainActor.assumeIsolated { self?.follow() }
        }) {
            monitors.append(global)
        }
        if let local = NSEvent.addLocalMonitorForEvents(matching: events, handler: { [weak self] event in
            MainActor.assumeIsolated { self?.follow() }
            return event
        }) {
            monitors.append(local)
        }
    }

    private func hide() {
        visible = false
        monitors.forEach(NSEvent.removeMonitor)
        monitors.removeAll()
        panel.orderOut(nil)
    }

    /// Below and to the right of the cursor, kept on the cursor's screen.
    private func follow() {
        let mouse = NSEvent.mouseLocation
        let size = panel.frame.size
        var origin = NSPoint(x: mouse.x + Self.offset.x, y: mouse.y - Self.offset.y - size.height)
        if let screen = NSScreen.screens.first(where: { NSMouseInRect(mouse, $0.frame, false) })?.visibleFrame {
            if origin.x + size.width > screen.maxX { origin.x = mouse.x - Self.offset.x - size.width }
            if origin.y < screen.minY { origin.y = mouse.y + Self.offset.y }
            origin.x = min(max(origin.x, screen.minX), screen.maxX - size.width)
            origin.y = min(max(origin.y, screen.minY), screen.maxY - size.height)
        }
        panel.setFrameOrigin(origin)
    }
}
