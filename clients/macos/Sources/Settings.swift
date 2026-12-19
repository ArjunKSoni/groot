// The CLI owns choices, validation, defaults and the .env file.
// Secret values travel only on stdin and are never read back.
import SwiftUI

private struct Catalog: Decodable {
    let service_here: Bool
    let settings: [Setting]
}

private struct Setting: Identifiable, Decodable {
    let name, group, help, scope, kind: String
    let value: JSONValue
    let choices: [String]
    let in_env_file, from_environment: Bool
    let `default`: JSONValue?

    var id: String { name }
    var title: String { name.replacingOccurrences(of: "_", with: " ").capitalized }
    var initial: String { kind == "secret" ? "" : value.text }
}

@MainActor
private final class Preferences: ObservableObject {
    @Published var catalog: Catalog?
    @Published var busy = false
    @Published var message = ""
    @Published var failed = false
    @Published var revision = 0
    let apply: (String, String) async -> Void

    init(apply: @escaping (String, String) async -> Void) { self.apply = apply }

    func reload() async {
        let output = await Groot.run(["settings", "--json"])
        guard output.status == 0,
              let result = try? JSONDecoder().decode(Catalog.self, from: Data(output.stdout.utf8))
        else {
            failed = true
            message = "Unable to load settings. \(output.error)"
            return
        }
        catalog = result
        revision += 1
    }

    func save(_ entry: Setting, _ value: String?) {
        busy = true
        failed = false
        message = "Saving \(entry.title)…"
        Task {
            defer { busy = false }
            let output = await Groot.run(
                ["settings", value == nil ? "unset" : "set", entry.name], input: value)
            guard output.status == 0 else {
                failed = true
                message = output.error
                return
            }
            await apply(entry.scope, entry.name)
            message = "\(entry.title) saved."
            await reload()
        }
    }
}

private struct SettingRow: View {
    let entry: Setting
    @ObservedObject var preferences: Preferences
    @State private var draft: String

    init(entry: Setting, preferences: Preferences) {
        self.entry = entry
        self.preferences = preferences
        _draft = State(initialValue: entry.initial)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(entry.title).font(Typeface.title)
            Text(entry.help).font(Typeface.detail).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            HStack {
                switch entry.kind {
                case "bool":
                    Toggle(entry.title, isOn: Binding(
                        get: { draft == "true" }, set: { draft = String($0) }
                    )).labelsHidden().toggleStyle(.switch)
                case "choice":
                    Picker(entry.title, selection: $draft) {
                        ForEach(entry.choices, id: \.self) { value in Text(value).tag(value) }
                    }.labelsHidden().frame(maxWidth: 240)
                case "secret":
                    SecureField(entry.value.text == "true" ? "Set · Enter to replace" : "Not set", text: $draft)
                default:
                    TextField(entry.title, text: $draft)
                }
                Spacer(minLength: 6)
                if entry.in_env_file, entry.default != nil {
                    Button("Reset") { preferences.save(entry, nil) }
                        .buttonStyle(.secondary)
                        .help(entry.kind == "secret" ? "Clear the saved value" : "Restore \(entry.default?.text ?? "")")
                }
                Button("Save") { preferences.save(entry, draft) }
                    .buttonStyle(.primary)
                    .disabled(draft == entry.initial)
            }
            .disabled(entry.from_environment)
            if entry.from_environment {
                Text("Set in the environment").font(Typeface.detail).foregroundStyle(.secondary)
            }
        }.padding(.vertical, 8)
    }
}

private struct SettingsView: View {
    @ObservedObject var preferences: Preferences
    @ObservedObject var servers: MCPModel
    @State private var group: String? = "General"
    private static let serversGroup = "MCP Servers"

    var body: some View {
        VStack(spacing: 0) {
            if let catalog = preferences.catalog {
                let groups = catalog.settings.map(\.group).reduce(into: [String]()) {
                    if !$0.contains($1) { $0.append($1) }
                } + [Self.serversGroup]
                HStack(spacing: 0) {
                    List(groups, id: \.self, selection: $group) { title in
                        Text(title).font(Typeface.body).tag(title)
                    }.listStyle(.sidebar).frame(width: 155)
                    Divider()
                    ScrollView {
                        if group == Self.serversGroup {
                            MCPPane(model: servers).padding(22)
                                .disabled(!catalog.service_here)
                        } else {
                        VStack(alignment: .leading, spacing: 12) {
                            Text(group ?? "Settings").font(Typeface.field)
                            if !catalog.service_here {
                                Text("The service runs elsewhere. Edit service settings on its host.")
                                    .font(Typeface.detail).foregroundStyle(.secondary)
                            }
                            ForEach(catalog.settings.filter { $0.group == group }) { entry in
                                SettingRow(entry: entry, preferences: preferences)
                                    .disabled(!catalog.service_here && entry.scope == "service")
                                Divider()
                            }
                        }.padding(22).id(preferences.revision)
                        }
                    }.id(group)
                }.disabled(preferences.busy)
            } else if preferences.failed {
                Button("Reload") { Task { await preferences.reload() } }.padding()
            } else {
                ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
            }
            Divider()
            HStack {
                if preferences.busy { ProgressView().controlSize(.small) }
                Text(preferences.message.isEmpty ? "Changes restart the affected local services." : preferences.message)
                    .font(Typeface.detail).foregroundStyle(preferences.failed ? Palette.problem : Color.secondary)
                Spacer()
            }.padding(12)
        }.tint(Palette.accent).frame(minWidth: 680, minHeight: 460)
    }
}

@MainActor
final class SettingsWindow {
    private let window: NSWindow
    private let preferences: Preferences
    private let servers: MCPModel

    init(apply: @escaping (String, String) async -> Void) {
        preferences = Preferences(apply: apply)
        // A server change is a service change: the same restart as a service setting.
        servers = MCPModel { await apply("service", "mcp_servers") }
        window = NSWindow(contentViewController: NSHostingController(
            rootView: SettingsView(preferences: preferences, servers: servers)))
        window.title = "Groot Settings"
        window.setContentSize(NSSize(width: 760, height: 580))
        window.isReleasedWhenClosed = false
        window.center()
    }

    func show() {
        if !window.isVisible && !preferences.busy {
            preferences.message = ""
            preferences.failed = false
            Task { await preferences.reload() }
        }
        NSApp.activate(ignoringOtherApps: true)
        window.makeKeyAndOrderFront(nil)
    }
}
