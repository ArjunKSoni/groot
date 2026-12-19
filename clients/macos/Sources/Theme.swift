// Groot's design language, in one place. Every surface the helper draws (the
// panel, the buddy, the menu bar glyph, the app icon) takes its colours, type
// and shapes from here.
//
// One surface: everything Groot shows appears in a single panel at the top of
// the screen you're on. One character: the seedling, whose leaves show what
// Groot is doing wherever it appears. One accent: the seedling's green, never
// the system blue. Pollen yellow means only "waiting for you".

import AppKit
import SwiftUI

enum Palette {
    /// The accent: buttons, focus, the ticked state. Deep moss on light, sprout on dark.
    static let accent = adaptive(light: 0x2F7A3D, dark: 0x7CCB69)
    /// Text and symbols on the accent.
    static let onAccent = adaptive(light: 0xFFFFFF, dark: 0x13210F)
    /// Something is waiting for the user: a write to review.
    static let waiting = adaptive(light: 0xB7800F, dark: 0xF0BC45)
    /// Something went wrong.
    static let problem = adaptive(light: 0xB3261E, dark: 0xFF8A7A)
    /// The panel's hairline edge.
    static let edge = adaptive(light: 0x000000, dark: 0xFFFFFF, alpha: 0.12)
    /// Quiet fills: secondary buttons, the key caps, a row under the pointer.
    static let wash = adaptive(light: 0x1B2A1E, dark: 0xEEF5E6, alpha: 0.07)

    /// The seedling's own colours, the same in light and dark.
    enum Seedling {
        static let body = Color(hex: 0xA3D785)
        static let bodyLight = Color(hex: 0xC4E8A9)
        static let leaf = Color(hex: 0x5DB24F)
        static let leafLight = Color(hex: 0x86CF6E)
        static let ink = Color(hex: 0x1B2A1E)
        /// Wilted: an error.
        static let wiltedBody = Color(hex: 0xE2B08A)
        static let wiltedBodyLight = Color(hex: 0xF0CDAE)
        static let wiltedLeaf = Color(hex: 0xB7814B)
    }

    /// The app icon's tile.
    enum Tile {
        static let top = Color(hex: 0x2E6B3E)
        static let bottom = Color(hex: 0x173D23)
        static let glow = Color(hex: 0x4C9A5C)
        static let dew = Color(hex: 0xEEF5E6)
    }

    private static func adaptive(light: UInt32, dark: UInt32, alpha: CGFloat = 1) -> Color {
        Color(
            nsColor: NSColor(name: nil) { appearance in
                let isDark = appearance.bestMatch(from: [.aqua, .darkAqua]) == .darkAqua
                return NSColor(hex: isDark ? dark : light, alpha: alpha)
            })
    }
}

/// Rounded for Groot's own voice (the field, titles, buttons); the plain system
/// face for what is read at length (answers, arguments).
enum Typeface {
    static let field = Font.system(size: 20, weight: .regular, design: .rounded)
    static let title = Font.system(size: 15, weight: .semibold, design: .rounded)
    static let lead = Font.system(size: 17, weight: .medium, design: .rounded)
    static let body = Font.system(size: 14)
    static let detail = Font.system(size: 12)
    static let button = Font.system(size: 13, weight: .semibold, design: .rounded)
    static let key = Font.system(size: 11, weight: .medium, design: .rounded)

    /// The answer face as AppKit sees it, for measuring.
    static let bodyMetrics = NSFont.systemFont(ofSize: 14)
}

enum Metrics {
    static let panelWidth: CGFloat = 600
    static let panelRadius: CGFloat = 24
    static let gutter: CGFloat = 18
    static let headerHeight: CGFloat = 60
    /// The tallest a scrolling body (an answer, the to-dos) grows before it scrolls.
    static let bodyMaxHeight: CGFloat = 380
    static let seedlingInHeader: CGFloat = 36
}

extension Color {
    init(hex: UInt32) {
        self.init(nsColor: NSColor(hex: hex))
    }
}

extension NSColor {
    convenience init(hex: UInt32, alpha: CGFloat = 1) {
        self.init(
            srgbRed: CGFloat((hex >> 16) & 0xFF) / 255, green: CGFloat((hex >> 8) & 0xFF) / 255,
            blue: CGFloat(hex & 0xFF) / 255, alpha: alpha)
    }
}

// MARK: - Components

/// Capsule buttons. Primary is the one thing to do next; there is at most one.
struct GrootButtonStyle: ButtonStyle {
    enum Kind { case primary, secondary }
    let kind: Kind

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(Typeface.button)
            .padding(.horizontal, 16)
            .frame(height: 30)
            .foregroundStyle(kind == .primary ? Palette.onAccent : Color.primary)
            .background(Capsule().fill(kind == .primary ? Palette.accent : Palette.wash))
            .opacity(configuration.isPressed ? 0.75 : 1)
            .contentShape(Capsule())
    }
}

extension ButtonStyle where Self == GrootButtonStyle {
    static var primary: GrootButtonStyle { GrootButtonStyle(kind: .primary) }
    static var secondary: GrootButtonStyle { GrootButtonStyle(kind: .secondary) }
}

/// A key and what it does: "esc  close".
struct KeyHint: View {
    let key: String
    let does: String

    var body: some View {
        HStack(spacing: 5) {
            Text(key)
                .font(Typeface.key)
                .padding(.horizontal, 5)
                .frame(minWidth: 18, minHeight: 17)
                .background(RoundedRectangle(cornerRadius: 4, style: .continuous).fill(Palette.wash))
            Text(does).font(Typeface.key)
        }
        .foregroundStyle(.secondary)
    }
}

/// The small round close button at the end of the header.
struct CloseButton: View {
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Image(systemName: "xmark")
                .font(.system(size: 10, weight: .bold))
                .frame(width: 22, height: 22)
                .background(Circle().fill(Palette.wash))
                .contentShape(Circle())
        }
        .buttonStyle(.plain)
        .foregroundStyle(.secondary)
        .help("Close")
    }
}
