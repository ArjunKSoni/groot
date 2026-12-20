// The to-do list (⌥⇧T), a mode of the Groot panel: open to-dos, each with a
// circle to tick it off. A ticked to-do waits a few seconds, struck through,
// so Undo can take it back. It reads and changes the list only through
// `groot todos` and `groot todo-done`.

import SwiftUI

struct Todo: Decodable, Identifiable {
    let id: String
    let text: String
    let due: String?
    let overdue: Bool

    /// The due time as the list shows it: "Today, 18:00", "Fri 18 Dec, 18:00",
    /// with the year only when it isn't this one.
    var when: String? {
        guard let due else { return nil }
        let reader = DateFormatter()
        reader.locale = Locale(identifier: "en_US_POSIX")
        reader.dateFormat = "EEE dd MMM yyyy HH:mm"
        guard let date = reader.date(from: due) else { return due }
        let calendar = Calendar.current
        let writer = DateFormatter()
        writer.dateFormat = "HH:mm"
        let time = writer.string(from: date)
        if calendar.isDateInToday(date) { return "Today, \(time)" }
        if calendar.isDateInYesterday(date) { return "Yesterday, \(time)" }
        if calendar.isDateInTomorrow(date) { return "Tomorrow, \(time)" }
        writer.dateFormat = calendar.isDate(date, equalTo: .now, toGranularity: .year) ? "EEE d MMM, HH:mm" : "EEE d MMM yyyy, HH:mm"
        return writer.string(from: date)
    }
}

@MainActor
final class TodoModel: ObservableObject {
    @Published var todos: [Todo] = []
    @Published var problem: String?
    /// Nothing has loaded yet.
    @Published var loading = true

    func refresh() async {
        let output = await Groot.run(["todos", "--json"])
        loading = false
        guard output.status == 0, let data = output.stdout.data(using: .utf8),
            let todos = try? JSONDecoder().decode([Todo].self, from: data)
        else {
            problem = "Couldn't load your list. \(output.error)"
            return
        }
        problem = nil
        self.todos = todos
    }

    /// Ticked, waiting out the seconds Undo has before it is marked done.
    @Published var ticked: Set<String> = []
    private var waiting: [String: Task<Void, Never>] = [:]
    private static let undoSeconds = 4.0

    /// What is still to do: the header's count.
    var open: Int { todos.count { !ticked.contains($0.id) } }

    func done(_ todo: Todo) {
        ticked.insert(todo.id)
        waiting[todo.id] = Task { [weak self] in
            try? await Task.sleep(for: .seconds(Self.undoSeconds))
            guard !Task.isCancelled else { return }
            await self?.markDone(todo)
        }
    }

    func undo(_ todo: Todo) {
        waiting.removeValue(forKey: todo.id)?.cancel()
        ticked.remove(todo.id)
    }

    private func markDone(_ todo: Todo) async {
        waiting[todo.id] = nil
        todos.removeAll { $0.id == todo.id }
        ticked.remove(todo.id)
        let output = await Groot.run(["todo-done", todo.id])
        if output.status != 0 { problem = output.error }
        await refresh()
    }
}

/// The panel's title while the list shows: "To-dos · 3".
struct TodoTitle: View {
    @ObservedObject var model: TodoModel

    var body: some View {
        Text(model.open == 0 ? "To-dos" : "To-dos · \(model.open)")
    }
}

struct TodoList: View {
    @ObservedObject var model: TodoModel

    var body: some View {
        if let problem = model.problem {
            ProblemLine(message: problem)
        } else if model.loading {
            ProgressView().controlSize(.small)
        } else if model.todos.isEmpty {
            Text("Nothing on your list. Tell Groot what you'll do, and it goes here.")
                .font(Typeface.body)
                .foregroundStyle(.secondary)
        } else {
            FittedScroll {
                VStack(alignment: .leading, spacing: 2) {
                    ForEach(model.todos) { todo in
                        TodoRow(
                            todo: todo, ticked: model.ticked.contains(todo.id),
                            done: { model.done(todo) }, undo: { model.undo(todo) })
                    }
                }
            }
        }
    }
}

private struct TodoRow: View {
    let todo: Todo
    let ticked: Bool
    let done: () -> Void
    let undo: () -> Void
    @State private var hovering = false

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 10) {
            Button(action: ticked ? undo : done) {
                Image(systemName: ticked ? "checkmark.circle.fill" : hovering ? "checkmark.circle" : "circle")
                    .font(.system(size: 15))
                    .foregroundStyle(ticked || hovering ? Palette.accent : Color.secondary)
            }
            .buttonStyle(.plain)
            .help(ticked ? "Not done after all" : "Mark done")
            Text(todo.text)
                .font(Typeface.body)
                .strikethrough(ticked)
                .foregroundStyle(ticked ? Color.secondary : Color.primary)
                .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 12)
            if ticked {
                Button("Undo", action: undo)
                    .buttonStyle(.plain)
                    .font(Typeface.button)
                    .foregroundStyle(Palette.accent)
            } else if let when = todo.when {
                HStack(spacing: 4) {
                    if todo.overdue { Image(systemName: "exclamationmark.circle.fill") }
                    Text(when)
                }
                .font(Typeface.detail)
                .foregroundStyle(todo.overdue ? Palette.problem : Color.secondary)
                .help(todo.overdue ? "Overdue" : "Due")
            }
        }
        .padding(.vertical, 6)
        .padding(.horizontal, 8)
        .background(
            RoundedRectangle(cornerRadius: Metrics.fieldRadius, style: .continuous).fill(hovering ? Palette.wash : Color.clear)
        )
        .onHover { hovering = $0 }
    }
}
