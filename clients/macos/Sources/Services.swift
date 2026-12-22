// Background services: the Groot service and OCP.

import Foundation

/// Keeps one background program running while the helper runs.
@MainActor
final class Supervised {
    enum State: Equatable { case starting, running, failed(String) }

    let name: String
    private let health: URL
    private let command: [String]
    private let log: URL
    private var process: Process?
    private var startedAt = Date.distantPast
    private var quickExits = 0
    private var stopping = false
    private(set) var state = State.starting
    private static let quickExit: TimeInterval = 15
    private static let giveUpAfter = 3

    init(name: String, health: URL, command: [String], log: URL) {
        self.name = name
        self.health = health
        self.command = command
        self.log = log
    }

    /// Starts it unless something already answers its health check.
    func ensureRunning() async {
        if await isHealthy() {
            state = .running
            HelperLog.info("\(name) already running")
            return
        }
        start()
    }

    func stop() {
        stopping = true
        process?.terminate()
    }

    func stopAndWait() async {
        stop()
        for _ in 0..<60 where process?.isRunning == true {
            try? await Task.sleep(for: .milliseconds(100))
        }
    }

    private func start() {
        state = .starting
        let process = Process()
        process.executableURL = URL(fileURLWithPath: command[0])
        process.arguments = Array(command.dropFirst())
        process.currentDirectoryURL = URL(fileURLWithPath: Groot.repo)
        var environment = ProcessInfo.processInfo.environment
        environment["PATH"] = Groot.toolPath
        process.environment = environment
        process.standardInput = FileHandle.nullDevice
        if let output = LogFiles.appending(to: log) {
            process.standardOutput = output
            process.standardError = output
        }
        process.terminationHandler = { [weak self] _ in
            Task { @MainActor in self?.exited() }
        }
        do {
            try process.run()
        } catch {
            state = .failed("could not start: \(error.localizedDescription)")
            HelperLog.error("\(name) could not start: \(error.localizedDescription)")
            return
        }
        HelperLog.info("\(name) started (pid \(process.processIdentifier))")
        self.process = process
        startedAt = Date()
        Task {
            for _ in 0..<40 where self.process === process {
                if await isHealthy() {
                    state = .running
                    HelperLog.info("\(name) is answering")
                    return
                }
                try? await Task.sleep(for: .milliseconds(500))
            }
        }
    }

    private func exited() {
        let status = process?.terminationStatus ?? 0
        process = nil
        guard !stopping else {
            HelperLog.info("\(name) stopped")
            return
        }
        HelperLog.warning("\(name) exited with status \(status)")
        quickExits = Date().timeIntervalSince(startedAt) < Self.quickExit ? quickExits + 1 : 0
        if quickExits >= Self.giveUpAfter {
            state = .failed("keeps stopping; see \(log.path)")
            HelperLog.error("\(name) keeps stopping: gave up after \(quickExits) quick exits")
            return
        }
        state = .starting
        Task {
            try? await Task.sleep(for: .seconds(3))
            if !stopping { start() }
        }
    }

    private func isHealthy() async -> Bool {
        var request = URLRequest(url: health)
        request.timeoutInterval = 1
        guard let (_, response) = try? await URLSession.shared.data(for: request) else { return false }
        return (response as? HTTPURLResponse)?.statusCode == 200
    }

    var statusLine: String {
        switch state {
        case .starting: "\(name): starting…"
        case .running: "\(name): running"
        case .failed(let reason): "\(name): \(reason)"
        }
    }
}
