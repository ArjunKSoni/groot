"""Android notifications, shown by the app Groot runs in."""

from groot.integrations.android import notify
from groot.notify.base import Notifier


class AndroidNotifier(Notifier):
    name = "android"

    async def _deliver(self, title: str, body: str) -> None:
        notify(title, body)
