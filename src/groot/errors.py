"""Exception hierarchy. Every error Groot raises on purpose derives from GrootError."""


class GrootError(Exception):
    """Base class for expected, reportable failures."""


class ConfigError(GrootError):
    """Settings or the server registry are invalid."""


class LLMError(GrootError):
    """The model provider failed. Adapters translate vendor errors into this."""


class ToolError(GrootError):
    """A capability server could not be reached or returned an unusable result."""


class AuthError(GrootError):
    """A credential is missing, expired or rejected."""


class NotifyError(GrootError):
    """A notification could not be delivered."""


class ChatError(GrootError):
    """The chat app could not be reached, or refused a message."""


class VoiceError(GrootError):
    """Speech could not be recorded, recognised or spoken."""


class DeviceError(GrootError):
    """Another of the user's devices could not be reached, or something about them can't be done."""


class DeviceUnreachable(DeviceError):
    """It is off, asleep or out of reach."""


class DeviceUnknown(DeviceError):
    """It doesn't list this device: it may not have heard of it yet."""


class DeviceRemoved(DeviceError):
    """The user took this device off the list over there."""


class DeviceCopied(DeviceError):
    """This device goes by the id of another one: its data folder was copied from there."""


class SyncError(GrootError):
    """What another device sent of the shared data can't be used here."""
