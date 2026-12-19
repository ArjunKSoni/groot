// Settings → MCP Servers: every server Groot uses, its own and the ones you add,
// in one list. The CLI (`groot mcp`) owns the registry, validation and secrets:
// this pane only shows what it lists and sends what you type. Secret values
// travel only on stdin and are never read back, only their names.
import SwiftUI

struct MCPServerRow: Decodable, Identifiable {
    let name: String
    let added, enabled, required: Bool
    /// The Groot server that alone talks to this one (Google sits behind rules).
    let behind: String?
    /// Where its token comes from ("google"), and whether that sign-in is done.
    let auth: String?
    let signed_in: Bool?
    let kind, target: String
    let command: String?
    let args: [String]
    let url: String?
    let env, headers: [String]
    let permission: String
    let tool_permissions: [String: String]

    var id: String { name }
}

struct MCPPreset: Decodable, Identifiable {
    let name, title, about, docs: String
    let command: String?
    let args: [String]
    let url: String?
    let env, headers: [String]
    let hints: [String: String]

    var id: String { name }
}

struct MCPTool: Decodable, Identifiable {
    let name, description, level: String
    let says_read_only: Bool

    var id: String { name }
}

struct MCPReport: Decodable {
    let name: String
    let problem: String?
    let tools: [MCPTool]
    let skipped: [String]
}

/// A server being added or edited. Secrets left blank keep what is saved.
struct MCPDraft {
    struct Secret: Identifiable {
        let id = UUID()
        var key: String
        var value = ""
        var hint = ""
        /// Saved before: blank keeps it.
        var saved = false
    }

    var name = ""
    var isURL = false
    var commandLine = ""
    var url = ""
    var secrets: [Secret] = []
    var editing = false
    var docs: String?
    var about: String?

    init() {}

    init(preset: MCPPreset) {
        name = preset.name
        isURL = preset.url != nil
        commandLine = ([preset.command ?? ""] + preset.args).joined(separator: " ")
        url = preset.url ?? ""
        secrets = (preset.env + preset.headers).map { Secret(key: $0, hint: preset.hints[$0] ?? "") }
        docs = preset.docs
        about = preset.about
    }

    init(server: MCPServerRow) {
        name = server.name
        isURL = server.kind == "url"
        commandLine = ([server.command ?? ""] + server.args).joined(separator: " ")
        url = server.url ?? ""
        secrets = (server.env + server.headers).map { Secret(key: $0, saved: true) }
        editing = true
    }

    /// What `groot mcp save` reads: null keeps a saved secret.
    var json: String? {
        let words = commandLine.split(whereSeparator: \.isWhitespace).map(String.init)
        // NSNull becomes JSON null: keep the value already saved under that name.
        var secretsJSON: [String: Any] = [:]
        for secret in secrets where !secret.key.trimmingCharacters(in: .whitespaces).isEmpty {
            let key = secret.key.trimmingCharacters(in: .whitespaces)
            secretsJSON[key] = secret.value.isEmpty && secret.saved ? NSNull() : secret.value
        }
        let body: [String: Any] = [
            "name": name.trimmingCharacters(in: .whitespaces),
            "command": isURL ? NSNull() : (words.first ?? ""),
            "args": isURL ? [] : Array(words.dropFirst()),
            "url": isURL ? url.trimmingCharacters(in: .whitespaces) : NSNull(),
            "env": isURL ? [:] : secretsJSON,
            "headers": isURL ? secretsJSON : [:],
        ]
        guard let data = try? JSONSerialization.data(withJSONObject: body) else { return nil }
        return String(data: data, encoding: .utf8)
    }
}

@MainActor
final class MCPModel: ObservableObject {
    @Published var servers: [MCPServerRow] = []
    @Published var presets: [MCPPreset] = []
    @Published var reports: [String: MCPReport] = [:]
    @Published var testing: String?
    @Published var draft: MCPDraft?
    @Published var busy = false
    @Published var message = ""
    @Published var failed = false
    /// The browser sign-in under way, so it can be cancelled.
    @Published var signingIn: Process?
    /// Restarts the service so a change takes effect.
    let apply: () async -> Void

    init(apply: @escaping () async -> Void) { self.apply = apply }

    func reload() async {
        let list = await Groot.run(["mcp", "list", "--json"])
        let ready = await Groot.run(["mcp", "presets"])
        guard list.status == 0,
              let rows = try? JSONDecoder().decode([MCPServerRow].self, from: Data(list.stdout.utf8))
        else {
            fail("Unable to load MCP servers. \(list.error)")
            return
        }
        servers = rows
        presets = (try? JSONDecoder().decode([MCPPreset].self, from: Data(ready.stdout.utf8))) ?? []
    }

    func turn(_ server: MCPServerRow, on: Bool) {
        change(["mcp", on ? "on" : "off", server.name], done: "\(server.name) turned \(on ? "on" : "off").")
    }

    func remove(_ server: MCPServerRow) {
        reports[server.name] = nil
        change(["mcp", "remove", server.name], done: "\(server.name) removed.")
    }

    func setLevel(_ server: MCPServerRow, tool: String, level: String) {
        change(["mcp", "level", server.name, tool, level], done: "\(tool) set.") { [weak self] in
            await self?.test(server.name)
        }
    }

    func save(_ draft: MCPDraft) {
        guard let json = draft.json else { return fail("The server could not be encoded.") }
        change(["mcp", "save"], input: json, done: "\(draft.name) saved. Test it to choose what runs at once.") {
            [weak self] in self?.draft = nil
        }
    }

    func test(_ name: String) async {
        testing = name
        defer { testing = nil }
        let output = await Groot.run(["mcp", "tools", name, "--json"])
        guard output.status == 0,
              let report = try? JSONDecoder().decode(MCPReport.self, from: Data(output.stdout.utf8))
        else { return fail("Unable to test \(name). \(output.error)") }
        reports[name] = report
    }

    /// Google's own sign-in, in the browser, as `groot google-login`.
    func signInWithGoogle() {
        failed = false
        message = "Finish signing in to the assistant's Google account in your browser…"
        Task {
            let output = await Groot.run(["google-login"], started: { [weak self] in self?.signingIn = $0 })
            let cancelled = signingIn == nil
            signingIn = nil
            if cancelled { return }
            guard output.status == 0 else { return fail("Google sign-in failed. \(output.error)") }
            await apply()
            await reload()
            message = "Signed in to Google."
        }
    }

    func cancelSignIn() {
        let process = signingIn
        signingIn = nil
        process?.terminate()
        message = "Sign-in cancelled."
    }

    private func change(
        _ args: [String], input: String? = nil, done: String, then: (() async -> Void)? = nil
    ) {
        busy = true
        failed = false
        message = "Saving…"
        Task {
            defer { busy = false }
            let output = await Groot.run(args, input: input)
            guard output.status == 0 else { return fail(output.error) }
            await apply()
            await reload()
            message = done
            await then?()
        }
    }

    private func fail(_ text: String) {
        failed = true
        message = text
    }
}

struct MCPPane: View {
    @ObservedObject var model: MCPModel

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("MCP Servers").font(Typeface.field)
                Spacer()
                Menu("Add Server") {
                    ForEach(model.presets) { preset in
                        Button(preset.title) { model.draft = MCPDraft(preset: preset) }
                    }
                    Divider()
                    Button("Custom…") { model.draft = MCPDraft() }
                }.fixedSize()
            }
            Text("Every tool from a server you add asks you first. After Test, choose which only read and may run at once. Results always count as other people's text.")
                .font(Typeface.detail).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            if !model.message.isEmpty {
                Text(model.message).font(Typeface.detail)
                    .foregroundStyle(model.failed ? Palette.problem : Color.secondary)
            }
            ForEach(model.servers) { server in
                MCPServerView(server: server, model: model)
                Divider()
            }
        }
        .disabled(model.busy)
        .task { await model.reload() }
        .sheet(isPresented: Binding(get: { model.draft != nil }, set: { if !$0 { model.draft = nil } })) {
            if let draft = model.draft { MCPEditor(draft: draft, model: model) }
        }
    }
}

private struct MCPServerView: View {
    let server: MCPServerRow
    @ObservedObject var model: MCPModel

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 8) {
                Text(server.name).font(Typeface.title)
                Text(server.added ? "Yours" : "Groot's own").font(Typeface.key)
                    .padding(.horizontal, 6).padding(.vertical, 2)
                    .background(Palette.wash, in: Capsule())
                Spacer()
                Toggle(server.name, isOn: Binding(
                    get: { server.enabled }, set: { model.turn(server, on: $0) }
                )).labelsHidden().toggleStyle(.switch)
                    .disabled(server.required)
                    .help(server.required ? "\(server.behind ?? "Groot") needs it, so it stays on." : "")
            }
            Text(server.target).font(Typeface.detail).foregroundStyle(.secondary).lineLimit(1).truncationMode(.middle)
            if let front = server.behind {
                Text("Only the \(front) server talks to it and passes on what your rules allow. Its tools are never offered to the model.")
                    .font(Typeface.detail).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
            HStack {
                if server.auth == "google" {
                    Text(server.signed_in == true ? "Signed in to Google" : "Not signed in")
                        .font(Typeface.detail)
                        .foregroundStyle(server.signed_in == true ? Color.secondary : Palette.problem)
                    if model.signingIn != nil {
                        Button("Cancel Sign-In") { model.cancelSignIn() }.buttonStyle(.secondary)
                    } else {
                        Button(server.signed_in == true ? "Sign In Again" : "Sign in with Google") {
                            model.signInWithGoogle()
                        }.buttonStyle(.secondary)
                    }
                }
                if server.behind == nil {
                    Button(model.testing == server.name ? "Testing…" : "Test") {
                        Task { await model.test(server.name) }
                    }.buttonStyle(.secondary).disabled(model.testing != nil)
                }
                if server.added {
                    Button("Edit") { model.draft = MCPDraft(server: server) }.buttonStyle(.secondary)
                    Button("Remove") { model.remove(server) }.buttonStyle(.secondary)
                }
            }
            if let report = model.reports[server.name] {
                MCPToolsView(server: server, report: report, model: model)
            }
        }.padding(.vertical, 6)
    }
}

private struct MCPToolsView: View {
    let server: MCPServerRow
    let report: MCPReport
    @ObservedObject var model: MCPModel

    private static let levels = [
        ("read", "Runs at once (only reads)"),
        ("reversible_write", "Asks me first"),
        ("irreversible_write", "Asks me first (can't undo)"),
    ]

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            if let problem = report.problem {
                Text("Didn't start: \(problem)").font(Typeface.detail).foregroundStyle(Palette.problem)
            } else if report.tools.isEmpty {
                Text("It offers no tools.").font(Typeface.detail).foregroundStyle(.secondary)
            }
            ForEach(report.tools) { tool in
                HStack(alignment: .top) {
                    VStack(alignment: .leading, spacing: 2) {
                        HStack(spacing: 6) {
                            Text(tool.name).font(Typeface.body)
                            if tool.says_read_only {
                                Text("says read-only").font(Typeface.key).foregroundStyle(.secondary)
                            }
                        }
                        Text(tool.description).font(Typeface.detail).foregroundStyle(.secondary).lineLimit(2)
                    }
                    Spacer()
                    if server.added {
                        Picker(tool.name, selection: Binding(
                            get: { tool.level },
                            set: { model.setLevel(server, tool: tool.name, level: $0) }
                        )) {
                            ForEach(Self.levels, id: \.0) { Text($0.1).tag($0.0) }
                        }.labelsHidden().frame(width: 210)
                    } else {
                        Text(tool.level).font(Typeface.detail).foregroundStyle(.secondary)
                    }
                }
            }
            if !report.skipped.isEmpty {
                Text("Skipped (names models can't use): \(report.skipped.joined(separator: ", "))")
                    .font(Typeface.detail).foregroundStyle(.secondary)
            }
        }
        .padding(10)
        .background(Palette.wash, in: RoundedRectangle(cornerRadius: 8))
    }
}

private struct MCPEditor: View {
    @State var draft: MCPDraft
    @ObservedObject var model: MCPModel
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(draft.editing ? "Edit \(draft.name)" : "Add an MCP server").font(Typeface.field)
            if let about = draft.about {
                Text(about).font(Typeface.detail).foregroundStyle(.secondary)
            }
            if let docs = draft.docs, let link = URL(string: docs) {
                Link("Read about it before adding: \(docs)", destination: link).font(Typeface.detail)
            }
            TextField("Name (lowercase, like jira)", text: $draft.name).disabled(draft.editing)
            Picker("Runs as", selection: $draft.isURL) {
                Text("A command on this Mac").tag(false)
                Text("A web address").tag(true)
            }.pickerStyle(.segmented)
            if draft.isURL {
                TextField("https://…", text: $draft.url)
            } else {
                TextField("Command, like: npx -y some-mcp-server", text: $draft.commandLine)
            }
            Text(draft.isURL ? "Headers (sent with every request)" : "Environment (tokens and settings)")
                .font(Typeface.title)
            ForEach($draft.secrets) { $secret in
                HStack {
                    TextField("NAME", text: $secret.key).frame(width: 190).disabled(secret.saved)
                    SecureField(secret.saved ? "Saved · type to replace" : secret.hint, text: $secret.value)
                    Button {
                        draft.secrets.removeAll { $0.id == secret.id }
                    } label: { Image(systemName: "minus.circle") }.buttonStyle(.plain)
                }
            }
            Button("Add a value") { draft.secrets.append(.init(key: "")) }.buttonStyle(.secondary)
            Text("Values are kept only in ~/.groot/servers.toml (owner-only) and never shown again.")
                .font(Typeface.detail).foregroundStyle(.secondary)
            if model.failed, !model.message.isEmpty {
                Text(model.message).font(Typeface.detail).foregroundStyle(Palette.problem)
            }
            HStack {
                Spacer()
                Button("Cancel") { dismiss() }.buttonStyle(.secondary)
                Button("Save") { model.save(draft) }.buttonStyle(.primary).disabled(model.busy)
            }
        }
        .padding(22)
        .frame(width: 560)
        .tint(Palette.accent)
    }
}
