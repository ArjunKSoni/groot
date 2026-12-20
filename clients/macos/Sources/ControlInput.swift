// Window-scoped input for computer steps. Nothing here posts to the system event stream.
import AppKit
import SwiftUI

struct ControlWindow: Equatable {
    let pid: pid_t
    let id: CGWindowID
    let frame: CGRect

    /// Front to back, including off-limits windows so they block hits underneath.
    static func visible() -> [ControlWindow] {
        let windows = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID)
            as? [[String: Any]] ?? []
        return windows.compactMap { info in
            guard info[kCGWindowLayer as String] as? Int == 0,
                let pid = info[kCGWindowOwnerPID as String] as? pid_t, pid > 0,
                let id = info[kCGWindowNumber as String] as? CGWindowID, id != kCGNullWindowID,
                let bounds = info[kCGWindowBounds as String] as? NSDictionary,
                let frame = CGRect(dictionaryRepresentation: bounds)
            else { return nil }
            return ControlWindow(pid: pid, id: id, frame: frame)
        }
    }

    static func target(at point: CGPoint, captured: [ControlWindow], current: [ControlWindow]) -> ControlWindow? {
        guard let window = captured.first(where: { $0.frame.contains(point) }),
            current.first(where: { $0.frame.contains(point) }) == window
        else { return nil }
        return window
    }

    func mouse(_ type: NSEvent.EventType, at point: CGPoint, clicks: Int = 1, flags: CGEventFlags = []) throws -> CGEvent {
        let local = CGPoint(x: point.x - frame.minX, y: frame.maxY - point.y)
        guard let event = NSEvent.mouseEvent(
            with: type, location: local, modifierFlags: [], timestamp: ProcessInfo.processInfo.systemUptime,
            windowNumber: Int(id), context: nil, eventNumber: 0, clickCount: clicks,
            pressure: type == .leftMouseUp || type == .rightMouseUp || type == .mouseMoved ? 0 : 1
        )?.cgEvent else { throw HelperError("Groot couldn't create a pointer event.") }
        if type == .rightMouseDown || type == .rightMouseUp || type == .rightMouseDragged {
            event.setIntegerValueField(.mouseEventButtonNumber, value: 1)
        }
        event.flags = flags
        return route(event, at: point)
    }

    func wheel(at point: CGPoint, vertical: Int32, horizontal: Int32) throws -> CGEvent {
        guard let wheel = CGEvent(
            scrollWheelEvent2Source: nil, units: .line, wheelCount: 2, wheel1: vertical, wheel2: horizontal, wheel3: 0
        ) else { throw HelperError("Groot couldn't create a scroll event.") }
        // Quartz ignores the mouse window fields on wheel events. Start with
        // a window-numbered AppKit event and copy the system's line deltas.
        let event = try mouse(.mouseMoved, at: point)
        event.type = .scrollWheel
        let fields: [CGEventField] = [
            .scrollWheelEventDeltaAxis1, .scrollWheelEventDeltaAxis2,
            .scrollWheelEventFixedPtDeltaAxis1, .scrollWheelEventFixedPtDeltaAxis2,
            .scrollWheelEventPointDeltaAxis1, .scrollWheelEventPointDeltaAxis2,
        ]
        for field in fields { event.setIntegerValueField(field, value: wheel.getIntegerValueField(field)) }
        return event
    }

    private func route(_ event: CGEvent, at point: CGPoint) -> CGEvent {
        event.location = point
        event.setIntegerValueField(.eventTargetUnixProcessID, value: Int64(pid))
        event.setIntegerValueField(.mouseEventWindowUnderMousePointer, value: Int64(id))
        event.setIntegerValueField(.mouseEventWindowUnderMousePointerThatCanHandleThisEvent, value: Int64(id))
        return event
    }

    func post(_ event: CGEvent) {
        event.postToPid(pid)
    }
}

/// A marker for the user, excluded from control screenshots like the buddy.
@MainActor
final class ControlPointer {
    private var visible = false
    private lazy var panel: NSPanel = {
        let panel = NSPanel(
            contentRect: NSRect(x: 0, y: 0, width: 82, height: 42),
            styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: true)
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.hasShadow = false
        panel.ignoresMouseEvents = true
        panel.level = .statusBar
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
        panel.contentView = NSHostingView(rootView: ZStack(alignment: .topLeading) {
            Path { path in
                path.move(to: CGPoint(x: 3, y: 3))
                path.addLine(to: CGPoint(x: 12, y: 27))
                path.addLine(to: CGPoint(x: 16, y: 16))
                path.addLine(to: CGPoint(x: 27, y: 12))
                path.closeSubpath()
            }
            .fill(Palette.Seedling.leafLight)
            .stroke(Palette.Seedling.ink, style: StrokeStyle(lineWidth: 2, lineJoin: .round))
            Text("Groot").font(.system(size: 12, weight: .bold, design: .rounded))
                .foregroundStyle(Palette.Seedling.ink)
                .padding(.horizontal, 8).padding(.vertical, 3)
                .background(Palette.Seedling.leafLight, in: Capsule())
                .overlay(Capsule().stroke(Palette.Seedling.ink, lineWidth: 1))
                .offset(x: 20, y: 18)
        }.frame(width: 82, height: 42).shadow(color: .black.opacity(0.25), radius: 1, y: 1))
        return panel
    }()

    func show(at point: CGPoint) {
        panel.setFrameTopLeftPoint(CGPoint(x: point.x - 3, y: CGDisplayBounds(CGMainDisplayID()).height - point.y + 3))
        if !visible {
            panel.orderFrontRegardless()
            visible = true
        }
    }

    func hide() {
        guard visible else { return }
        visible = false
        panel.orderOut(nil)
    }
}

/// Part of Groot --self-test. Build the actual events without posting input.
enum ControlInputTests {
    static func run() -> Bool {
        // Arrange
        let frame = CGRect(x: 100, y: 200, width: 400, height: 300)
        let window = ControlWindow(pid: 42, id: 71, frame: frame)
        let other = ControlWindow(pid: 42, id: 72, frame: frame)
        let moved = ControlWindow(pid: 42, id: 71, frame: frame.offsetBy(dx: 10, dy: 0))
        let point = CGPoint(x: 120, y: 225)

        // Act
        let target = ControlWindow.target(at: point, captured: [window], current: [window])
        let covered = ControlWindow.target(at: point, captured: [window], current: [other, window])
        let missing = ControlWindow.target(at: point, captured: [], current: [window])
        let shifted = ControlWindow.target(at: point, captured: [window], current: [moved])
        let click = try? window.mouse(.leftMouseDown, at: point, clicks: 2)
        let drag = try? window.mouse(.rightMouseDragged, at: point, flags: .maskShift)
        let scroll = try? window.wheel(at: point, vertical: -5, horizontal: 0)

        // Assert
        let checks = [
            ("stable destination", target == window),
            ("covered by another window of the same app", covered == nil),
            ("no window in screenshot", missing == nil),
            ("window moved after capture", shifted == nil),
            ("right button", drag?.getIntegerValueField(.mouseEventButtonNumber) == 1),
            ("double click", click?.getIntegerValueField(.mouseEventClickState) == 2),
            ("drag modifiers", drag?.flags.contains(.maskShift) == true),
            ("wheel delta", scroll?.getIntegerValueField(.scrollWheelEventDeltaAxis1) == -5),
            ("window routing", [click, drag, scroll].allSatisfy { event in
                guard let event else { return false }
                return event.location == point && NSEvent(cgEvent: event)?.windowNumber == 71
                    && event.getIntegerValueField(.eventTargetUnixProcessID) == 42
            }),
        ]
        for (name, ok) in checks { print("\(ok ? "ok  " : "FAIL") input: \(name)") }
        return checks.allSatisfy { $0.1 }
    }
}
