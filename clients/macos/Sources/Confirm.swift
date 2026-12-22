// Asking the user before a step that sends, posts, buys, books, deletes or
// shares: the Groot panel shows the step with Do it and Stop, and it can also
// be answered out loud.
// Whichever comes first (a click, a spoken yes or no, or Esc) decides, and the
// card closes. The microphone opens only after Groot has finished asking, so it
// never hears its own question, and closes the moment the card is answered, so
// a reply can only ever answer the card on screen.

import AppKit

/// What a spoken reply to "Should I …?" means: yes, no, or neither (keep listening).
enum SpokenAnswer {
    /// A yes counts only in a short reply: a long sentence is more likely someone
    /// else talking (a call, a video) than the user answering. A no counts at any
    /// length, and wins over a yes in the same reply.
    static let longestYes = 8

    private static let yesWords: Set<String> = [
        "yes", "yeah", "yep", "yup", "sure", "ok", "okay", "confirm", "confirmed", "proceed", "approve",
        "approved", "affirmative", "haan",
    ]
    private static let yesPhrases = [
        "go ahead", "do it", "go for it", "please do", "send it", "post it", "submit it", "buy it", "book it",
        "delete it", "share it",
    ]
    private static let noWords: Set<String> = [
        "no", "nope", "nah", "stop", "cancel", "dont", "abort", "nevermind", "nahi", "nahin",
    ]
    private static let noPhrases = ["do not", "not now", "never mind"]

    static func parse(_ text: String) -> Bool? {
        let words = text.lowercased()
            .replacingOccurrences(of: "’", with: "")
            .replacingOccurrences(of: "'", with: "")
            .split(whereSeparator: { !$0.isLetter })
            .map(String.init)
        guard !words.isEmpty else { return nil }
        let spaced = " " + words.joined(separator: " ") + " "
        func says(_ phrase: String) -> Bool { spaced.contains(" \(phrase) ") }
        if words.contains(where: noWords.contains) || noPhrases.contains(where: says) { return false }
        let yes = words.contains(where: yesWords.contains) || yesPhrases.contains(where: says)
        return yes && words.count <= longestYes ? true : nil
    }

    /// Part of `Groot --self-test`.
    static func selfTest() -> Bool {
        let cases: [(String, Bool?)] = [
            ("Yes.", true),
            ("Yeah, do it.", true),
            ("Go ahead", true),
            ("Send it!", true),
            ("Confirm", true),
            ("OK", true),
            ("No.", false),
            ("Stop", false),
            ("Cancel that", false),
            ("Don't send it", false),
            ("No, don't do it", false),
            ("Yes, no wait, stop", false),
            ("Not now", false),
            ("I know", nil),
            ("Hmm, let me think", nil),
            ("", nil),
            ("yes so anyway as I was saying the meeting moved to Friday", nil),
        ]
        var passed = true
        for (said, expected) in cases {
            let got = parse(said)
            let ok = got == expected
            passed = passed && ok
            print("\(ok ? "ok  " : "FAIL") confirm: “\(said)”: \(String(describing: got))")
        }
        return passed
    }
}

/// One pending confirmation: the panel on screen and the microphone waiting for its answer.
@MainActor
final class Confirmation {
    private let what: String
    private let panel: Panel
    private var answer: Bool?
    private var waiting: CheckedContinuation<Bool, Never>?
    private weak var voice: VoiceLink?

    /// A timed review rather than a question: unless someone stops it by then, it goes ahead.
    private let deadline: Date?

    init(_ what: String, panel: Panel, review seconds: Double? = nil) {
        self.what = what
        self.panel = panel
        deadline = seconds.map { Date().addingTimeInterval($0) }
    }

    /// Shows the step in the panel, asks out loud, and waits for the first answer.
    /// A timed review says what it is about to do and answers yes by itself at
    /// its deadline; a no (clicked, said or Esc) before then stops it.
    func ask(voice: VoiceLink?) async -> Bool {
        let reply: (Bool) -> Void = { [weak self] approved in self?.resolve(approved) }
        self.voice = voice
        if let deadline {
            panel.countdown(what, until: deadline, answer: reply)
            let seconds = Int(deadline.timeIntervalSinceNow.rounded())
            voice?.ask("In \(seconds) seconds I'll \(what). Say stop to cancel.") { [weak self] heard in
                guard let approved = SpokenAnswer.parse(heard) else { return }
                self?.resolve(approved)
            }
            Task { [weak self] in
                try? await Task.sleep(for: .seconds(max(0, deadline.timeIntervalSinceNow)))
                self?.resolve(true)
            }
        } else {
            panel.confirm(what, answer: reply)
            voice?.ask("Should I \(what)?") { [weak self] heard in
                guard let approved = SpokenAnswer.parse(heard) else { return }
                self?.resolve(approved)
            }
        }
        return await withCheckedContinuation { continuation in
            if let answer {
                continuation.resume(returning: answer)
            } else {
                waiting = continuation
            }
        }
    }

    /// The first answer decides and closes the card; later ones change nothing.
    func resolve(_ approved: Bool) {
        guard answer == nil else { return }
        answer = approved
        voice?.endQuestion()
        panel.endConfirm()
        waiting?.resume(returning: approved)
        waiting = nil
    }
}
