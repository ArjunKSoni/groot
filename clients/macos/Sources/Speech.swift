// Speech to text, on this Mac.

import AVFoundation
import Speech

/// Collects the finalized text of one recognizer's results. `heard`, when
/// given, is called (off the main thread) whenever words come in, final or not.
func finalText<Results: AsyncSequence & Sendable>(
    _ results: Results, heard: (@Sendable () -> Void)?,
    _ text: @escaping @Sendable (Results.Element) -> AttributedString
) -> Task<String, Error> where Results.Element: SpeechModuleResult {
    Task {
        var parts: [String] = []
        for try await result in results {
            let words = String(text(result).characters)
            if let heard, !words.trimmingCharacters(in: .whitespaces).isEmpty { heard() }
            if result.isFinal { parts.append(words) }
        }
        return parts.joined(separator: " ").trimmingCharacters(in: .whitespacesAndNewlines)
    }
}

/// English (India) and most languages use SpeechTranscriber; languages it does
/// not cover, such as Hindi, fall back to DictationTranscriber. With `heard`,
/// the recognizer also reports words as they are spoken (a conversation
/// session needs them to notice a pause); a hold of the hotkey doesn't.
func recognizer(
    for locale: Locale, heard: (@Sendable () -> Void)? = nil
) async throws -> (any SpeechModule, (Task<String, Error>)) {
    let progressive = heard != nil
    if let supported = await SpeechTranscriber.supportedLocale(equivalentTo: locale) {
        let module = SpeechTranscriber(
            locale: supported, preset: progressive ? .progressiveTranscription : .transcription)
        return (module, finalText(module.results, heard: heard) { $0.text })
    }
    if let supported = await DictationTranscriber.supportedLocale(equivalentTo: locale) {
        let module = DictationTranscriber(
            locale: supported, preset: progressive ? .progressiveShortDictation : .shortDictation)
        return (module, finalText(module.results, heard: heard) { $0.text })
    }
    throw HelperError("speech recognition does not support \(locale.identifier) on this Mac")
}

/// Downloads the on-device model for a language the first time it is used.
func installAssets(for module: any SpeechModule) async throws {
    do {
        if let request = try await AssetInventory.assetInstallationRequest(supporting: [module]) {
            try await request.downloadAndInstall()
        }
    } catch {
        throw HelperError(
            "the speech model for this language is not on this Mac. Add the language under "
                + "System Settings, Keyboard, Dictation, Languages, then try again.")
    }
}

/// One hold of the hotkey, or one thing said in a session: microphone in, text out.
final class Listening {
    private let engine = AVAudioEngine()
    private let analyzer: SpeechAnalyzer
    private let input: AsyncStream<AnalyzerInput>.Continuation
    private let text: Task<String, Error>

    private init(
        analyzer: SpeechAnalyzer, input: AsyncStream<AnalyzerInput>.Continuation, text: Task<String, Error>
    ) {
        self.analyzer = analyzer
        self.input = input
        self.text = text
    }

    /// `level` gets the microphone's loudness (0 to 1) on the main thread, about
    /// ten times a second, for the buddy. `heard` is called whenever words come in.
    static func start(
        locale: Locale, level: @escaping (Float) -> Void, heard: (@Sendable () -> Void)? = nil
    ) async throws -> Listening {
        let (module, text) = try await recognizer(for: locale, heard: heard)
        try await installAssets(for: module)
        guard let format = await SpeechAnalyzer.bestAvailableAudioFormat(compatibleWith: [module]) else {
            throw HelperError("no audio format for speech recognition")
        }
        let (stream, input) = AsyncStream<AnalyzerInput>.makeStream()
        let analyzer = SpeechAnalyzer(modules: [module])
        try await analyzer.start(inputSequence: stream)
        let listening = Listening(analyzer: analyzer, input: input, text: text)
        try listening.openMicrophone(converting: format, level: level)
        return listening
    }

    private func openMicrophone(converting format: AVAudioFormat, level: @escaping (Float) -> Void) throws {
        let mic = engine.inputNode
        let micFormat = mic.outputFormat(forBus: 0)
        guard let converter = AVAudioConverter(from: micFormat, to: format) else {
            throw HelperError("cannot convert microphone audio")
        }
        let input = self.input
        mic.installTap(onBus: 0, bufferSize: 4096, format: micFormat) { buffer, _ in
            let loudness = Self.loudness(of: buffer)
            DispatchQueue.main.async { level(loudness) }
            let ratio = format.sampleRate / micFormat.sampleRate
            let capacity = AVAudioFrameCount(Double(buffer.frameLength) * ratio) + 1
            guard let converted = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: capacity) else { return }
            var consumed = false
            var error: NSError?
            converter.convert(to: converted, error: &error) { _, status in
                if consumed {
                    status.pointee = .noDataNow
                    return nil
                }
                consumed = true
                status.pointee = .haveData
                return buffer
            }
            if error == nil, converted.frameLength > 0 {
                input.yield(AnalyzerInput(buffer: converted))
            }
        }
        engine.prepare()
        try engine.start()
    }

    /// Root-mean-square of the first channel, scaled so speech fills most of 0...1.
    private static func loudness(of buffer: AVAudioPCMBuffer) -> Float {
        guard let samples = buffer.floatChannelData?[0], buffer.frameLength > 0 else { return 0 }
        let count = Int(buffer.frameLength)
        var sum: Float = 0
        for index in 0..<count { sum += samples[index] * samples[index] }
        return min(1, (sum / Float(count)).squareRoot() * 8)
    }

    /// Stops the microphone and returns everything said.
    func finish() async throws -> String {
        closeMicrophone()
        try await analyzer.finalizeAndFinishThroughEndOfInput()
        return try await text.value
    }

    func cancel() async {
        closeMicrophone()
        await analyzer.cancelAndFinishNow()
        text.cancel()
    }

    private func closeMicrophone() {
        engine.stop()
        engine.inputNode.removeTap(onBus: 0)
        input.finish()
    }
}

/// `Groot --transcribe <file> [locale]`: checks recognition without a microphone.
func transcribe(file: String, locale: Locale) async throws -> String {
    let (module, text) = try await recognizer(for: locale)
    try await installAssets(for: module)
    let analyzer = SpeechAnalyzer(modules: [module])
    if let end = try await analyzer.analyzeSequence(from: AVAudioFile(forReading: URL(fileURLWithPath: file))) {
        try await analyzer.finalizeAndFinish(through: end)
    } else {
        await analyzer.cancelAndFinishNow()
    }
    return try await text.value
}
