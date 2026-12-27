// Voice ID enrollment runs in the local CLI. Only prompts and status reach the pane.
import SwiftUI

private struct VoiceIDStatus: Decodable {
    struct Input: Decodable, Identifiable {
        let id, name, mode, date: String
    }
    let enabled, learned: Bool
    let current, mode, error: String
    let inputs: [Input]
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
                    let active = status.learned && mic.name == status.current && mic.mode == status.mode
                    input(mic.name, mic.mode, (active ? "In use · " : "") + "Learned " + mic.date) {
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
            Text("Voice ID will turn off. Anyone nearby can then use conversation mode.")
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
