// The microphone with Apple's voice processing, for the shared voice runtime.

import AVFoundation
import CoreAudio

/// `Groot --mic [name]`: records the microphone (the default one, or the input
/// device with this name) with voice processing on, which removes whatever
/// this Mac is playing, music from any app and Groot's own voice, and lowers
/// background noise. Other audio is turned down a little while someone speaks.
/// It stays running for the voice runtime, which sends `start` and `stop`
/// lines on stdin to open and close the microphone: setting up voice
/// processing takes a third of a second, starting it again a sixth. While
/// started it writes mono 16 kHz signed 16-bit PCM to stdout in 100 ms frames.
/// It ends when stdin closes. Never starts the menu bar app.
func recordMicrophone(device name: String?) throws {
    let engine = AVAudioEngine()
    let input = engine.inputNode
    if let name {
        guard let unit = input.audioUnit else { throw HelperError("Cannot reach the microphone.") }
        var id = try inputDevice(named: name)
        let status = AudioUnitSetProperty(
            unit, kAudioOutputUnitProperty_CurrentDevice, kAudioUnitScope_Global, 0,
            &id, UInt32(MemoryLayout<AudioDeviceID>.size))
        guard status == noErr else { throw HelperError("Cannot use the microphone \(name).") }
    }
    try input.setVoiceProcessingEnabled(true)
    // The level counts only with advanced ducking, which also lowers other
    // audio only while someone speaks; without it macOS ducks it hard throughout.
    input.voiceProcessingOtherAudioDuckingConfiguration = .init(
        enableAdvancedDucking: true, duckingLevel: .min)
    // Voice processing reports several identical channels; the first is enough.
    let captured = input.outputFormat(forBus: 0)
    guard let mono = AVAudioFormat(standardFormatWithSampleRate: captured.sampleRate, channels: 1),
          let pcm = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: 16000,
                                  channels: 1, interleaved: true),
          let converter = AVAudioConverter(from: mono, to: pcm)
    else { throw HelperError("Cannot convert the microphone's audio.") }
    let frameBytes = 3200
    var pending = Data()
    input.installTap(onBus: 0, bufferSize: AVAudioFrameCount(captured.sampleRate / 10),
                     format: captured) { buffer, _ in
        guard let samples = buffer.floatChannelData?[0],
              let first = AVAudioPCMBuffer(pcmFormat: mono, frameCapacity: buffer.frameLength),
              let converted = AVAudioPCMBuffer(
                  pcmFormat: pcm,
                  frameCapacity: AVAudioFrameCount(
                      ceil(Double(buffer.frameLength) * pcm.sampleRate / mono.sampleRate)) + 1)
        else { return }
        first.frameLength = buffer.frameLength
        first.floatChannelData?[0].update(from: samples, count: Int(buffer.frameLength))
        var consumed = false
        var error: NSError?
        converter.convert(to: converted, error: &error) { _, status in
            if consumed {
                status.pointee = .noDataNow
                return nil
            }
            consumed = true
            status.pointee = .haveData
            return first
        }
        guard error == nil, let out = converted.int16ChannelData?[0] else { return }
        pending.append(Data(bytes: out, count: Int(converted.frameLength) * 2))
        while pending.count >= frameBytes {
            do {
                try FileHandle.standardOutput.write(contentsOf: pending.prefix(frameBytes))
            } catch {
                exit(0)  // The runtime has gone.
            }
            pending.removeFirst(frameBytes)
        }
    }
    func reportInput() {
        guard let unit = input.audioUnit else { return }
        var id = AudioDeviceID(0)
        var size = UInt32(MemoryLayout<AudioDeviceID>.size)
        // With voice processing on, element 0 is the speaker and element 1 the microphone.
        guard AudioUnitGetProperty(unit, kAudioOutputUnitProperty_CurrentDevice,
                                   kAudioUnitScope_Global, 1, &id, &size) == noErr,
              let actual = deviceName(id), let json = try? JSONEncoder().encode(actual) else { return }
        FileHandle.standardError.write(Data("mic:".utf8) + json + Data([10]))
    }
    let changes = NotificationCenter.default.addObserver(
        forName: .AVAudioEngineConfigurationChange, object: engine, queue: nil
    ) { _ in reportInput() }
    defer { NotificationCenter.default.removeObserver(changes) }
    while let line = readLine() {
        switch line {
        case "start": try engine.start(); reportInput()
        case "stop":
            engine.stop()
            pending.removeAll()
        default: throw HelperError("Unknown microphone command.")
        }
    }
    engine.stop()
}

/// The input device whose name this is, as Settings lists them.
private func inputDevice(named name: String) throws -> AudioDeviceID {
    var address = AudioObjectPropertyAddress(
        mSelector: kAudioHardwarePropertyDevices, mScope: kAudioObjectPropertyScopeGlobal,
        mElement: kAudioObjectPropertyElementMain)
    var size: UInt32 = 0
    let system = AudioObjectID(kAudioObjectSystemObject)
    guard AudioObjectGetPropertyDataSize(system, &address, 0, nil, &size) == noErr else {
        throw HelperError("Cannot list the microphones.")
    }
    var devices = [AudioDeviceID](repeating: 0, count: Int(size) / MemoryLayout<AudioDeviceID>.size)
    guard AudioObjectGetPropertyData(system, &address, 0, nil, &size, &devices) == noErr else {
        throw HelperError("Cannot list the microphones.")
    }
    for device in devices where hasInput(device) && deviceName(device) == name {
        return device
    }
    throw HelperError("No microphone named \(name).")
}

private func hasInput(_ device: AudioDeviceID) -> Bool {
    var address = AudioObjectPropertyAddress(
        mSelector: kAudioDevicePropertyStreams, mScope: kAudioObjectPropertyScopeInput,
        mElement: kAudioObjectPropertyElementMain)
    var size: UInt32 = 0
    return AudioObjectGetPropertyDataSize(device, &address, 0, nil, &size) == noErr && size > 0
}

private func deviceName(_ device: AudioDeviceID) -> String? {
    var address = AudioObjectPropertyAddress(
        mSelector: kAudioObjectPropertyName, mScope: kAudioObjectPropertyScopeGlobal,
        mElement: kAudioObjectPropertyElementMain)
    var name: Unmanaged<CFString>?
    var size = UInt32(MemoryLayout<Unmanaged<CFString>?>.size)
    guard AudioObjectGetPropertyData(device, &address, 0, nil, &size, &name) == noErr,
          let name
    else { return nil }
    return name.takeRetainedValue() as String
}
