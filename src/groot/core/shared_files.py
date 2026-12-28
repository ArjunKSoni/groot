"""The files that are the same on all of the user's devices, and how each is taken apart."""

from collections.abc import Sequence
from pathlib import Path

from groot.config import Settings
from groot.llm import chatgpt_auth
from groot.memory.shared import ProfileFile
from groot.shared_settings import SettingsFile
from groot.storage.shared import Folder, JsonFile, SharedFile, WholeFile
from groot.tools import oauth
from groot.tools.shared import ServersFile
from groot.voice.speaker.file import VoiceprintFile

SETTING, SERVER, PROFILE = SettingsFile.kind, ServersFile.kind, ProfileFile.kind
VOICEPRINT = VoiceprintFile.kind
CHATGPT, GOOGLE, GOOGLE_FILES, SERVER_SIGN_IN = "chatgpt", "google", "google files", "mcp sign-in"
# Sign-ins that change with each renewal, which ends the one before: of two devices that go their
# own ways only one can keep them.
RENEWED = (CHATGPT, SERVER_SIGN_IN)
# Google's access can be had by each device for itself, with the one sign-in.
ACCESS = ("access_token", "expires_at")
# How the names of the files with a sign-in to a server end.
TOKENS = ".json"


def renewed_as(kind: str, key: str) -> str | None:
    """The name a sign-in is renewed by (core/signins.py), if it changes with each renewal,
    so that only one device may do it."""
    if kind == CHATGPT:
        return chatgpt_auth.SIGN_IN
    return oauth.renewed_as(key.removesuffix(TOKENS)) if kind == SERVER_SIGN_IN else None


def shared_files(settings: Settings, env: Path) -> Sequence[SharedFile]:
    return [
        ProfileFile(settings.profile_path),
        WholeFile("rulebook", settings.rulebook_path, keeps=True, stays=True),
        SettingsFile(settings.shared_settings_path, env),
        ServersFile(settings.added_servers_path),
        JsonFile(CHATGPT, settings.chatgpt_auth_path, own=("host_id",)),
        JsonFile(GOOGLE, settings.google_token_path, passing=ACCESS),
        JsonFile(GOOGLE_FILES, settings.google_files_token_path, passing=ACCESS),
        Folder(SERVER_SIGN_IN, settings.mcp_auth_dir, TOKENS),
        VoiceprintFile(settings.voice_id_path),
        # Which messages were answered: another device goes on from there.
        WholeFile("discord-seen", settings.discord_seen_path, stays=True),
    ]
