// The to-do list (⌥⇧T), a mode of the Groot panel: open to-dos, each with a
// circle to tick it off. It reads and changes the list only through
// `groot todos` and `groot todo-done`.

import SwiftUI

struct Todo: Decodable, Identifiable {
    let id: String
    let text: String
    let due: String?
    let overdue: Bool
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

    func done(_ todo: Todo) {
        todos.removeAll { $0.id == todo.id }
        Task {
            let output = await Groot.run(["todo-done", todo.id])
            if output.status != 0 { problem = output.error }
            await refresh()
        }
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
                        TodoRow(todo: todo) { model.done(todo) }
                    }
                }
            }
        }
    }
}

private struct TodoRow: View {
    let todo: Todo
    let done: () -> Void
    @State private var hovering = false

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 10) {
            Button(action: done) {
                Image(systemName: hovering ? "checkmark.circle" : "circle")
                    .font(.system(size: 15))
                    .foregroundStyle(hovering ? Palette.accent : Color.secondary)
            }
            .buttonStyle(.plain)
            .help("Mark done")
            Text(todo.text)
                .font(Typeface.body)
                .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 12)
            if let due = todo.due {
                Text(todo.overdue ? "Overdue, \(due)" : due)
                    .font(Typeface.detail)
                    .foregroundStyle(todo.overdue ? Palette.problem : Color.secondary)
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
