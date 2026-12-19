// A conversation session (⌥⇧/): Groot keeps listening, and each thing the user
// says ends when they pause. Only the moment of the pause is decided here; what
// was said goes to Groot like any spoken question.

import Foundation

/// Decides when the user has finished saying one thing: words, then a pause.
/// It goes by the recognizer's words, not loudness, so a fan or a hum never
/// counts as speech.
struct Endpointer {
    /// This long with no new words ends what was said.
    static let pause: TimeInterval = 1.2
    /// Nobody says one thing for this long; it ends even if words keep coming.
    static let longest: TimeInterval = 30

    private var firstWords: Date?
    private var lastWords: Date?

    mutating func heard(at time: Date) {
        if firstWords == nil { firstWords = time }
        lastWords = time
    }

    /// Asked about ten times a second: has the user said something and paused?
    func finished(at time: Date) -> Bool {
        guard let first = firstWords, let last = lastWords else { return false }
        return time.timeIntervalSince(last) >= Self.pause || time.timeIntervalSince(first) >= Self.longest
    }

    static func selfTest() -> Bool {
        let start = Date(timeIntervalSinceReferenceDate: 0)
        func after(_ heard: [TimeInterval], at time: TimeInterval) -> Bool {
            var endpointer = Endpointer()
            for moment in heard { endpointer.heard(at: start + moment) }
            return endpointer.finished(at: start + time)
        }
        let cases: [(String, Bool, Bool)] = [
            ("silence never ends", after([], at: 60), false),
            ("still talking", after([0, 0.4, 0.8], at: 1.5), false),
            ("a short breath", after([0, 1.0], at: 2.1), false),
            ("a pause after words", after([0, 0.4], at: 1.6), true),
            ("one word, then quiet", after([0], at: 1.2), true),
            ("talking too long", after(Array(stride(from: 0, through: 30, by: 0.5)), at: 30), true),
        ]
        var passed = true
        for (name, got, expected) in cases {
            let ok = got == expected
            passed = passed && ok
            print("\(ok ? "ok  " : "FAIL") session: \(name): \(got)")
        }
        return passed
    }
}

/// Waits for the end of one thing said: the endpointer's verdict, or the session ending.
@MainActor
private final class Utterance {
    private var endpointer = Endpointer()
    private var waiting: CheckedContinuation<Void, Never>?
    private var over = false

    func heard() { endpointer.heard(at: Date()) }

    func tick() {
        if endpointer.finished(at: Date()) { end() }
    }

    func end() {
        guard !over else { return }
        over = true
        waiting?.resume()
        waiting = nil
    }

    func wait() async {
        guard !over else { return }
        await withCheckedContinuation { waiting = $0 }
    }
}

extension Listening {
    /// Listens until the user has said something and paused, then returns the
    /// text. Throws CancellationError when the task is cancelled (the session ended).
    @MainActor
    static func hearOne(locale: Locale, level: @escaping (Float) -> Void) async throws -> String {
        let utterance = Utterance()
        let listening = try await Listening.start(
            locale: locale,
            level: { loudness in
                level(loudness)
                MainActor.assumeIsolated { utterance.tick() }
            },
            heard: { DispatchQueue.main.async { MainActor.assumeIsolated { utterance.heard() } } })
        await withTaskCancellationHandler {
            await utterance.wait()
        } onCancel: {
            Task { @MainActor in utterance.end() }
        }
        if Task.isCancelled {
            await listening.cancel()
            throw CancellationError()
        }
        return try await listening.finish()
    }
}
