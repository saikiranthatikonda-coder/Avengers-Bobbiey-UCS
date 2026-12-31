import UIKit

/// This phone as the PC sees it: battery and network while the line is up, and ringing when the PC asks for it.
/// The live line only says that a ring is wanted; whether it still is, this phone asks itself. So an old message never makes a sound.
@MainActor enum Card {
    static private(set) var id = ""
    private static var level: Int?, plugged: Bool?, told = Date.distantPast, done = 0, now = 0, end: Task<Void, Never>?
    static func start() {
        Net.ears.append(hear)
        for n in [UIDevice.batteryLevelDidChangeNotification, UIDevice.batteryStateDidChangeNotification] {
            NotificationCenter.default.addObserver(forName: n, object: nil, queue: .main) { _ in Task { @MainActor in if Phone.charging != plugged || abs((Phone.battery ?? 0) - (level ?? 0)) >= 3 && Date().timeIntervalSince(told) > 60 { tell() } } }
        }
    }
    static func tell() { if Net.live { Task { await beat() } } }
    private static func beat() async {
        level = Phone.battery; plugged = Phone.charging; told = Date()
        if Keep.pass("bucs_phone").isEmpty { return }             // signed in with the password only: the PC has no card for it
        let d = await Net.post("/api/mobile/beat", ["battery": Phone.battery ?? NSNull(), "charging": Phone.charging == true, "net": Phone.net, "ring": Keep.on("ringme", true), "app": Phone.version, "storage": Keep.on("tellmem", true) ? Phone.storage ?? NSNull() as Any : NSNull(), "mem": NSNull()])      // iOS tells no app how much memory is in use
        if d["ok"].yes { id = d["id"].str }
    }
    private static func hear(_ m: J) {
        let t = m["type"].str
        if t == "line", m["on"].yes { Task { await beat() } }
        guard t == "ring", !id.isEmpty, m["to"].str == id else { return }
        let n = m["n"].int
        if n == 0 { quiet(); return }
        if n <= done || !Keep.on("ringme", true) { return }
        Task { let d = await Net.get("/api/mobile"); if d["phone"]["ring"].int == n, n > done { ring(n) } }
    }
    private static func ring(_ n: Int) {
        done = n
        let no = Bell.ring(30)
        say(n, no == nil ? "ringing" : "blocked")
        if no != nil { return }
        now = n; Bucs.me.sought = true
        end = Task { try? await Task.sleep(nanoseconds: 30_000_000_000); if !Task.isCancelled { quiet() } }
    }
    private static func quiet() { if now == 0 { return }; now = 0; end?.cancel(); Bell.quiet(); Bucs.me.sought = false }
    static func found() { let n = now; if n == 0 { return }; quiet(); say(n, "found") }
    private static func say(_ n: Int, _ s: String) { Task { _ = await Net.post("/api/mobile/ringing", ["n": n, "state": s]) } }
}
