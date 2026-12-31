import AVFoundation
import MessageUI
import SwiftUI

/// The camera that reads the PC's code. It looks for square codes only, keeps no picture, and a code that is not of BUCS does nothing.
struct Scan: View {
    @Environment(\.dismiss) private var close
    @Environment(\.scenePhase) private var phase
    @State private var says = "Hold the phone in front of the code on your PC."
    @State private var may: Bool?
    var body: some View {
        VStack(spacing: 16) {
            HStack { Kicker("Scan the code"); Spacer(); Button("CLOSE") { close() }.buttonStyle(Key(c: Ui.dim, small: true)).frame(width: 90) }.fixedSize(horizontal: false, vertical: true)
            if may == true {
                Lens { s in
                    if let p = Pair.scan(s) { close(); Bucs.me.take(p) } else { says = "This is not a code of BUCS. Open MOBILE COMMAND on your PC and press CONNECT A PHONE." }
                }.clipShape(RoundedRectangle(cornerRadius: 24)).overlay(RoundedRectangle(cornerRadius: 24).strokeBorder(Ui.cyan.opacity(0.6), lineWidth: 2)).aspectRatio(1, contentMode: .fit)
            }
            Say(may == false ? AVCaptureDevice.default(for: .video) == nil ? "This device has no camera. Use the other way: address and password." : "The camera is not allowed. You can allow it in the phone's settings, under BUCS, or use the other way: address and password." : says, 17).multilineTextAlignment(.center)
            if may == false && AVCaptureDevice.default(for: .video) != nil { Button("OPEN SETTINGS") { UIApplication.shared.open(URL(string: UIApplication.openSettingsURLString)!) }.buttonStyle(Key()) }
            Spacer(minLength: 0)
        }.padding(18).background(Ui.ground.ignoresSafeArea()).preferredColorScheme(.dark)
            .task(id: phase) { if phase == .background { return }; let ok = AVCaptureDevice.default(for: .video) == nil ? false : await AVCaptureDevice.requestAccess(for: .video); may = ok }
    }
}
private struct Lens: UIViewRepresentable {
    let got: (String) -> Void
    func makeUIView(context: Context) -> LensView { LensView(got) }
    func updateUIView(_ v: LensView, context: Context) {}
    static func dismantleUIView(_ v: LensView, coordinator: ()) { v.end() }
}
private final class LensView: UIView, AVCaptureMetadataOutputObjectsDelegate {
    private let s = AVCaptureSession(), got: (String) -> Void, line = DispatchQueue(label: "app.bucs.lens")
    private var last = ""
    override class var layerClass: AnyClass { AVCaptureVideoPreviewLayer.self }
    init(_ g: @escaping (String) -> Void) {
        got = g
        super.init(frame: .zero)
        backgroundColor = .black
        let l = layer as! AVCaptureVideoPreviewLayer, o = AVCaptureMetadataOutput()
        l.session = s; l.videoGravity = .resizeAspectFill
        guard let c = AVCaptureDevice.default(for: .video), let i = try? AVCaptureDeviceInput(device: c), s.canAddInput(i), s.canAddOutput(o) else { return }
        s.addInput(i); s.addOutput(o)
        o.setMetadataObjectsDelegate(self, queue: .main)
        if o.availableMetadataObjectTypes.contains(.qr) { o.metadataObjectTypes = [.qr] }
        line.async { [s] in s.startRunning() }
    }
    required init?(coder: NSCoder) { nil }
    func end() { line.async { [s] in s.stopRunning() } }
    func metadataOutput(_ o: AVCaptureMetadataOutput, didOutput m: [AVMetadataObject], from c: AVCaptureConnection) {
        guard let t = (m.first as? AVMetadataMachineReadableCodeObject)?.stringValue, t != last else { return }
        last = t; got(t)
    }
}

/// A message as iOS shows it before it goes: the person reads it and presses send, or does not.
struct MessageSheet: UIViewControllerRepresentable {
    let m: Bucs.Message
    @Environment(\.dismiss) private var close
    func makeUIViewController(context: Context) -> MFMessageComposeViewController {
        let c = MFMessageComposeViewController()
        c.recipients = [m.to]; c.body = m.text; c.messageComposeDelegate = context.coordinator
        return c
    }
    func updateUIViewController(_ c: MFMessageComposeViewController, context: Context) {}
    func makeCoordinator() -> End { End { close() } }
    final class End: NSObject, MFMessageComposeViewControllerDelegate {
        let close: () -> Void
        init(_ c: @escaping () -> Void) { close = c }
        func messageComposeViewController(_ c: MFMessageComposeViewController, didFinishWith r: MessageComposeResult) { close() }
    }
}
