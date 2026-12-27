"""The files that are the same on all of the user's devices, and how each is taken apart."""

from collections.abc import Sequence
from pathlib import Path

from groot.config import Settings
from groot.memory.shared import ProfileFile
from groot.shared_settings import SettingsFile
from groot.storage.shared import Folder, JsonFile, SharedFile, WholeFile
from groot.tools.shared import ServersFile

SETTING, SERVER, PROFILE = SettingsFile.kind, ServersFile.kind, ProfileFile.kind
CHATGPT, GOOGLE, GOOGLE_FILES, SERVER_SIGN_IN = "chatgpt", "google", "google files", "mcp sign-in"
# What opens the user's accounts: it stays with the devices that belong together.
SIGN_INS = (CHATGPT, GOOGLE, GOOGLE_FILES, SERVER_SIGN_IN)
# Those that change with each renewal, so that only one device may do it.
RENEWED = (CHATGPT, SERVER_SIGN_IN)
# Google's access can be had by each device for itself, with the one sign-in.
ACCESS = ("access_token", "expires_at")


def shared_files(settings: Settings, env: Path) -> Sequence[SharedFile]:
    return [
        ProfileFile(settings.profile_path),
        WholeFile("rulebook", settings.rulebook_path, keeps=True),
        SettingsFile(settings.shared_settings_path, env),
        ServersFile(settings.added_servers_path),
        JsonFile(CHATGPT, settings.chatgpt_auth_path, own=("host_id",)),
        JsonFile(GOOGLE, settings.google_token_path, passing=ACCESS),
        JsonFile(GOOGLE_FILES, settings.google_files_token_path, passing=ACCESS),
        Folder(SERVER_SIGN_IN, settings.mcp_auth_dir, ".json"),
        # Which messages were answered: another device goes on from there.
        WholeFile("discord-seen", settings.discord_seen_path),
    ]
