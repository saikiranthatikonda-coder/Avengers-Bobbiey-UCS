import AVFoundation
import Speech

/// The phone's own ears and mouth: Apple's recognition (on the phone itself where it can) and Apple's voices. Where there is no recognition the PC writes down what you say (/api/dictate).
/// Sound is never stored.
@MainActor final class Voice {
    enum State { case idle, listen, speak }
    private(set) var state = State.idle { didSet { if state != oldValue { model.voiceChanged() } } }
    private(set) var level = 0.0
    private unowned let model: Bucs
    private let engine = AVAudioEngine(), mouth = AVSpeechSynthesizer()
    private var job: SFSpeechRecognitionTask?, wish: SFSpeechAudioBufferRecognitionRequest?, watch: Task<Void, Never>?
    private var round = 0, said = "", saidAt = Date(), sound = Sound()
    private var talk = 0, queued = 0, open = false, after: (() -> Void)?
    private lazy var lips = Lips { [weak self] n in Task { @MainActor in self?.spoke(n) } }

    init(_ m: Bucs) { model = m }

    // ── the languages ──
    static let TONGUES = [("en", "English"), ("hi", "हिन्दी"), ("te", "తెలుగు"), ("ta", "தமிழ்"), ("kn", "ಕನ್ನಡ"), ("ml", "മലയാളം"), ("bn", "বাংলা"), ("gu", "ગુજરાતી")]
    static var called: String { TONGUES.first { $0.0 == Keep.tongue }?.1 ?? "English" }

    // ── the mouth ──
    func say(_ s: String, then: (() -> Void)? = nil) { if !s.tidy.isEmpty { part(s.first(900), first: true, last: true, then: then) } }
    /// An answer that is still being written: its sentences one after the other.
    func part(_ s: String, first: Bool, last: Bool, then: (() -> Void)? = nil) {
        if !first && !open { return }                             // a hushed answer stays silent
        if first { talk += 1; queued = 0; open = true; after = nil; mouth.stopSpeaking(at: .immediate); mouth.delegate = lips; try? AVAudioSession.sharedInstance().setCategory(.playback, mode: .spokenAudio, options: [.duckOthers]); try? AVAudioSession.sharedInstance().setActive(true) }
        let t = s.sub(#"\[S\d+\]|[*_#`•]|https?://\S+"#, "").tidy
        if !t.isEmpty { let u = Said(string: t); u.talk = talk; u.voice = Self.voice(t); mouth.speak(u); queued += 1; state = .speak }
        if last { open = false; after = then; if queued <= 0 { silent() } }
    }
    /// The voice for the letters: Hindi, Telugu, Tamil, … or English as it is spoken in India.
    private static func voice(_ s: String) -> AVSpeechSynthesisVoice? {
        let c = ["Hindi": "hi", "Marathi": "mr", "Bengali": "bn", "Gujarati": "gu", "Tamil": "ta", "Telugu": "te", "Kannada": "kn", "Malayalam": "ml", "Punjabi": "pa"][Chat.tongue(s)] ?? "en"
        return AVSpeechSynthesisVoice(language: c + "-IN") ?? AVSpeechSynthesisVoice(language: "en-GB")
    }
    private func spoke(_ n: Int) { if n == talk { queued -= 1; if queued <= 0 && !open { silent() } } }
    private func silent() { if state == .speak { state = .idle; rest() }; let r = after; after = nil; r?() }
    func hush() { talk += 1; queued = 0; open = false; after = nil; mouth.stopSpeaking(at: .immediate); if state == .speak { state = .idle; rest() } }
    private func rest() { if !Bell.rings { try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation) } }

    // ── the ears ──
    func listen() async {
        hush()
        if state == .listen { done(); return }
        round += 1
        let my = round
        if await !Self.mayRecord() { model.sorry("The microphone is not allowed. You can allow it in the phone's settings, under BUCS. Writing works as well."); return }
        let ear = await Self.mayRecognise() ? SFSpeechRecognizer(locale: Locale(identifier: Keep.tongue + "-IN")) : nil
        if my != round { return }
        let own = ear?.isAvailable == true
        if !own && !Net.live { model.sorry(ear == nil ? "This phone does not write down \(Self.called) by itself. Connect your PC, or write below." : "The phone's recognition is not available right now. Connect your PC, or write below."); return }
        let s = AVAudioSession.sharedInstance()
        do { try s.setCategory(.playAndRecord, mode: .measurement, options: [.duckOthers, .defaultToSpeaker]); try s.setActive(true) } catch { model.sorry("The microphone is in use by another app, for example a call."); return }
        guard s.isInputAvailable else { rest(); model.sorry("This device has no microphone that BUCS can hear."); return }
        let node = engine.inputNode, f = node.outputFormat(forBus: 0)
        guard f.sampleRate > 0, f.channelCount > 0 else { rest(); model.sorry("This device has no microphone that BUCS can hear."); return }
        sound = Sound(); said = ""; saidAt = Date()
        if own, let ear {
            let w = SFSpeechAudioBufferRecognitionRequest()
            w.shouldReportPartialResults = true; w.taskHint = .dictation
            if ear.supportsOnDeviceRecognition { w.requiresOnDeviceRecognition = true }
            wish = w
            job = Self.recognise(ear, w) { t, last, broke in Task { @MainActor [weak self] in self?.heard(my, t, last, broke) } }
        }
        let keep = own ? nil : sound
        Self.tap(node, f, wish, keep) { v in Task { @MainActor [weak self] in self?.loud(my, v) } }
        engine.prepare()
        do { try engine.start() } catch { close(); model.sorry("The microphone did not open."); return }
        state = .listen
        watch = Task { [weak self] in                             // the end of a sentence is silence after words
            while !Task.isCancelled { try? await Task.sleep(nanoseconds: 200_000_000); guard let self, self.round == my, self.state == .listen else { return }; if self.over(own) { self.done() } }
        }
    }
    private func over(_ own: Bool) -> Bool {
        let q = Date().timeIntervalSince(saidAt)
        return own ? q > (said.isEmpty ? 8 : 1.5) : sound.spoke ? q > 1.4 || sound.seconds > 30 : q > 8
    }
    private func loud(_ my: Int, _ v: Double) { if my == round && state == .listen { level = v; model.level = v; if wish == nil && v > 0.08 { sound.spoke = true; saidAt = Date() } } }
    private func heard(_ my: Int, _ t: String, _ last: Bool, _ broke: Bool) {
        if my != round { return }
        if !t.isEmpty && t != said { said = t; saidAt = Date(); model.hearing(t) }
        if last || broke { let s = said; end(); s.isEmpty ? model.sorry("I heard nothing. Tap and speak.") : model.spoken(s) }
    }
    /// The sentence is complete: write it down now.
    func done() {
        guard state == .listen else { return }
        if let w = wish {
            w.endAudio(); stopSound(); state = .idle
            let my = round
            Task { try? await Task.sleep(nanoseconds: 2_500_000_000); if my == self.round, self.wish != nil { let s = self.said; self.end(); s.isEmpty ? self.model.sorry("I heard nothing. Tap and speak.") : self.model.spoken(s) } }      // some sentences never get their last word
        } else {
            let s = sound; end()
            if s.seconds < 0.33 || !s.spoke { model.sorry("I heard nothing. Tap and speak."); return }
            let my = round
            Task {
                let d = await Net.ask("POST", "/api/dictate?lang=" + (Keep.tongue == "en" ? "auto" : Keep.tongue), Wav.make(s.samples, rate: 16000), type: "audio/wav"), t = d["text"].str.tidy
                if my != self.round { return }
                if !d["ok"].yes { self.model.sorry(d["error"].str) } else if t.isEmpty { self.model.sorry("I heard nothing. Tap and speak.") } else { self.model.spoken(t) }
            }
        }
    }
    /// The app is left: what was being said is thrown away, not sent.
    func drop() { hush(); round += 1; job?.cancel(); if state == .listen { end() }; wish = nil; job = nil }
    private func stopSound() { watch?.cancel(); watch = nil; if engine.isRunning { engine.stop() }; engine.inputNode.removeTap(onBus: 0); level = 0; model.level = 0 }
    private func close() { stopSound(); wish = nil; job = nil; rest() }
    private func end() { close(); round += 1; state = .idle }

    // These run on other threads, so they are made outside of the main one.
    private nonisolated static func mayRecord() async -> Bool { await AVAudioApplication.requestRecordPermission() }
    private nonisolated static func mayRecognise() async -> Bool { await withCheckedContinuation { c in SFSpeechRecognizer.requestAuthorization { c.resume(returning: $0 == .authorized) } } }
    private nonisolated static func recognise(_ r: SFSpeechRecognizer, _ w: SFSpeechAudioBufferRecognitionRequest, _ out: @escaping @Sendable (String, Bool, Bool) -> Void) -> SFSpeechRecognitionTask {
        r.recognitionTask(with: w) { x, e in out(x?.bestTranscription.formattedString ?? "", x?.isFinal == true, e != nil) }
    }
    private nonisolated static func tap(_ n: AVAudioInputNode, _ f: AVAudioFormat, _ w: SFSpeechAudioBufferRecognitionRequest?, _ s: Sound?, _ loud: @escaping @Sendable (Double) -> Void) {
        n.removeTap(onBus: 0)
        let to = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: 16000, channels: 1, interleaved: true)!, c = s == nil ? nil : AVAudioConverter(from: f, to: to)
        n.installTap(onBus: 0, bufferSize: 2048, format: f) { b, _ in
            w?.append(b)
            if let p = b.floatChannelData?[0], b.frameLength > 0 { var e: Float = 0; for i in 0..<Int(b.frameLength) { e += p[i] * p[i] }; loud(min(1, Double((e / Float(b.frameLength)).squareRoot()) * 8)) }
            guard let s, let c, let o = AVAudioPCMBuffer(pcmFormat: to, frameCapacity: AVAudioFrameCount(Double(b.frameLength) * 16000 / f.sampleRate) + 32) else { return }
            var given = false
            c.convert(to: o, error: nil) { _, st in if given { st.pointee = .noDataNow; return nil }; given = true; st.pointee = .haveData; return b }
            if let p = o.int16ChannelData?[0] { s.add(UnsafeBufferPointer(start: p, count: Int(o.frameLength))) }
        }
    }
}

/// What the microphone gave for the PC, at 16 kHz.
private final class Sound: @unchecked Sendable {
    private let lock = NSLock()
    private var all: [Int16] = []
    var spoke = false
    func add(_ p: UnsafeBufferPointer<Int16>) { lock.lock(); if all.count < 16000 * 31 { all.append(contentsOf: p) }; lock.unlock() }
    var samples: [Int16] { lock.lock(); defer { lock.unlock() }; return all }
    var seconds: Double { Double(samples.count) / 16000 }
}
private final class Said: AVSpeechUtterance { var talk = 0 }
private final class Lips: NSObject, AVSpeechSynthesizerDelegate {
    let end: (Int) -> Void
    init(_ e: @escaping (Int) -> Void) { end = e }
    func speechSynthesizer(_ s: AVSpeechSynthesizer, didFinish u: AVSpeechUtterance) { end((u as? Said)?.talk ?? -1) }
    func speechSynthesizer(_ s: AVSpeechSynthesizer, didCancel u: AVSpeechUtterance) { end((u as? Said)?.talk ?? -1) }
}
