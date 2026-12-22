// The buddy: the seedling (Seedling.swift) by the cursor while Groot is
// working (listening, thinking, speaking, or showing an error or a stop). It
// hides when Groot is idle. Clicks pass straight through it; it never takes
// focus. On by default; ⌥⇧B turns it off or on, and the choice is remembered.
// What Groot has to tell you ("Opened Chrome.", "Stopped.", an answer) shows in
// a bubble beside it and fades after a few seconds; only what needs your yes
// goes to the centre panel.

import AppKit
import SwiftUI

/// The bubble's words; nil when there is nothing to say.
@MainActor
final class BuddyMessage: ObservableObject {
    @Published var text: String?
}

private struct BuddyView: View {
    @ObservedObject var model: SeedlingModel
    @ObservedObject var message: BuddyMessage

    var body: some View {
        HStack(alignment: .top, spacing: 6) {
            SeedlingView(model: model)
                .shadow(color: .black.opacity(0.3), radius: 2, y: 1)
            if let text = message.text {
                Text(text)
                    .font(.system(size: 13))
                    .foregroundStyle(.primary)
                    .lineLimit(12)
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: Buddy.bubbleWidth, alignment: .leading)
                    .padding(.horizontal, 10)
                    .padding(.vertical, 7)
                    .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                    .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous)
                        .strokeBorder(.primary.opacity(0.1)))
                    .shadow(color: .black.opacity(0.2), radius: 4, y: 2)
                    .padding(.top, 8)
            }
        }
        .fixedSize()
        .padding(4)
    }
}

@MainActor
final class Buddy {
    static let bubbleWidth: CGFloat = 300
    private let message = BuddyMessage()
    /// Bumped by every message, so only the latest one fades.
    private var said = 0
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
        panel.contentView = hosting
        return panel
    }()

    private lazy var hosting = NSHostingView(rootView: BuddyView(model: model, message: message))

    init(model: SeedlingModel) {
        self.model = model
    }

    /// Shows `text` beside the seedling for long enough to read it, even once
    /// Groot is idle again. Says whether it could (the buddy may be off).
    @discardableResult
    func say(_ text: String) -> Bool {
        let text = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard isEnabled, !text.isEmpty else { return false }
        said += 1
        let current = said
        message.text = text
        update()
        resize()
        DispatchQueue.main.asyncAfter(deadline: .now() + Panel.readingTime(text)) { [weak self] in
            MainActor.assumeIsolated {
                guard let self, self.said == current else { return }
                self.message.text = nil
                self.resize()
                self.update()
            }
        }
        return true
    }

    private func resize() {
        hosting.layoutSubtreeIfNeeded()
        let size = hosting.fittingSize
        panel.setContentSize(size)
        if visible { follow() }
    }

    /// Whether the buddy appears at all; it is on until the user turns it off.
    var isEnabled: Bool { UserDefaults.standard.object(forKey: Self.enabledKey) as? Bool ?? true }

    func toggle() {
        UserDefaults.standard.set(!isEnabled, forKey: Self.enabledKey)
        update()
    }

    /// Shows or hides the buddy for Groot's state, which the model already holds.
    func update() {
        let wanted = isEnabled && (model.state != .idle || message.text != nil)
        if wanted && !visible {
            show()
        } else if !wanted && visible {
            hide()
        }
    }

    private func show() {
        visible = true
        resize()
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

    /// Below and to the right of the cursor (with the bubble), kept on the
    /// cursor's screen.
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
