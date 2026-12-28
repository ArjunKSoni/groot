"""Android notifications through the native app notification manager."""

from java import jclass

from groot.notify.base import Notifier


class AndroidNotifier(Notifier):
    name = "android"

    async def _deliver(self, title: str, body: str) -> None:
        jclass("dev.groot.android.PhoneNotifications").show(title, body)
