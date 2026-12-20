"""Checking the email addresses the model wants to invite or write to."""

from mcp.server.mcpserver.exceptions import ToolError

from groot.domain.text import is_email


def addresses(values: list[str], limit: int) -> list[str]:
    """The addresses, trimmed; refused if any is not a plain address or there are too many."""
    clean = [value.strip() for value in values if value.strip()]
    bad = [value for value in clean if not is_email(value)]
    if bad:
        raise ToolError(f"not an email address: {', '.join(bad)}")
    if len(clean) > limit:
        raise ToolError(f"at most {limit} addresses")
    return clean
