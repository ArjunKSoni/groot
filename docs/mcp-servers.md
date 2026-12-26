# MCP servers

Everything Groot can do comes from MCP servers in one registry. Groot's own
(rules, memory, reminders, to-dos, desk, computer) ship in
`config/servers.toml`. Anything else, such as Jira, Slack, GitHub or Outlook,
is an existing MCP server you add, with no code: it goes in
`~/.groot/servers.toml`, with the same schema.

Google Calendar and Gmail are in the list too, as `google_calendar` and
`gmail`. They are Google's own MCP servers, but only the rules server talks to
them (`behind = "rules"`) and passes on what your rules allow: no mail bodies,
event descriptions, links or attachments ever reach the model. Their row has
**Sign in with Google** instead of **Test**. Turn `gmail` off to stop reading
mail; `google_calendar` stays on.

## Add one

**In the helper:** Settings… → **MCP Servers** → **Add Server**.

1. Pick a preset (**Jira and Confluence**, **Slack**, **GitHub**) or **Custom**.
2. A preset fills in the command or web address. Add your tokens. Read the
   project it links to first: a preset runs third-party code with your token.
3. **Save**. The helper restarts the service.
4. **Test** starts the server and lists its tools. Every tool says **Asks me
   first (can't undo)**. For each tool that only reads (search, get, list),
   choose **Runs at once (only reads)**. "says read-only" is the server's own
   claim: a hint, not a guarantee.

**From the command line:**

```sh
groot mcp add jira --env JIRA_URL=https://acme.atlassian.net --env JIRA_USERNAME=you@acme.com \
  --env JIRA_API_TOKEN -- uvx mcp-atlassian      # asks for the token without echo
groot mcp add github --url https://api.githubcopilot.com/mcp/ --header Authorization
groot mcp tools jira                            # start it, list tools and levels
groot mcp level jira jira_search read           # runs at once from now on
groot mcp off computer                          # any server, Groot's own too
groot mcp list
```

Restart `groot serve` after a change from the command line.

## What a server you add can and can't do

| | Groot's own servers | Servers you add |
| --- | --- | --- |
| Reached by | `python -m groot.servers.<name>` | a command, or an https address (http only to this machine) |
| Levels | any, set in `config/servers.toml` | `read`, `reversible_write`, `irreversible_write` only |
| A tool you haven't marked | n/a | `irreversible_write`: a proposal, shown in full, run only after you confirm |
| Results | per server | always other people's text: a change to memory or to-dos you didn't ask for is then shown to you first |
| Environment | `GROOT_*` settings | only the values you gave it, run from your home folder |
| If it fails to start | the service doesn't start | skipped and logged; everything else works |
| Remove | turn off only | remove or turn off |

Long results are cut at 20,000 characters and tool descriptions at 1,000, so
one chatty server can't crowd out the rest.

Once the servers you added have more than about ten tools, the model sees one
line for each and calls them from code it writes, which runs in a sandbox. Code
gets long results whole and returns only what answers the question. The levels
you chose hold there too: a tool that asks first still asks. See
[code-mode.md](code-mode.md).

## Your file

`~/.groot/servers.toml` (owner-only) is written by Groot, but it's plain TOML:

```toml
disabled = ["computer"]

[servers.jira]
command = "uvx"
args = ["mcp-atlassian"]
env = { "JIRA_URL" = "https://acme.atlassian.net", "JIRA_USERNAME" = "you@acme.com", "JIRA_API_TOKEN" = "…" }
permission = "irreversible_write"
tool_permissions = { "jira_search" = "read", "jira_get_issue" = "read" }
```

## Add a preset

Add an entry to `config/mcp_presets.toml` (title, about, docs, command and
args or url, and the env or header names with hints). It appears under
**Add Server** at once.

## Not yet

Servers that sign in through the browser (OAuth), such as some hosted
Microsoft and Atlassian servers, aren't supported yet. Use one that takes a
token.
