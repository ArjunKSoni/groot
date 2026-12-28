# Groot on Android

Groot for Android runs the shared Python agent and MCP service inside a Kotlin app. Android 13 or newer on 64-bit ARM is the target. Its data stays in app-private storage, and Android cloud and device-transfer backups are disabled.

## Build a debug APK

Install Python 3.13, Python 3.11, `uv`, Rust with the `aarch64-linux-android` and `armv7-linux-androideabi` targets, JDK 17, Android SDK platform 36, and Android NDK 27.1. Set `ANDROID_HOME` and `ANDROID_NDK_HOME` to the installed SDK and NDK. From the repository root prepare and build the matching ABI:

```sh
uv sync --frozen
uv run --frozen clients/android/prepare.py arm64
clients/android/gradlew -p clients/android assembleArm64Debug

uv run --frozen clients/android/prepare.py armv7
clients/android/gradlew -p clients/android assembleArmv7Debug
```

The arm64 APK is written to `clients/android/build/outputs/apk/arm64/debug/Groot-arm64-debug.apk`. The 32-bit ARM APK is written to `clients/android/build/outputs/apk/armv7/debug/Groot-armv7-debug.apk`. The armv7 flavor uses Chaquopy's Python 3.11 runtime because its 32-bit ABI support ends at Python 3.11; the arm64 flavor keeps Python 3.13. The Python source is kept parseable on Python 3.11. Preparation checks the native Python sources against `uv.lock`, cross-compiles Pydantic, jiter, rpds, CFFI, and cryptography for the selected ABI, and packages the matching iroh Android library. Release APK signing and Google developer verification are not configured here.

## Current app surfaces

- **Ask** sends typed questions to Groot. Android speech recognition and text-to-speech are available from the microphone button.
- **Today** shows to-dos, upcoming reminders, and pending proposals with their full arguments.
- **Board** shows cards and lets the user keep or remove them.
- **Devices** makes a join code and QR image, accepts a pasted join code, shows connected devices, offers ChatGPT sign-in local to this phone, and has an opt-in foreground connection service.
- Android exact alarms schedule the reminders Groot has synced to this phone. The notification records delivery through Groot's existing reminder server.

The app never elects the phone master or takes work from peers. The computer-control service has an Android accessibility declaration and a guarded local service skeleton. The agent does not yet receive phone-control tools. QR display is implemented, while camera scanning is still a pasted-code flow. Voice ID, controls for model/API-key settings, assistant-role enrollment, background task UI, resting presence, release signing, and emulator CI remain to be built and tested.

## Checks

Python behavior is covered by the repository's pytest, Ruff, and mypy commands. `clients/android` is a normal Android Gradle application with an AndroidX Compose UI. For local app checks use `clients/android/gradlew -p clients/android testDebugUnitTest assembleDebug`.
