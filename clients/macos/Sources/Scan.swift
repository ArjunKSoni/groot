// The code for a new device as a picture, and the camera that reads one (Settings → Devices).
// The camera is on only while its sheet is open. What it sees is looked at here, and never
// kept or sent.

import AVFoundation
import CoreImage
import CoreImage.CIFilterBuiltins
import SwiftUI
import Vision

enum Codes {
    /// What every code begins with: any other picture held to the camera is passed over.
    static let prefix = "groot-"

    /// One pixel for each dot.
    static func picture(of code: String) -> CGImage? {
        let filter = CIFilter.qrCodeGenerator()
        filter.message = Data(code.utf8)
        filter.correctionLevel = "L"
        guard let picture = filter.outputImage else { return nil }
        return CIContext().createCGImage(picture, from: picture.extent)
    }

    static func read(from picture: VNImageRequestHandler) -> String? {
        let request = VNDetectBarcodesRequest()
        request.symbologies = [.qr]
        try? picture.perform([request])
        return request.results?.compactMap(\.payloadStringValue).first { $0.hasPrefix(prefix) }
    }

    static func selfTest() -> Bool {
        // As long as the longest there are, with a relay and many addresses.
        let code = prefix + String(repeating: "eyJkZXZpY2UiOiIyMjJj", count: 30)
        let checks = [
            ("a code is read from its picture", seen(code) == code),
            ("another picture is passed over", seen("https://example.com") == nil),
        ]
        for (name, ok) in checks { print("\(ok ? "ok  " : "FAIL") codes: \(name)") }
        return checks.allSatisfy { $0.1 }
    }

    /// What is read from the picture of a text, as large as a camera has it.
    private static func seen(_ text: String) -> String? {
        guard let picture = picture(of: text) else { return nil }
        let large = CIImage(cgImage: picture).samplingNearest().transformed(by: CGAffineTransform(scaleX: 6, y: 6))
        return read(from: VNImageRequestHandler(ciImage: large))
    }
}

/// The code as another device's camera reads it: black on white, in the dark too.
struct CodePicture: View {
    let code: String

    var body: some View {
        if let picture = Codes.picture(of: code) {
            Image(decorative: picture, scale: 1)
                .interpolation(.none)
                .resizable()
                .frame(width: 232, height: 232)
                .padding(14)
                .background(.white, in: RoundedRectangle(cornerRadius: Metrics.fieldRadius, style: .continuous))
                .accessibilityElement()
                .accessibilityLabel("The code, for a camera")
        }
    }
}

/// The sheet with the camera. `found` gets the first code of Groot's that is held to it.
struct CodeScanner: View {
    let found: (String) -> Void
    @Environment(\.dismiss) private var dismiss
    @StateObject private var camera = CodeCamera()

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            VStack(alignment: .leading, spacing: 4) {
                Text("Scan the code").font(Typeface.field)
                Text("Choose Add a Device on the other device. Hold its code to the camera, close enough to fill the picture.")
                    .font(Typeface.detail)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if let problem = camera.problem {
                Text(problem).font(Typeface.detail).foregroundStyle(Palette.problem)
            } else {
                CameraPreview(session: camera.session, isOn: camera.isOn)
                    .frame(height: 248)
                    .background(Palette.wash)
                    .clipShape(RoundedRectangle(cornerRadius: Metrics.fieldRadius, style: .continuous))
                    .accessibilityLabel("What the camera sees")
            }
            HStack {
                Spacer()
                if camera.isRefused {
                    Button("Open Settings") { Permissions.show("Privacy_Camera") }.buttonStyle(.secondary)
                }
                Button("Cancel") { dismiss() }.buttonStyle(.secondary).keyboardShortcut(.cancelAction)
            }
        }
        .padding(20)
        .frame(width: 480)
        .task { if let code = await camera.read() { found(code) } }
    }
}

/// What it shows belongs to the main actor, all else to its queue.
final class CodeCamera: NSObject, ObservableObject, AVCaptureVideoDataOutputSampleBufferDelegate, @unchecked Sendable {
    static var isThere: Bool { AVCaptureDevice.default(for: .video) != nil }

    /// Why there is nothing to see, for the user.
    @MainActor @Published private(set) var problem: String?
    @MainActor @Published private(set) var isRefused = false
    @MainActor @Published private(set) var isOn = false
    let session = AVCaptureSession()
    // Starting and stopping a camera take a while, and so does looking at a picture.
    private let queue = DispatchQueue(label: "local.groot.codes", qos: .userInitiated)
    private var codes: AsyncStream<String>.Continuation?

    /// The first code held to the camera, which is on until then. Nil when the sheet is
    /// closed first, or there is no camera to use.
    @MainActor
    func read() async -> String? {
        guard await AVCaptureDevice.requestAccess(for: .video) else {
            isRefused = true
            problem = "Groot may not use the camera."
            return nil
        }
        // The sheet may be closed by the time the user has answered.
        guard !Task.isCancelled else { return nil }
        let (found, codes) = AsyncStream.makeStream(of: String.self)
        isOn = await withCheckedContinuation { on in queue.async { on.resume(returning: self.start(codes)) } }
        defer { queue.async { self.session.stopRunning() } }
        guard isOn else {
            problem = "The camera doesn't start."
            return nil
        }
        return await found.first { _ in true }
    }

    private func start(_ codes: AsyncStream<String>.Continuation) -> Bool {
        self.codes = codes
        let output = AVCaptureVideoDataOutput()
        guard let camera = AVCaptureDevice.default(for: .video), let input = try? AVCaptureDeviceInput(device: camera),
              session.canAddInput(input), session.canAddOutput(output)
        else { return false }
        output.setSampleBufferDelegate(self, queue: queue)
        session.addInput(input)
        session.addOutput(output)
        session.startRunning()
        return session.isRunning
    }

    func captureOutput(_: AVCaptureOutput, didOutput sample: CMSampleBuffer, from _: AVCaptureConnection) {
        guard let picture = CMSampleBufferGetImageBuffer(sample) else { return }
        if let code = Codes.read(from: VNImageRequestHandler(cvPixelBuffer: picture)) { codes?.yield(code) }
    }
}

/// What the camera sees, as in a mirror: what is moved to the left moves to the left.
private struct CameraPreview: NSViewRepresentable {
    let session: AVCaptureSession
    let isOn: Bool

    func makeNSView(context: Context) -> NSView {
        let layer = AVCaptureVideoPreviewLayer(session: session)
        layer.videoGravity = .resizeAspectFill
        let view = NSView()
        view.layer = layer
        view.wantsLayer = true
        return view
    }

    func updateNSView(_ view: NSView, context: Context) {
        // There is a connection to turn round only once the camera is on.
        guard isOn, let sees = (view.layer as? AVCaptureVideoPreviewLayer)?.connection, sees.isVideoMirroringSupported else { return }
        sees.automaticallyAdjustsVideoMirroring = false
        sees.isVideoMirrored = true
    }
}
