# Groot on Android

Groot for Android runs the shared Python agent and MCP service inside a Kotlin app. Android 13 or newer on 64-bit ARM is the target. Its data stays in app-private storage, and Android cloud and device-transfer backups are disabled.

## Build a debug APK

Install Python 3.13, `uv`, Rust with the `aarch64-linux-android` target, JDK 17, Android SDK platform 36, and Android NDK 27.1. Set `ANDROID_HOME` and `ANDROID_NDK_HOME` to the installed SDK and NDK. From the repository root run:

```sh
uv sync --frozen
uv run --frozen clients/android/prepare.py
clients/android/gradlew -p clients/android assembleDebug
```

The APK is written to `clients/android/build/outputs/apk/debug/`. The preparation step checks the native Python sources against `uv.lock`, cross-compiles Python's Pydantic, JSON, and crypto extensions for arm64, and packages iroh's Android native library. Release APK signing and Google developer verification are not configured here.

## Current app surfaces

- **Ask** sends typed questions to Groot. Android speech recognition and text-to-speech are available from the microphone button.
- **Today** shows to-dos, upcoming reminders, and pending proposals with their full arguments.
- **Board** shows cards and lets the user keep or remove them.
- **Devices** makes a join code and QR image, accepts a pasted join code, shows connected devices, offers ChatGPT sign-in local to this phone, and has an opt-in foreground connection service.
- Android exact alarms schedule the reminders Groot has synced to this phone. The notification records delivery through Groot's existing reminder server.

The app never elects the phone master or takes work from peers. The computer-control service has an Android accessibility declaration and a guarded local service skeleton. The agent does not yet receive phone-control tools. QR display is implemented, while camera scanning is still a pasted-code flow. Voice ID, controls for model/API-key settings, assistant-role enrollment, background task UI, resting presence, release signing, and emulator CI remain to be built and tested.

## Checks

Python behavior is covered by the repository's pytest, Ruff, and mypy commands. `clients/android` is a normal Android Gradle application with an AndroidX Compose UI. For local app checks use `clients/android/gradlew -p clients/android testDebugUnitTest assembleDebug`.
