"""The app around Groot on an Android phone: the only code that calls into it. What it
offers is in `Phone.kt` (clients/android)."""

import webbrowser
from pathlib import Path
from typing import Any


def _phone() -> Any:
    from java import jclass

    return jclass("dev.groot.android.Phone")


def phone() -> tuple[str, str]:
    """What the user calls it, and its version of Android."""
    app = _phone()
    return str(app.name()), str(app.system())


def notify(title: str, body: str) -> None:
    _phone().notify(title, body)


def lend_network(library: Path) -> None:
    """Lets iroh's library, already loaded from there, ask Android which networks and name
    servers there are: an app has to hand it the means."""
    _phone().lendNetwork(str(library))


class PhoneBrowser(webbrowser.BaseBrowser):
    """The phone's own browser, for every sign-in that opens one."""

    def open(self, url: str, new: int = 0, autoraise: bool = True) -> bool:
        return bool(_phone().browse(url))
