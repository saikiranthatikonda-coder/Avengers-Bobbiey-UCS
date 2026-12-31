import Foundation
#if canImport(FoundationModels)
import FoundationModels
#endif

/// The AI on this phone: Apple's own model, where iOS offers it (iOS 26 or newer, an iPhone with Apple Intelligence, switched on). BUCS brings no model of its own and downloads none.
/// It only talks: what it writes is shown and spoken, never read as an order.
@MainActor enum Mind {
    /// Why not; nil = it can answer.
    static var cant: String? {
        #if DEBUG
        if stub != nil { return nil }
        #endif
        #if canImport(FoundationModels)
        if #available(iOS 26.0, *) {
            switch SystemLanguageModel.default.availability {
            case .available: return nil
            case .unavailable(.deviceNotEligible): return "Apple's AI needs an iPhone 15 Pro, an iPhone 16 or a newer one. Your ten agents on the PC answer on this phone, too."
            case .unavailable(.appleIntelligenceNotEnabled): return "Apple Intelligence is switched off. You can switch it on in Settings, under Apple Intelligence & Siri."
            case .unavailable(.modelNotReady): return "iOS is still loading Apple's AI. Leave the phone on Wi-Fi and power, and look again later."
            default: return "Apple's AI is not available on this phone right now."
            }
        }
        #endif
        return "Apple's AI for apps needs iOS 26 or newer. Your ten agents on the PC answer on this phone, too."
    }
    static var ready: Bool { cant == nil }
    private static var job: Task<Void, Never>?, held: Any?
    static private(set) var busy = false
    #if DEBUG
    /// The simulator has no such model. The test gives the answer: that tries BUCS around it, not Apple's model.
    static var stub: String? = ProcessInfo.processInfo.environment["BUCS_TEST_MIND"]
    #endif

    /// more: the answer so far. end: the answer, and why it ended early ("" = it did not).
    static func ask(_ q: String, more: @escaping (String) -> Void, end: @escaping (String, String) -> Void) {
        job?.cancel(); busy = true
        job = Task {
            var all = "", why = ""
            do { try await run(q) { all = Chat.neat($0); more(all) } } catch is CancellationError { why = "Stopped." } catch { why = reason(error); held = nil }
            if Task.isCancelled { why = "Stopped." }
            busy = false
            end(all, why.isEmpty && all.isEmpty ? "It had no answer. Please ask in other words." : why)
        }
    }
    static func stop() { job?.cancel(); job = nil }
    static func forget() { stop(); held = nil }

    private static func run(_ q: String, _ out: @escaping (String) -> Void) async throws {
        #if DEBUG
        if let s = stub { var t = ""; for w in s.split(separator: " ") { try Task.checkCancellation(); t += w + " "; out(t); try await Task.sleep(nanoseconds: 60_000_000) }; return }
        #endif
        #if canImport(FoundationModels)
        if #available(iOS 26.0, *) {
            let s = held as? LanguageModelSession ?? LanguageModelSession(instructions: Chat.system(Here.stamp("EEEE, d MMMM yyyy", Date())))
            held = s
            for try await p in s.streamResponse(to: q) { try Task.checkCancellation(); out(p.content) }
        }
        #endif
    }
    private static func reason(_ e: Error) -> String {
        #if canImport(FoundationModels)
        if #available(iOS 26.0, *), let g = e as? LanguageModelSession.GenerationError {
            switch g {
            case .exceededContextWindowSize: return "The talk became too long for it, so it has forgotten what was said. Please ask again."
            case .guardrailViolation, .refusal: return "Apple's AI does not answer that."
            case .unsupportedLanguageOrLocale: return "Apple's AI does not speak that language. Ask your PC, or ask in English."
            case .assetsUnavailable: return "iOS is still loading Apple's AI. Look again later."
            case .rateLimited, .concurrentRequests: return "Apple's AI is busy. Try again in a moment."
            default: break
            }
        }
        #endif
        return "Apple's AI ended without an answer. Please ask again."
    }
}
