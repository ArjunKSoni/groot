// Asking the user before a step that sends, posts, buys, books, deletes or
// shares: the Groot panel shows the step with Do it and Stop, and it can also
// be answered out loud, in any words.
// Whichever comes first (a click, a spoken answer, or Esc) decides, and the
// card closes. Only a plain yes does the step. A plain no doesn't, and neither
// does anything else said to the card ("change Friday to Monday"): those words
// go back to Groot, which does what they say.
// The microphone opens only after Groot has finished asking, so it never hears
// its own question, and closes the moment the card is answered, so a reply can
// only ever answer the card on screen.

import AppKit

/// What a spoken reply to "Should I …?" means.
enum SpokenAnswer: Equatable {
    /// Nothing but a yes: every word agrees, or says to do that very step.
    case yes
    /// Nothing but a no.
    case no
    /// "Hold on": the card stays, and a countdown stops.
    case wait
    /// Anything else: a change, a condition, a question, or someone in the room.
    case words

    /// Longer than this is someone talking, however agreeable.
    private static let longestYes = 12

    private static let yesWords: Set<String> = [
        "yes", "yeah", "yep", "yup", "sure", "ok", "okay", "confirm", "confirmed", "proceed", "approve",
        "approved", "affirmative", "absolutely", "definitely", "haan",
    ]
    private static let noWords: Set<String> = [
        "no", "nope", "nah", "stop", "cancel", "dont", "abort", "nevermind", "nahi", "nahin", "mat",
    ]
    /// Words that change nothing about a yes, a no or an order to send.
    private static let fillers: Set<String> = [
        "please", "now", "just", "then", "and", "it", "that", "this", "them", "the", "i", "said", "already",
        "told", "you", "can", "to", "groot", "hey", "thanks", "thank", "button", "key", "message", "one",
    ]
    /// Ending on one of these, a sentence was cut off: "send it to…".
    private static let dangling: Set<String> = ["to", "and", "then", "the"]
    /// Words that change or limit what a card says, even where it has them too.
    private static let turning: Set<String> = [
        "not", "but", "except", "instead", "only", "if", "unless", "when", "after", "before", "until", "first", "without",
    ]
    /// Doing any step on a card, in so many words.
    private static let pressing: Set<String> = ["press", "click", "hit", "tap"]
    private static let sending: Set<String> = ["send", "submit", "post"]
    private static let returnKey: Set<String> = ["enter", "return"]
    /// "It's fine not to ask" is neither a yes nor a no: it goes before the rest is read.
    private static let aboutAsking =
        #"\b(?:you )?(?:(?:no|dont) (?:need|have) to (?:ask|confirm)|(?:dont|do not|stop|without) ask(?:ing)?)"#
        + #"(?: me)?(?: again| anymore| every time)?\b"#
    /// Phrases that say yes, no or wait, each read as that one word.
    private static let phrases: [(pattern: String, word: String)] = [
        (#"\b(?:for me|of course)\b"#, "please"),
        (#"\b(?:go ahead|go for it|do (?:it|that)|please do|(?:looks|sounds) (?:good|right|fine)|"#
            + #"thats (?:right|fine|correct)|kar do)\b"#, "yes"),
        (#"\b(?:do not|not now|not yet|never mind)\b"#, "no"),
        (#"\b(?:hold on|hang on|let me (?:check|think|see|read|look)|(?:give me|just|wait)? ?"#
            + #"(?:a|one) (?:second|sec|moment|minute))\b"#, "wait"),
    ]

    /// The words, with the phrases above read. `for me` keeps its place as a filler.
    private static func words(_ text: String) -> [String] {
        var said = text.lowercased()
            .replacingOccurrences(of: "’", with: "")
            .replacingOccurrences(of: "'", with: "")
            .split(whereSeparator: { !$0.isLetter && !$0.isNumber })
            .joined(separator: " ")
        said = said.replacingOccurrences(of: aboutAsking, with: " ", options: .regularExpression)
        for (pattern, word) in phrases {
            said = said.replacingOccurrences(of: pattern, with: word, options: .regularExpression)
        }
        return said.split(separator: " ").map(String.init)
    }

    /// How `text` answers `card`, whose step commits to `commit`. "Send it" is a
    /// yes to sending and never to deleting, and "rename it" to a card that
    /// starts "Rename…". Nil when nothing was said.
    static func parse(_ text: String, to card: String, for commit: Commit?) -> SpokenAnswer? {
        guard text.contains(where: \.isLetter) else { return nil }
        let words = words(text)
        let named = card.lowercased().split(whereSeparator: { !$0.isLetter }).prefix(1).map(String.init)
        let doing = pressing.union(commit?.verbs ?? []).union(commit == .send ? returnKey : []).union(named)
        let known = yesWords.union(noWords).union(fillers).union(doing).union(returnKey)
            .union(["wait", "hmm", "hm"]).union(Commit.allVerbs)
        if !words.isEmpty, words.allSatisfy(known.contains) {
            if words.contains(where: noWords.contains) { return .no }
            if words.contains("wait") { return .wait }
        }
        // Saying the card back agrees with it, unless a word turns it round.
        let restated = Set(card.lowercased().split(whereSeparator: { !$0.isLetter && !$0.isNumber }).map(String.init))
            .subtracting(turning).subtracting(noWords).subtracting(Commit.allVerbs)
        let agreeing = yesWords.union(fillers).union(restated).union(doing)
        let yes = words.contains { yesWords.contains($0) || doing.contains($0) }
            && !dangling.contains(words.last ?? "")
        return yes && words.count <= longestYes && words.allSatisfy(agreeing.contains) ? .yes : .words
    }

    /// Whether a no is anywhere in it. Enough to stop a countdown, whoever said it.
    static func objects(_ text: String) -> Bool { words(text).contains(where: noWords.contains) }

    /// Whether all the user said is to send what is on the screen: "submit it",
    /// "yeah, please press enter, send it". A person, a time, a condition or
    /// anything else in it makes it a request to work on, not an order.
    static func ordersSending(_ text: String) -> Bool {
        let words = words(text)
        let presses = words.contains(where: pressing.contains) && words.contains(where: returnKey.contains)
        guard presses || words.contains(where: sending.contains), words.count <= longestYes,
            !dangling.contains(words.last ?? "")
        else { return false }
        return words.allSatisfy(yesWords.union(fillers).union(pressing).union(sending).union(returnKey).contains)
    }

    /// Part of `Groot --self-test`.
    static func selfTest() -> Bool {
        let card = "Share the notes from Friday, not Monday, with Ariel"
        let cases: [(String, Commit?, SpokenAnswer?)] = [
            ("Share it", nil, .yes),
            ("Rename it", nil, .words),
            // Saying the card back is a yes; saying anything else with it isn't.
            ("Yes, share the notes with Ariel", nil, .yes),
            ("Yes, send it to Ariel", .send, .yes),
            ("Yes, send it to Sam", .send, .words),
            ("Yes, but not to Ariel", .send, .words),
            ("Yes, not Friday", .send, .words),
            ("Ariel", .send, .words),
            ("Yes.", .send, .yes),
            ("Yeah, do it.", .send, .yes),
            ("Go ahead", .remove, .yes),
            ("Send it!", .send, .yes),
            ("Confirm", .pay, .yes),
            ("OK", nil, .yes),
            ("Okay, hit enter and submit it please.", .send, .yes),
            ("Press send, just send it.", .send, .yes),
            ("No need to ask me again, just send it", .send, .yes),
            ("Don't ask, submit it", .send, .yes),
            ("I already told you, yes", .send, .yes),
            ("That's fine, go ahead", nil, .yes),
            ("Yes, delete it", .remove, .yes),
            ("No.", .send, .no),
            ("Stop", nil, .no),
            ("Cancel that", .pay, .no),
            ("Don't send it", .send, .no),
            ("No, don't do it", .send, .no),
            ("Yes, no wait, stop", .send, .no),
            ("Not now", .send, .no),
            ("Don't ask, don't send it", .send, .no),
            ("Wait", nil, .wait),
            ("Hold on, let me check", .send, .wait),
            ("Hmm, let me think", nil, .wait),
            ("Give me a second", nil, .wait),
            // A change, a condition or a question is never a yes.
            ("Yes, but change Friday to Monday", .send, .words),
            ("Change Friday to Monday first", .send, .words),
            ("No, send it to Sam instead", .send, .words),
            ("Yes, if Ariel is still there", .send, .words),
            ("Send it at 5", .send, .words),
            ("Send it to", .send, .words),
            ("Is that the right Ariel?", .send, .words),
            ("Send it", .remove, .words),
            ("Delete it", .send, .words),
            ("Don't ask me again", .send, .words),
            ("I know", .send, .words),
            ("yes so anyway as I was saying the meeting moved to Friday", .send, .words),
            ("", .send, nil),
            ("…", .send, nil),
        ]
        var passed = true
        for (said, commit, expected) in cases {
            let got = parse(said, to: card, for: commit)
            let ok = got == expected
            passed = passed && ok
            print("\(ok ? "ok  " : "FAIL") confirm: “\(said)”: \(String(describing: got))")
        }
        let orders: [(String, Bool)] = [
            ("Submit it", true),
            ("Okay, hit enter and submit it please.", true),
            ("Press send, just send it.", true),
            ("can you post that for me", true),
            ("Press enter", true),
            ("I told you to send it", true),
            ("Send it to", false),
            ("Send it to Ariel", false),
            ("Send it at 5", false),
            ("Don't send it", false),
            ("Should I send it?", false),
            ("Did you send it?", false),
            ("Yes", false),
            ("Click it", false),
            ("Delete it", false),
            ("Fix the typo and send it", false),
        ]
        for (said, expected) in orders {
            let ok = ordersSending(said) == expected
            passed = passed && ok
            print("\(ok ? "ok  " : "FAIL") order to send: “\(said)”: \(ordersSending(said))")
        }
        let objecting = objects("I told him no way") && !objects("I told him later")
        passed = passed && objecting
        print("\(objecting ? "ok  " : "FAIL") confirm: a no anywhere stops a countdown")
        return passed
    }
}

/// A step that wasn't done because the user answered its card in their own words.
struct CardReply: Error { let said: String }

/// How a card was answered.
enum CardAnswer: Equatable {
    case yes
    case no
    /// In the user's own words: the step isn't done, and Groot does what they say.
    case said(String)
}

/// One pending confirmation: the panel on screen and the microphone waiting for its answer.
@MainActor
final class Confirmation {
    private let what: String
    private let commit: Commit?
    private let panel: Panel
    private var answer: CardAnswer?
    private var waiting: CheckedContinuation<CardAnswer, Never>?
    private weak var voice: VoiceLink?

    /// A timed review rather than a question: unless someone stops it by then, it goes ahead.
    /// Nil once the user has asked for time, which makes it a question.
    private var deadline: Date?

    init(_ what: String, commit: Commit?, panel: Panel, review seconds: Double? = nil) {
        self.what = what
        self.commit = commit
        self.panel = panel
        deadline = seconds.map { Date().addingTimeInterval($0) }
    }

    /// Shows the step in the panel, asks out loud, and waits for the first answer.
    /// A timed review says what it is about to do and answers yes by itself at
    /// its deadline; a no (clicked, said or Esc) before then stops it.
    func ask(voice: VoiceLink?) async -> CardAnswer {
        self.voice = voice
        let prompt: String
        if let deadline {
            panel.countdown(what, until: deadline, answer: clicked)
            prompt = "In \(Int(deadline.timeIntervalSinceNow.rounded())) seconds I'll \(what). Say stop to cancel."
            Task { [weak self] in
                try? await Task.sleep(for: .seconds(max(0, deadline.timeIntervalSinceNow)))
                if self?.deadline != nil { self?.resolve(.yes) }
            }
        } else {
            panel.confirm(what, answer: clicked)
            prompt = "Should I \(what)?"
        }
        voice?.ask(prompt) { [weak self] heard, addressed in self?.heard(heard, addressed: addressed) }
        return await withCheckedContinuation { continuation in
            if let answer {
                continuation.resume(returning: answer)
            } else {
                waiting = continuation
            }
        }
    }

    private func clicked(_ approved: Bool) { resolve(approved ? .yes : .no) }

    /// Something said while the card is up. `addressed`: it sounds like an
    /// answer to the card; other talk leaves the card waiting.
    private func heard(_ text: String, addressed: Bool) {
        switch SpokenAnswer.parse(text, to: what, for: commit) {
        case .yes: resolve(.yes)
        case .no: resolve(.no)
        case .wait:
            guard deadline != nil else { return }
            deadline = nil
            panel.confirm(what, answer: clicked)
        case .words where addressed: resolve(.said(text))
        case .words: if deadline != nil, SpokenAnswer.objects(text) { resolve(.no) }
        case nil: break
        }
    }

    /// The first answer decides and closes the card; later ones change nothing.
    func resolve(_ answer: CardAnswer) {
        guard self.answer == nil else { return }
        self.answer = answer
        voice?.endQuestion()
        panel.endConfirm()
        waiting?.resume(returning: answer)
        waiting = nil
    }
}
