// Voice ID enrollment runs in the local CLI. Only prompts and status reach the pane.
import SwiftUI

struct VoiceIDStatus: Decodable {
    struct Input: Decodable, Identifiable {
        let id, name, mode, date: String
        /// The device it was learned on. Empty: this Mac.
        let device: String
        /// It sounds like somebody else than what is known here, so it doesn't count.
        let apart: Bool
    }
    let enabled, learned: Bool
    let current, mode, error: String
    let inputs: [Input]
    /// What to know before the voice is forgotten.
    let forgetting: String

    /// "In use · Learned 2026-12-28", "Learned 2026-12-28 on Pi · Sounds like somebody else".
    func detail(_ mic: Input) -> String {
        let inUse = learned && mic.device.isEmpty && mic.name == current && mic.mode == mode
        let place = mic.device.isEmpty ? "" : " on \(mic.device)"
        return (inUse ? "In use · " : "") + "Learned \(mic.date)\(place)"
            + (mic.apart ? " · Sounds like somebody else, so it isn’t used here" : "")
    }

    static func selfTest() -> Bool {
        let sample = """
            {"enabled": true, "learned": true, "current": "Built-in", "mode": "apple", "error": "", "forgetting": "It turns off.",
            "inputs": [{"id": "a", "name": "Built-in", "mode": "apple", "date": "2026-12-28", "device": "", "apart": false},
            {"id": "b", "name": "Built-in", "mode": "apple", "date": "2026-12-28", "device": "Pi", "apart": true}]}
            """
        let status = try? JSONDecoder().decode(VoiceIDStatus.self, from: Data(sample.utf8))
        let details = status.map { status in status.inputs.map(status.detail) } ?? []
        let checks = [
            ("a microphone here is in use", details.first == "In use · Learned 2026-12-28"),
            ("one learned elsewhere says where, and is never in use", details.last?.hasPrefix("Learned 2026-12-28 on Pi · Sounds") == true),
        ]
        for (name, ok) in checks { print("\(ok ? "ok  " : "FAIL") voice id: \(name)") }
        return checks.allSatisfy { $0.1 }
    }
}

struct VoiceIDPane: View {
    @State private var status: VoiceIDStatus?
    @State private var running: Process?
    @State private var busy = false
    @State private var cancelled = false
    @State private var message = ""
    @State private var forget = false

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            if let status {
                HStack {
                    Label("Answer only my voice", systemImage: "waveform.badge.person.crop")
                    Spacer()
                    if status.inputs.isEmpty {
                        Button("Set up") { run("learn") }.buttonStyle(.primary)
                    } else {
                        Toggle("Voice ID", isOn: Binding(get: { status.enabled }, set: {
                            run($0 ? "on" : "off")
                        })).labelsHidden().toggleStyle(.switch)
                    }
                }
                .disabled(busy)
                Text("In conversation mode, anyone can stop Groot. Confirm steps by clicking. Five sentences teach Groot your voice. No recordings are kept.")
                    .font(Typeface.detail).foregroundStyle(.secondary)
                if !status.error.isEmpty {
                    Text(status.error).foregroundStyle(.orange)
                }
                if !status.learned {
                    input(status.current, status.mode, "In use · Not learned") {
                        if !status.inputs.isEmpty {
                            Button("Learn") { run("learn") }.buttonStyle(.secondary)
                        }
                    }
                }
                ForEach(status.inputs) { mic in
                    input(mic.name, mic.mode, status.detail(mic)) {
                        if status.inputs.count > 1 {
                            Button("Remove") { run("remove", mic.id) }.buttonStyle(.secondary)
                        }
                    }
                }
                if !busy && (!status.inputs.isEmpty || !status.error.isEmpty) {
                    HStack {
                        if !status.inputs.isEmpty {
                            Button("Try it") { run("test") }.buttonStyle(.secondary)
                            if status.learned { Button("Learn again") { run("learn") }.buttonStyle(.secondary) }
                        }
                        Spacer()
                        Button("Forget my voice", role: .destructive) { forget = true }
                    }
                }
            }
            if busy || !message.isEmpty {
                HStack {
                    if busy { ProgressView().controlSize(.small) }
                    Text(message).fixedSize(horizontal: false, vertical: true)
                    Spacer()
                    if busy { Button("Cancel") { cancel() }.buttonStyle(.secondary) }
                }
            }
        }
        .padding(14)
        .task { await refresh() }
        .onDisappear { cancel() }
        .alert("Forget your voice?", isPresented: $forget) {
            Button("Forget", role: .destructive) { run("forget") }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text(status?.forgetting ?? "")
        }
    }

    private func input<Actions: View>(_ name: String, _ mode: String, _ detail: String,
                                      @ViewBuilder actions: () -> Actions) -> some View {
        HStack {
            VStack(alignment: .leading, spacing: 3) {
                Text(name)
                Text("\(mode == "apple" ? "Apple" : "PortAudio") · \(detail)")
                    .font(Typeface.detail).foregroundStyle(.secondary)
            }
            Spacer()
            actions()
        }.disabled(busy)
    }

    private func refresh() async {
        let result = await Groot.run(["voice-id", "status", "--json"])
        guard result.status == 0, let info = try? JSONDecoder().decode(
            VoiceIDStatus.self, from: Data(result.stdout.utf8))
        else { message = result.error; return }
        status = info
    }

    private func cancel() {
        guard busy else { return }
        cancelled = true
        if let running, running.isRunning { running.terminate() }
    }

    private func run(_ action: String, _ id: String? = nil) {
        guard !busy else { return }
        busy = true
        cancelled = false
        message = action == "learn" ? "Getting ready to listen…" : "Working…"
        Task {
            let args = ["voice-id", action] + (id.map { [$0] } ?? []) + ["--yes"]
            let result = await Groot.run(args, progress: { line in
                if !cancelled { message = line.trimmingCharacters(in: .whitespacesAndNewlines) }
            }, started: { child in
                running = child
                if cancelled && child.isRunning { child.terminate() }
            })
            running = nil
            message = cancelled ? "Cancelled." : result.status == 0
                ? String(result.stdout.split(separator: "\n").last ?? "") : result.error
            await refresh()
            busy = false
        }
    }
}
