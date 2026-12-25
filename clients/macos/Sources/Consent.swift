// The yes the user has already given, so no step is asked about twice.
//
// It comes from one of two places: their yes to the card Groot put up right
// before the step, or their own words, when all they say is to send what is on
// the screen ("submit it"). Words never stand in for a yes to deleting, paying
// or anything else that isn't sending. An open microphone hears other people
// too, so words it picked up count only over a message Groot has just typed.
//
// It covers one step, of the kind they said yes to, in the app they said it
// about, and only while nothing has changed what would go out.

import Foundation

struct Consent {
    private struct Given {
        let commit: Commit
        let app: pid_t
    }

    /// How long a message Groot typed counts as the one "send it" means.
    private static let draftLifetime = Duration.seconds(600)

    private var given: Given?
    private var draft: (app: pid_t, at: ContinuousClock.Instant)?

    /// A new question: any earlier yes is over. `deliberate`: it was typed, held
    /// to talk or said to Groot by name, not just heard by an open microphone.
    mutating func begin(saying words: String, deliberate: Bool, in app: pid_t?, at now: ContinuousClock.Instant = .now) {
        given = nil
        guard let app, SpokenAnswer.ordersSending(words) else { return }
        let drafted = draft.map { $0.app == app && now - $0.at <= Self.draftLifetime } ?? false
        if deliberate || drafted { given = Given(commit: .send, app: app) }
    }

    /// They said yes to a card about a step of this kind.
    mutating func approve(_ commit: Commit?, in app: pid_t?) {
        given = if let commit, let app { Given(commit: commit, app: app) } else { nil }
    }

    /// Whether they have said yes to a step of this kind, here and now.
    func covers(_ commit: Commit?, in app: pid_t?) -> Bool {
        guard let given, let commit, let app else { return false }
        return given.commit == commit && given.app == app
    }

    /// Groot typed something there: what would go out is no longer what they saw.
    mutating func typed(in app: pid_t, at now: ContinuousClock.Instant = .now) {
        given = nil
        draft = (app, now)
    }

    /// A step that may have changed what is on the screen, or the one they said yes to.
    mutating func end() { given = nil }

    /// Something was sent from `app`: what Groot typed there is gone.
    mutating func sent(from app: pid_t) {
        given = nil
        if draft?.app == app { draft = nil }
    }

    /// Part of `Groot --self-test`.
    static func selfTest() -> Bool {
        let now = ContinuousClock.now
        /// Whether sending in app 1 is covered after `steps`.
        func sends(_ commit: Commit = .send, in app: pid_t = 1, _ steps: (inout Consent) -> Void) -> Bool {
            var consent = Consent()
            steps(&consent)
            return consent.covers(commit, in: app)
        }
        func submit(_ consent: inout Consent, deliberate: Bool = true, later: Duration = .zero) {
            consent.begin(saying: "okay, hit enter and submit it please", deliberate: deliberate, in: 1, at: now + later)
        }
        let checks = [
            ("told to submit it", sends { submit(&$0) }),
            ("told to submit it, for another app", !sends(in: 2) { submit(&$0) }),
            ("told to submit it, never for deleting", !sends(.remove) { submit(&$0) }),
            ("told to submit it, never for paying", !sends(.pay) { submit(&$0) }),
            ("heard “submit it” in the room", !sends { submit(&$0, deliberate: false) }),
            ("heard “submit it” over Groot's own draft", sends { $0.typed(in: 1, at: now); submit(&$0, deliberate: false) }),
            ("heard it over a draft in another app", !sends { $0.typed(in: 2, at: now); submit(&$0, deliberate: false) }),
            ("heard it long after the draft", !sends {
                $0.typed(in: 1, at: now); submit(&$0, deliberate: false, later: .seconds(601)) }),
            ("heard it after the draft was sent", !sends {
                $0.typed(in: 1, at: now); $0.sent(from: 1); submit(&$0, deliberate: false) }),
            ("told to submit it, then Groot typed", !sends { submit(&$0); $0.typed(in: 1, at: now) }),
            ("told to submit it, then another step", !sends { submit(&$0); $0.end() }),
            ("a change to make isn't an order", !sends {
                $0.begin(saying: "change Friday to Monday and send it", deliberate: true, in: 1, at: now) }),
            ("the next question", !sends {
                submit(&$0); $0.begin(saying: "what's the weather", deliberate: true, in: 1, at: now) }),
            ("a yes to the card", sends(.remove) { $0.approve(.remove, in: 1) }),
            ("a yes to a card about something else", !sends(.pay) { $0.approve(.send, in: 1) }),
            ("a yes, used once", !sends { $0.approve(.send, in: 1); $0.sent(from: 1) }),
            ("a yes to a card that commits to nothing", !sends { $0.approve(nil, in: 1) }),
        ]
        for (name, ok) in checks { print("\(ok ? "ok  " : "FAIL") consent: \(name)") }
        return checks.allSatisfy { $0.1 }
    }
}
