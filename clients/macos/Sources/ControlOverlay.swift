// Annotations Groot draws on the screen for the user: arrows, boxes, rings,
// strokes and labels that point something out ("this is the Export button").
//
// They live in click-through panels of this process, one per display, so they
// never take a click and are never in a screenshot or a settle thumbnail (both
// leave out Groot's own windows). Nothing here sends input to any app. The
// store is a pure model, tested by `Groot --self-test`; the overlay only draws it.
// Points are global screen points (top-left origin), like everything in ControlInput.

import AppKit

struct AnnotationColor: Equatable {
    let red: Double
    let green: Double
    let blue: Double

    private static let named: [String: AnnotationColor] = [
        "red": .init(red: 0.92, green: 0.2, blue: 0.2), "green": .init(red: 0.18, green: 0.7, blue: 0.3),
        "blue": .init(red: 0.15, green: 0.45, blue: 0.95), "yellow": .init(red: 1, green: 0.85, blue: 0.1),
        "orange": .init(red: 1, green: 0.55, blue: 0.1), "purple": .init(red: 0.6, green: 0.3, blue: 0.9),
        "white": .init(red: 1, green: 1, blue: 1), "black": .init(red: 0, green: 0, blue: 0),
    ]

    /// A colour name from the list above or "#RRGGBB"; nil for anything else.
    static func parse(_ text: String) -> AnnotationColor? {
        let value = text.trimmingCharacters(in: .whitespaces).lowercased()
        if let color = named[value] { return color }
        guard value.count == 7, value.hasPrefix("#"), let rgb = UInt32(value.dropFirst(), radix: 16) else { return nil }
        return AnnotationColor(
            red: Double((rgb >> 16) & 0xFF) / 255, green: Double((rgb >> 8) & 0xFF) / 255, blue: Double(rgb & 0xFF) / 255)
    }

    var ns: NSColor { NSColor(srgbRed: red, green: green, blue: blue, alpha: 1) }
}

struct Annotation: Equatable {
    enum Shape: String, CaseIterable {
        case arrow, line, rect, ellipse, pen, marker, text, label
    }

    let id: String
    let shape: Shape
    /// Global screen points: from and to, two corners, a stroke, or a text's top-left.
    var points: [CGPoint]
    let text: String?
    /// The colour's name as given, for listing it back.
    let colorName: String
    let color: AnnotationColor
    let background: AnnotationColor?
    var width: Double
    /// Text size in points; resizing scales it.
    var fontSize: Double
    /// Kept after the question ends, until `expires`.
    let keep: Bool
    var expires: Date?

    var isText: Bool { shape == .text || shape == .label }

    /// Roughly where it is drawn, for selection outlines and resizing about the middle.
    var bounds: CGRect {
        guard let first = points.first else { return .null }
        if isText {
            let size = CGSize(width: Double((text ?? "").count) * fontSize * 0.6 + 12, height: fontSize * 1.4 + 8)
            return CGRect(origin: first, size: size)
        }
        let xs = points.map(\.x), ys = points.map(\.y)
        return CGRect(x: xs.min()!, y: ys.min()!, width: xs.max()! - xs.min()!, height: ys.max()! - ys.min()!)
    }
}

/// Every annotation on screen, and what select, copy and paste act on.
struct AnnotationStore: Equatable {
    static let limit = 100
    /// How long a kept annotation stays when no time is given.
    static let keptSeconds = 120.0

    private(set) var items: [Annotation] = []
    private(set) var selected: Set<String> = []
    private var clipboard: [Annotation] = []
    private var next = 1

    struct Style {
        var text: String?
        var color = "red"
        var background: String?
        var width: Double?
        var keep = false
        var seconds: Double?
    }

    /// Draws one shape; returns its id.
    mutating func draw(_ shape: Annotation.Shape, points: [CGPoint], style: Style, now: Date) throws -> String {
        guard items.count < Self.limit else { throw HelperError("There are \(Self.limit) annotations: erase some first.") }
        switch shape {
        case .arrow, .line, .rect, .ellipse:
            guard points.count == 2 else { throw HelperError("A \(shape.rawValue) needs exactly two points.") }
        case .pen, .marker:
            guard points.count >= 2 else { throw HelperError("A \(shape.rawValue) stroke needs at least two points.") }
        case .text, .label:
            guard points.count == 1 else { throw HelperError("A \(shape.rawValue) needs one point.") }
            guard let text = style.text?.trimmingCharacters(in: .whitespacesAndNewlines), !text.isEmpty else {
                throw HelperError("A \(shape.rawValue) needs “text”.")
            }
        }
        guard let color = AnnotationColor.parse(style.color) else {
            throw HelperError("“\(style.color)” isn't a colour: use a name such as red or blue, or #RRGGBB.")
        }
        var background: AnnotationColor?
        if let name = style.background {
            guard let parsed = AnnotationColor.parse(name) else { throw HelperError("“\(name)” isn't a colour.") }
            background = parsed
        }
        let defaultWidth = shape == .marker ? 14.0 : 3.0
        let seconds = style.seconds ?? (style.keep ? Self.keptSeconds : nil)
        let id = "a\(next)"
        next += 1
        items.append(
            Annotation(
                id: id, shape: shape, points: points, text: style.text.map { String($0.prefix(200)) },
                colorName: style.color.lowercased(), color: color,
                background: background ?? (shape == .label ? AnnotationColor.parse("white") : nil),
                width: min(20, max(1, style.width ?? defaultWidth)), fontSize: 15, keep: style.keep,
                expires: seconds.map { now.addingTimeInterval(min(600, max(1, $0))) }))
        return id
    }

    mutating func select(_ ids: [String]) throws {
        try check(ids)
        selected = Set(ids)
    }

    mutating func move(_ ids: [String], dx: Double, dy: Double) throws {
        try check(ids)
        for index in items.indices where ids.contains(items[index].id) {
            items[index].points = items[index].points.map { CGPoint(x: $0.x + dx, y: $0.y + dy) }
        }
    }

    /// Scales each about its own middle; text grows from its top-left.
    mutating func resize(_ ids: [String], scale: Double) throws {
        try check(ids)
        guard (0.1...10).contains(scale) else { throw HelperError("“scale” must be between 0.1 and 10.") }
        for index in items.indices where ids.contains(items[index].id) {
            if items[index].isText {
                items[index].fontSize = min(200, max(6, items[index].fontSize * scale))
                continue
            }
            let middle = CGPoint(x: items[index].bounds.midX, y: items[index].bounds.midY)
            items[index].points = items[index].points.map {
                CGPoint(x: middle.x + ($0.x - middle.x) * scale, y: middle.y + ($0.y - middle.y) * scale)
            }
        }
    }

    mutating func copy(_ ids: [String]) throws {
        try check(ids)
        clipboard = items.filter { ids.contains($0.id) }
    }

    /// The copied annotations again, offset; returns the new ids.
    mutating func paste(dx: Double, dy: Double) throws -> [String] {
        guard !clipboard.isEmpty else { throw HelperError("Nothing is copied: copy annotations first.") }
        guard items.count + clipboard.count <= Self.limit else {
            throw HelperError("There are too many annotations: erase some first.")
        }
        var ids: [String] = []
        for original in clipboard {
            let id = "a\(next)"
            next += 1
            ids.append(id)
            items.append(
                Annotation(
                    id: id, shape: original.shape, points: original.points.map { CGPoint(x: $0.x + dx, y: $0.y + dy) },
                    text: original.text, colorName: original.colorName, color: original.color,
                    background: original.background, width: original.width, fontSize: original.fontSize,
                    keep: original.keep, expires: original.expires))
        }
        selected = Set(ids)
        return ids
    }

    mutating func erase(_ ids: [String]) throws {
        try check(ids)
        items.removeAll { ids.contains($0.id) }
        selected.subtract(ids)
    }

    mutating func clear() {
        items.removeAll()
        selected.removeAll()
    }

    /// A question ended or began: only annotations asked to stay remain.
    mutating func endQuestion() {
        items.removeAll { !$0.keep }
        selected = selected.filter { id in items.contains { $0.id == id } }
    }

    /// Drops annotations whose time is up; true when any went.
    mutating func expire(now: Date) -> Bool {
        let before = items.count
        items.removeAll { $0.expires.map { $0 <= now } ?? false }
        selected = selected.filter { id in items.contains { $0.id == id } }
        return items.count != before
    }

    var nextExpiry: Date? { items.compactMap(\.expires).min() }

    /// One line per annotation, with points as `pixel` gives them.
    func listing(_ pixel: (CGPoint) -> String) -> String {
        guard !items.isEmpty else { return "No annotations." }
        return items.map { item in
            var line = "\(item.id) \(item.shape.rawValue) \(item.colorName) "
                + item.points.prefix(2).map(pixel).joined(separator: "-")
            if item.points.count > 2 { line += " (\(item.points.count) points)" }
            if let text = item.text { line += " “\(text)”" }
            if selected.contains(item.id) { line += " selected" }
            if item.keep { line += " kept" }
            return line
        }.joined(separator: "\n")
    }

    private func check(_ ids: [String]) throws {
        guard !ids.isEmpty else { throw HelperError("“ids” is missing.") }
        let unknown = ids.filter { id in !items.contains { $0.id == id } }
        guard unknown.isEmpty else {
            let known = items.map(\.id).joined(separator: ", ")
            throw HelperError(
                "No annotation \(unknown.joined(separator: ", ")). "
                    + (known.isEmpty ? "There are none." : "There are: \(known)."))
        }
    }
}

/// Draws the store in a click-through panel on each display.
@MainActor
final class AnnotationOverlay {
    private(set) var store = AnnotationStore()
    private var panels: [CGDirectDisplayID: (NSPanel, AnnotationView)] = [:]
    private var expiry: Timer?

    func change<T>(_ edit: (inout AnnotationStore) throws -> T) rethrows -> T {
        let result = try edit(&store)
        render()
        return result
    }

    private func render() {
        _ = store.expire(now: Date())
        let displays = Display.all()
        for (id, (panel, _)) in panels where !displays.contains(where: { $0.id == id }) {
            panel.orderOut(nil)
            panels[id] = nil
        }
        for display in displays {
            let shown = store.items.filter { $0.bounds.insetBy(dx: -40, dy: -40).intersects(display.bounds) }
            if shown.isEmpty {
                panels[display.id]?.0.orderOut(nil)
                continue
            }
            let (panel, view) = panels[display.id] ?? makePanel(display)
            panels[display.id] = (panel, view)
            if let frame = Self.appKitFrame(display.id) { panel.setFrame(frame, display: false) }
            view.origin = display.bounds.origin
            view.items = shown
            view.selected = store.selected
            view.needsDisplay = true
            panel.orderFrontRegardless()
        }
        scheduleExpiry()
    }

    /// Wakes when the next kept annotation's time is up, so stale ones go by themselves.
    private func scheduleExpiry() {
        expiry?.invalidate()
        expiry = nil
        guard let next = store.nextExpiry else { return }
        expiry = Timer.scheduledTimer(withTimeInterval: max(0.05, next.timeIntervalSinceNow), repeats: false) {
            [weak self] _ in
            MainActor.assumeIsolated { self?.render() }
        }
    }

    private func makePanel(_ display: Display) -> (NSPanel, AnnotationView) {
        let panel = NSPanel(
            contentRect: Self.appKitFrame(display.id) ?? .zero, styleMask: [.borderless, .nonactivatingPanel],
            backing: .buffered, defer: true)
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.hasShadow = false
        panel.ignoresMouseEvents = true
        panel.level = .statusBar
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
        let view = AnnotationView()
        panel.contentView = view
        return (panel, view)
    }

    private static func appKitFrame(_ id: CGDirectDisplayID) -> NSRect? {
        NSScreen.screens.first {
            ($0.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber)?.uint32Value == id
        }?.frame
    }
}

/// One display's annotations, in a flipped view so global points map by a shift.
final class AnnotationView: NSView {
    var origin = CGPoint.zero
    var items: [Annotation] = []
    var selected: Set<String> = []

    override var isFlipped: Bool { true }

    override func draw(_ dirtyRect: NSRect) {
        for item in items {
            let points = item.points.map { CGPoint(x: $0.x - origin.x, y: $0.y - origin.y) }
            let alpha = item.shape == .marker ? 0.4 : 1
            item.color.ns.withAlphaComponent(alpha).setStroke()
            let path = NSBezierPath()
            path.lineWidth = item.width
            path.lineCapStyle = .round
            path.lineJoinStyle = .round
            switch item.shape {
            case .line, .pen, .marker:
                path.move(to: points[0])
                for point in points.dropFirst() { path.line(to: point) }
                path.stroke()
            case .arrow:
                Self.arrow(from: points[0], to: points[1], width: item.width).stroke()
            case .rect:
                NSBezierPath(rect: Self.rect(points[0], points[1])).with(width: item.width).stroke()
            case .ellipse:
                NSBezierPath(ovalIn: Self.rect(points[0], points[1])).with(width: item.width).stroke()
            case .text, .label:
                drawText(item, at: points[0])
            }
            if selected.contains(item.id) {
                let outline = NSBezierPath(rect: item.bounds.offsetBy(dx: -origin.x, dy: -origin.y).insetBy(dx: -6, dy: -6))
                outline.setLineDash([5, 4], count: 2, phase: 0)
                outline.lineWidth = 1.5
                NSColor.systemBlue.setStroke()
                outline.stroke()
            }
        }
    }

    private func drawText(_ item: Annotation, at point: CGPoint) {
        let attributes: [NSAttributedString.Key: Any] = [
            .font: NSFont.systemFont(ofSize: item.fontSize, weight: .semibold), .foregroundColor: item.color.ns,
        ]
        let text = NSAttributedString(string: item.text ?? "", attributes: attributes)
        let size = text.size()
        // A label sits just below and right of the spot it points at, with a tick to it.
        let offset = item.shape == .label ? CGPoint(x: 14, y: 14) : .zero
        let box = CGRect(x: point.x + offset.x, y: point.y + offset.y, width: size.width + 12, height: size.height + 8)
        if let background = item.background {
            background.ns.withAlphaComponent(0.92).setFill()
            NSBezierPath(roundedRect: box, xRadius: 6, yRadius: 6).fill()
            item.color.ns.setStroke()
            NSBezierPath(roundedRect: box, xRadius: 6, yRadius: 6).with(width: 1.5).stroke()
        }
        if item.shape == .label {
            item.color.ns.setStroke()
            Self.arrow(from: CGPoint(x: box.minX + 4, y: box.minY + 4), to: point, width: 2).stroke()
        }
        text.draw(at: CGPoint(x: box.minX + 6, y: box.minY + 4))
    }

    private static func rect(_ a: CGPoint, _ b: CGPoint) -> CGRect {
        CGRect(x: min(a.x, b.x), y: min(a.y, b.y), width: abs(a.x - b.x), height: abs(a.y - b.y))
    }

    private static func arrow(from start: CGPoint, to end: CGPoint, width: Double) -> NSBezierPath {
        let path = NSBezierPath()
        path.lineWidth = width
        path.lineCapStyle = .round
        path.lineJoinStyle = .round
        path.move(to: start)
        path.line(to: end)
        let angle = atan2(end.y - start.y, end.x - start.x)
        let head = max(10, width * 4)
        for side in [-0.45, 0.45] {
            path.move(to: end)
            path.line(to: CGPoint(x: end.x - head * cos(angle + side), y: end.y - head * sin(angle + side)))
        }
        return path
    }
}

extension NSBezierPath {
    fileprivate func with(width: Double) -> NSBezierPath {
        lineWidth = width
        return self
    }
}

/// Part of `Groot --self-test`: the annotation store, without drawing anything.
enum AnnotationTests {
    static func run() -> Bool {
        // Arrange
        let now = Date(timeIntervalSince1970: 1000)
        var store = AnnotationStore()
        let arrow = try? store.draw(
            .arrow, points: [CGPoint(x: 0, y: 0), CGPoint(x: 100, y: 0)], style: .init(), now: now)
        let label = try? store.draw(
            .label, points: [CGPoint(x: 10, y: 10)],
            style: .init(text: "Export", color: "#00ff00", background: "yellow", keep: true), now: now)
        let ring = try? store.draw(
            .ellipse, points: [CGPoint(x: 0, y: 0), CGPoint(x: 20, y: 20)], style: .init(seconds: 5), now: now)
        let badColor = (try? store.draw(.line, points: [.zero, .zero], style: .init(color: "mauve"), now: now)) == nil
        let textless = (try? store.draw(.text, points: [.zero], style: .init(), now: now)) == nil
        let onePointArrow = (try? store.draw(.arrow, points: [.zero], style: .init(), now: now)) == nil

        // Act
        try? store.move(["a1"], dx: 5, dy: 10)
        try? store.resize(["a3"], scale: 2)
        try? store.copy(["a1"])
        let pasted = try? store.paste(dx: 20, dy: 20)
        let unknown = (try? store.erase(["a9"])) == nil
        try? store.erase(["a1"])
        var expired = store
        let went = expired.expire(now: now.addingTimeInterval(6))
        var ended = store
        ended.endQuestion()
        var later = store
        _ = later.expire(now: now.addingTimeInterval(AnnotationStore.keptSeconds + 1))

        // Assert
        let moved = store.items.first { $0.id == "a4" }?.points
        let resized = store.items.first { $0.id == "a3" }?.points
        let checks = [
            ("ids in order", arrow == "a1" && label == "a2" && ring == "a3"),
            ("bad colour, missing text and wrong points refused", badColor && textless && onePointArrow),
            ("paste copies the moved arrow, offset", pasted == ["a4"]
                && moved == [CGPoint(x: 25, y: 30), CGPoint(x: 125, y: 30)]),
            ("pasted ones are selected", store.selected == ["a4"]),
            ("resize about the middle", resized == [CGPoint(x: -10, y: -10), CGPoint(x: 30, y: 30)]),
            ("unknown id refused", unknown),
            ("erase", !store.items.contains { $0.id == "a1" }),
            ("time limit", went && !expired.items.contains { $0.id == "a3" }),
            ("question end keeps only kept ones", ended.items.map(\.id) == ["a2"]),
            ("kept ones go after their time", !later.items.contains { $0.id == "a2" }),
            ("label gets its background", store.items.first { $0.id == "a2" }?.background == AnnotationColor.parse("yellow")),
            ("listing", store.listing { "(\(Int($0.x)),\(Int($0.y)))" }.contains("a2 label #00ff00 (10,10) “Export” kept")),
        ]
        for (name, ok) in checks { print("\(ok ? "ok  " : "FAIL") annotate: \(name)") }
        return checks.allSatisfy { $0.1 }
    }
}
