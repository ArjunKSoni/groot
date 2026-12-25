// Window-scoped input for computer steps. Nothing here posts to the system event stream.
import AppKit
import SwiftUI

struct ControlWindow: Equatable {
    let pid: pid_t
    let id: CGWindowID
    /// 0 for an app's windows; higher for its open menus and pop-ups.
    let layer: Int
    let frame: CGRect

    /// Front to back on the current desktop, including off-limits windows so
    /// they block hits underneath.
    @MainActor static func visible() -> [ControlWindow] {
        let windows = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID)
            as? [[String: Any]] ?? []
        return listed(windows, front: NSWorkspace.shared.frontmostApplication?.processIdentifier, own: getpid())
    }

    /// Apps' windows, and the menus and pop-ups open in the app in front.
    /// Groot's own windows are left out: they let clicks through and are
    /// never in a screenshot. So are invisible ones: an app in full screen keeps
    /// one over its toolbar, which would take the clicks meant for what is under
    /// it. The menu bar and the Dock are not windows Groot clicks.
    static func listed(_ windows: [[String: Any]], front: pid_t?, own: pid_t) -> [ControlWindow] {
        windows.compactMap { info in
            guard let layer = info[kCGWindowLayer as String] as? Int,
                let pid = info[kCGWindowOwnerPID as String] as? pid_t, pid > 0, pid != own,
                layer == 0 || (layer > 0 && pid == front && layer != Int(CGWindowLevelForKey(.dockWindow))),
                isSeen(info),
                let id = info[kCGWindowNumber as String] as? CGWindowID, id != kCGNullWindowID,
                let bounds = info[kCGWindowBounds as String] as? NSDictionary,
                let frame = CGRect(dictionaryRepresentation: bounds)
            else { return nil }
            return ControlWindow(pid: pid, id: id, layer: layer, frame: frame)
        }
    }

    /// Whether a listed window shows anything at all.
    static func isSeen(_ info: [String: Any]) -> Bool {
        ((info[kCGWindowAlpha as String] as? NSNumber)?.doubleValue ?? 1) > 0.01
    }

    /// Where `point` from the screenshot is now: the same spot in the window
    /// the screenshot showed there, wherever that window has moved since.
    /// Nil if it closed, changed size or something now covers that spot.
    static func locate(_ point: CGPoint, captured: [ControlWindow], current: [ControlWindow])
        -> (window: ControlWindow, point: CGPoint)?
    {
        guard let seen = captured.first(where: { $0.frame.contains(point) }),
            let now = current.first(where: { $0.id == seen.id }), now.frame.size == seen.frame.size
        else { return nil }
        let moved = CGPoint(
            x: point.x + now.frame.minX - seen.frame.minX, y: point.y + now.frame.minY - seen.frame.minY)
        guard current.first(where: { $0.frame.contains(moved) }) == now else { return nil }
        return (now, moved)
    }

    func mouse(_ type: NSEvent.EventType, at point: CGPoint, clicks: Int = 1, flags: CGEventFlags = []) throws -> CGEvent {
        let local = CGPoint(x: point.x - frame.minX, y: frame.maxY - point.y)
        guard let event = NSEvent.mouseEvent(
            with: type, location: local, modifierFlags: [], timestamp: ProcessInfo.processInfo.systemUptime,
            windowNumber: Int(id), context: nil, eventNumber: 0, clickCount: clicks,
            pressure: [.leftMouseUp, .rightMouseUp, .otherMouseUp, .mouseMoved].contains(type) ? 0 : 1
        )?.cgEvent else { throw HelperError("Groot couldn't create a pointer event.") }
        if [.rightMouseDown, .rightMouseUp, .rightMouseDragged].contains(type) {
            event.setIntegerValueField(.mouseEventButtonNumber, value: 1)
        } else if [.otherMouseDown, .otherMouseUp, .otherMouseDragged].contains(type) {
            event.setIntegerValueField(.mouseEventButtonNumber, value: 2)
        }
        event.flags = flags
        return try route(event, at: point)
    }

    func wheel(
        at point: CGPoint, vertical: Int32, horizontal: Int32, flags: CGEventFlags = []
    ) throws -> CGEvent {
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
        // Held modifiers count: shift scrolls sideways, command zooms some apps.
        event.flags = flags
        return event
    }

    private func route(_ event: CGEvent, at point: CGPoint) throws -> CGEvent {
        event.location = point
        event.setIntegerValueField(.eventTargetUnixProcessID, value: Int64(pid))
        event.setIntegerValueField(.mouseEventWindowUnderMousePointer, value: Int64(id))
        event.setIntegerValueField(.mouseEventWindowUnderMousePointerThatCanHandleThisEvent, value: Int64(id))
        // After the screen location, which resets it.
        try WindowLocation.set(event, CGPoint(x: point.x - frame.minX, y: point.y - frame.minY))
        return event
    }

    func post(_ event: CGEvent) {
        event.postToPid(pid)
    }
}

/// The point within the window that an event posted straight to an app
/// carries. AppKit takes a click's position in the window from it, not from
/// the screen location, and no public call sets it for another app's window:
/// unset, every click lands on the window's top-left corner.
enum WindowLocation {
    private typealias Setter = @convention(c) (CGEvent, CGPoint) -> Void
    private typealias Getter = @convention(c) (CGEvent) -> CGPoint
    private static let library = UnsafeMutableRawPointer(bitPattern: -2)  // RTLD_DEFAULT
    private static let setter = dlsym(library, "CGEventSetWindowLocation").map { unsafeBitCast($0, to: Setter.self) }
    private static let getter = dlsym(library, "CGEventGetWindowLocation").map { unsafeBitCast($0, to: Getter.self) }

    /// `point` is from the window's top-left corner, in screen points.
    static func set(_ event: CGEvent, _ point: CGPoint) throws {
        guard let setter else { throw HelperError("This version of macOS doesn't let Groot click inside a window.") }
        setter(event, point)
    }

    static func get(_ event: CGEvent) -> CGPoint? {
        getter.map { $0(event) }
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
        let window = ControlWindow(pid: 42, id: 71, layer: 0, frame: frame)
        let other = ControlWindow(pid: 42, id: 72, layer: 0, frame: frame)
        let moved = ControlWindow(pid: 42, id: 71, layer: 0, frame: frame.offsetBy(dx: 10, dy: -20))
        let resized = ControlWindow(pid: 42, id: 71, layer: 0, frame: CGRect(x: 100, y: 200, width: 500, height: 300))
        let point = CGPoint(x: 120, y: 225)
        let listing: [[String: Any]] = [
            info(pid: 7, id: 1, layer: 25, frame: frame),  // Groot's own pointer
            info(pid: 42, id: 2, layer: 101, frame: frame),  // a menu open in the app in front
            info(pid: 9, id: 3, layer: 20, frame: frame),  // the Dock
            // Full screen: an invisible strip of the same app, above its window.
            info(pid: 42, id: 5, layer: 0, frame: CGRect(x: 100, y: 200, width: 400, height: 68), alpha: 0),
            info(pid: 42, id: 71, layer: 0, frame: frame),
            info(pid: 7, id: 4, layer: 0, frame: frame),  // Groot's own panel
        ]

        // Act
        let stable = ControlWindow.locate(point, captured: [window], current: [window])
        let covered = ControlWindow.locate(point, captured: [window], current: [other, window])
        let missing = ControlWindow.locate(point, captured: [], current: [window])
        let closed = ControlWindow.locate(point, captured: [window], current: [other])
        let followed = ControlWindow.locate(point, captured: [window], current: [moved])
        let stretched = ControlWindow.locate(point, captured: [window], current: [resized])
        let listed = ControlWindow.listed(listing, front: 42, own: 7)
        let underStrip = ControlWindow.locate(point, captured: listed.filter { $0.layer == 0 }, current: [window])
        let click = try? window.mouse(.leftMouseDown, at: point, clicks: 2)
        let drag = try? window.mouse(.rightMouseDragged, at: point, flags: .maskShift)
        let scroll = try? window.wheel(at: point, vertical: -5, horizontal: 0)
        let middle = try? window.mouse(.otherMouseDown, at: point)

        // Assert
        let checks = [
            ("stable destination", stable?.window == window && stable?.point == point),
            ("covered by another window of the same app", covered == nil),
            ("no window in screenshot", missing == nil),
            ("window closed after capture", closed == nil),
            ("moved window keeps the spot", followed?.window == moved && followed?.point == CGPoint(x: 130, y: 205)),
            ("resized window refused", stretched == nil),
            ("lists the front app's menus and windows only", listed.map(\.id) == [2, 71]),
            ("an invisible strip takes no clicks", underStrip?.window == window),
            ("right button", drag?.getIntegerValueField(.mouseEventButtonNumber) == 1),
            ("middle button", middle?.getIntegerValueField(.mouseEventButtonNumber) == 2),
            ("double click", click?.getIntegerValueField(.mouseEventClickState) == 2),
            ("drag modifiers", drag?.flags.contains(.maskShift) == true),
            ("wheel delta", scroll?.getIntegerValueField(.scrollWheelEventDeltaAxis1) == -5),
            ("window routing", [click, drag, scroll].allSatisfy { event in
                guard let event else { return false }
                return event.location == point && NSEvent(cgEvent: event)?.windowNumber == 71
                    && event.getIntegerValueField(.eventTargetUnixProcessID) == 42
            }),
            ("point within the window", [click, drag, scroll].allSatisfy { event in
                guard let event else { return false }
                return WindowLocation.get(event) == CGPoint(x: 20, y: 25)
            }),
        ]
        for (name, ok) in checks { print("\(ok ? "ok  " : "FAIL") input: \(name)") }
        return checks.allSatisfy { $0.1 }
    }

    private static func info(
        pid: pid_t, id: CGWindowID, layer: Int, frame: CGRect, alpha: Double = 1
    ) -> [String: Any] {
        [
            kCGWindowOwnerPID as String: pid, kCGWindowNumber as String: id, kCGWindowLayer as String: layer,
            kCGWindowAlpha as String: alpha,
            kCGWindowBounds as String: frame.dictionaryRepresentation,
        ]
    }
}
