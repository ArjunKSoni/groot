// The task list, a mode of the Groot panel: what is queued or running, then the
// latest finished, each with its corrections and progress notes, and the context
// Groot saved for later tasks. It only shows what `groot tasks` lists: a running
// task is changed by talking to it (control.md).

import SwiftUI

struct GrootTask: Decodable, Identifiable {
    struct Note: Decodable {
        let kind, text: String
    }

    /// One part of a long task's plan, and what it turned up.
    struct Part: Decodable {
        let part: Int
        let text, status, found: String

        var symbol: String {
            switch status {
            case "done": "checkmark.circle.fill"
            case "blocked": "exclamationmark.circle"
            default: "circle"
            }
        }

        var standing: String {
            switch status {
            case "done": "Done"
            case "blocked": "Blocked"
            default: "To do"
            }
        }
    }

    let id, title, status, updated: String
    let notes: [Note]
    let plan: [Part]

    var isOpen: Bool { ["queued", "active", "paused"].contains(status) }

    /// Where it stands, in words.
    var standing: String {
        switch status {
        case "queued": "Queued"
        case "active": "Running"
        case "paused": "Paused"
        case "done": "Done"
        case "failed": "Failed"
        case "stopped": "You stopped it"
        case "interrupted": "Unfinished"
        default: status
        }
    }

    var symbol: String {
        switch status {
        case "queued": "clock"
        case "active": "play.circle.fill"
        case "paused": "pause.circle.fill"
        case "done": "checkmark.circle.fill"
        case "stopped": "stop.circle"
        default: "exclamationmark.circle.fill"
        }
    }
}

private struct TaskBoard: Decodable {
    struct Context: Decodable, Identifiable {
        let id, text: String
    }

    let tasks: [GrootTask]
    let context: [Context]
}

@MainActor
final class TaskModel: ObservableObject {
    @Published fileprivate var board: TaskBoard?
    @Published var problem: String?

    func refresh() async {
        let output = await Groot.run(["tasks", "--json"])
        guard output.status == 0,
            let board = try? JSONDecoder().decode(TaskBoard.self, from: Data(output.stdout.utf8))
        else {
            problem = "Couldn't load your tasks. \(output.error)"
            return
        }
        problem = nil
        self.board = board
    }
}

struct TaskList: View {
    @ObservedObject var model: TaskModel

    var body: some View {
        if let problem = model.problem {
            ProblemLine(message: problem)
        } else if let board = model.board {
            if board.tasks.isEmpty && board.context.isEmpty {
                Text("No tasks yet. What you ask Groot to do shows up here.")
                    .font(Typeface.body)
                    .foregroundStyle(.secondary)
            } else {
                FittedScroll {
                    VStack(alignment: .leading, spacing: 12) {
                        ForEach(board.tasks) { TaskRow(task: $0) }
                        if !board.context.isEmpty {
                            Text("Saved for later tasks").font(Typeface.key).foregroundStyle(.secondary)
                            ForEach(board.context) { note in
                                Text(note.text)
                                    .font(Typeface.detail)
                                    .foregroundStyle(.secondary)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                    }
                }
            }
        } else {
            ProgressView().controlSize(.small)
        }
    }
}

private struct TaskRow: View {
    let task: GrootTask

    private var tint: Color {
        if ["failed", "interrupted"].contains(task.status) { return Palette.problem }
        return task.isOpen ? Palette.accent : .secondary
    }

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 10) {
            Image(systemName: task.symbol).font(.system(size: 13)).foregroundStyle(tint)
            VStack(alignment: .leading, spacing: 3) {
                Text(task.title)
                    .font(Typeface.body)
                    .foregroundStyle(task.isOpen ? Color.primary : Color.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                ForEach(task.plan, id: \.part) { PartRow(part: $0) }
                ForEach(task.notes.indices, id: \.self) { index in
                    let note = task.notes[index]
                    Text(note.kind == "correction" ? "You: \(note.text)" : note.text)
                        .font(Typeface.detail)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            Spacer(minLength: 12)
            VStack(alignment: .trailing, spacing: 3) {
                Text(task.standing).font(Typeface.detail).foregroundStyle(tint)
                Text(task.updated).font(Typeface.detail).foregroundStyle(.secondary)
            }
        }
        .accessibilityElement(children: .combine)
    }
}

private struct PartRow: View {
    let part: GrootTask.Part

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 6) {
            Image(systemName: part.symbol)
                .font(Typeface.detail)
                .foregroundStyle(part.status == "blocked" ? Palette.problem : .secondary)
                .accessibilityLabel(part.standing)
            VStack(alignment: .leading, spacing: 1) {
                Text(part.text).font(Typeface.detail)
                if !part.found.isEmpty {
                    Text(part.found).font(Typeface.detail).foregroundStyle(.secondary)
                }
            }
            .fixedSize(horizontal: false, vertical: true)
        }
    }
}
