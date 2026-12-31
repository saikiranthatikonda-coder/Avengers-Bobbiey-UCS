import AVFoundation
import UIKit

/// The sound that finds a phone. No app may change the volume of an iPhone: it rings as loud as the media volume is, but also in silent mode.
@MainActor enum Bell {
    private static var p: AVAudioPlayer?, end: Task<Void, Never>?
    static var rings: Bool { p != nil }
    /// nil = it rings; otherwise why not.
    static func ring(_ seconds: Double) -> String? {
        end?.cancel()
        let s = AVAudioSession.sharedInstance()
        do {
            try s.setCategory(.playback, options: [.duckOthers]); try s.setActive(true)
            if p == nil { let n = try AVAudioPlayer(data: tone()); n.numberOfLoops = -1; n.volume = 1; p = n }
        } catch { p = nil; return "The sound is in use by another app, for example a call." }
        guard p?.play() == true else { p = nil; return "The sound did not start." }
        end = Task { let t = Date(); while !Task.isCancelled, Date().timeIntervalSince(t) < seconds { UINotificationFeedbackGenerator().notificationOccurred(.warning); try? await Task.sleep(nanoseconds: 900_000_000) }; if !Task.isCancelled { quiet() } }
        return nil
    }
    static func quiet() { end?.cancel(); end = nil; p?.stop(); p = nil; try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation) }
    /// One second: two high tones and a pause.
    nonisolated static func tone() -> Data {
        let rate = 22050
        return Wav.make((0..<rate).map { i in
            let t = Double(i) / Double(rate), f = t < 0.22 ? 1568.0 : t > 0.3 && t < 0.62 ? 2093.0 : 0, a = t < 0.22 ? t / 0.22 : (t - 0.3) / 0.32
            return f == 0 ? 0 : Int16(26000 * sin(2 * .pi * f * t) * sin(.pi * min(1, max(0, a))))
        }, rate: rate)
    }
}
enum Wav {
    /// 16 bit, one channel.
    static func make(_ s: [Int16], rate: Int) -> Data {
        var d = Data()
        func n32(_ v: Int) { withUnsafeBytes(of: UInt32(v).littleEndian) { d.append(contentsOf: $0) } }
        func n16(_ v: Int) { withUnsafeBytes(of: UInt16(v).littleEndian) { d.append(contentsOf: $0) } }
        d.append(contentsOf: "RIFF".utf8); n32(36 + s.count * 2); d.append(contentsOf: "WAVEfmt ".utf8); n32(16); n16(1); n16(1); n32(rate); n32(rate * 2); n16(2); n16(16); d.append(contentsOf: "data".utf8); n32(s.count * 2)
        s.map(\.littleEndian).withUnsafeBytes { d.append(contentsOf: $0) }
        return d
    }
}
