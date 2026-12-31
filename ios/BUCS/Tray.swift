import CryptoKit
import Foundation

/// CONTINUE THERE: files from this phone to the PC, and what the PC sent to this phone. The bytes go to and from the connected PC only.
@MainActor enum Tray {
    static let most: Int64 = 100 * 1024 * 1024
    /// What is being saved now: the list is drawn again meanwhile, and its new button must not begin again.
    static var now: Set<String> = []

    static func size(_ n: Int64) -> String { n < 1_048_576 ? "\(max(1, n / 1024)) KB" : String(format: "%.1f MB", Double(n) / 1_048_576) }
    /// The PC's answer in one sentence, and whether it is there.
    static func send(_ f: URL, _ name: String) async -> (Bool, String) {
        if !Net.known { return (false, "Connect your PC first: LINK.") }
        if !Address.safe(Keep.base) { return (false, "Files go over the encrypted address only. Connect this phone with the code on your PC.") }
        let may = await Net.get("/api/mobile")
        if !may["ok"].yes { return (false, may["error"].str) }
        if !may["hands"].yes { return (false, "This phone may see and ask. To send files it needs FULL CONTROL: ask for it under LINK.") }
        let n = (try? f.resourceValues(forKeys: [.fileSizeKey]).fileSize).flatMap { $0 }.map(Int64.init) ?? 0
        if n == 0 { return (false, "That file is empty, or it can't be read.") }
        if n > most { return (false, "A file may have at most 100 MB.") }
        let d = await Net.upload(f, name: name, size: n)
        return d["ok"].yes ? (true, "It is on your PC: ALL DEVICES.") : (false, d["error"].str)
    }
    /// One file from the PC into this app's folder in Files. It is never opened by itself.
    static func take(_ id: String) async -> String {
        guard id.full("[0-9a-f]{16}") else { return "That is not a file." }
        let l = await Net.get("/api/tray")
        guard let x = l["items"].list.first(where: { $0["id"].str == id }) else { return l["ok"].yes ? "It is no longer there." : l["error"].str }
        guard let f = await Net.download("/api/tray/\(id)/file") else { return "The connection broke off. Try again." }
        let want = x["sha256"].str
        guard await hash(f) == want else { try? FileManager.default.removeItem(at: f); return "What came was not complete, so it was deleted. Try again." }
        let to = place(x["name"].str)
        do { try FileManager.default.moveItem(at: f, to: to) } catch { return "The phone gave no place for it." }
        _ = await Net.post("/api/tray/\(id)/drop")
        return "It is in Files, On My iPhone, BUCS: \(to.lastPathComponent)"
    }
    nonisolated static func hash(_ f: URL) async -> String {
        guard let h = try? FileHandle(forReadingFrom: f) else { return "" }
        defer { try? h.close() }
        var s = SHA256()
        while let d = try? h.read(upToCount: 1 << 20), !d.isEmpty { s.update(data: d) }
        return s.finalize().map { String(format: "%02x", $0) }.joined()
    }
    /// A name without a way out of the folder, and never one that is taken.
    static func place(_ name: String, in dir: URL = .documentsDirectory) -> URL {
        let n = String(name.sub(#"[/\\:\x00-\x1f]"#, "_").sub("^[. ]+", "").suffix(120)), s = n.isEmpty ? "file" : n, e = (s as NSString).pathExtension, b = (s as NSString).deletingPathExtension
        var u = dir.appending(path: s), i = 2
        while FileManager.default.fileExists(atPath: u.path) { u = dir.appending(path: "\(b) \(i)" + (e.isEmpty ? "" : "." + e)); i += 1 }
        return u
    }
}
