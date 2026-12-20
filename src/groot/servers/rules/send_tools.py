"""Sending mail from the assistant account.

A write that reaches other people and can't be taken back: the registry marks
it irreversible_write, so every message is a proposal, shown in full, that runs
only once you confirm it.
"""

from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from groot.domain.mail import MailSender
from groot.servers.rules.addresses import addresses

MAX_RECIPIENTS = 20
SUBJECT_LIMIT = 200
BODY_LIMIT = 20_000


def register_send_tools(server: MCPServer, sender: MailSender) -> None:
    @server.tool()
    async def send_email(
        to: list[str], subject: str, body: str, cc: list[str] | None = None
    ) -> dict[str, Any]:
        """Send a plain-text email from the assistant's address. Needs the user's confirmation.

        Write the whole message the user asked for: it is shown to them and
        sent exactly as written. `to` and `cc` are plain addresses.
        """
        recipients = addresses(to, MAX_RECIPIENTS)
        copied = addresses(cc or [], MAX_RECIPIENTS)
        if not recipients:
            raise ToolError("at least one recipient is needed in to")
        if len(recipients) + len(copied) > MAX_RECIPIENTS:
            raise ToolError(f"at most {MAX_RECIPIENTS} recipients")
        if not subject.strip() or len(subject) > SUBJECT_LIMIT:
            raise ToolError(f"subject must be 1 to {SUBJECT_LIMIT} characters")
        if not body.strip() or len(body) > BODY_LIMIT:
            raise ToolError(f"body must be 1 to {BODY_LIMIT} characters")
        await sender.send(recipients, copied, subject.strip(), body)
        return {"sent": {"to": recipients, "cc": copied, "subject": subject.strip()}}
