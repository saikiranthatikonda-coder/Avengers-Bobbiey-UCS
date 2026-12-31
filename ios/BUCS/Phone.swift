import CoreLocation
import Network
import UIKit

/// What this phone says about itself. A figure iOS does not give is nil, never a guess.
@MainActor enum Phone {
    private static let watch = NWPathMonitor()
    private static var path: NWPath?
    static func start() {
        UIDevice.current.isBatteryMonitoringEnabled = true
        watch.pathUpdateHandler = { p in Task { @MainActor in let was = net; path = p; if was != net { Card.tell(); if net != "none" { Net.link() } } } }
        watch.start(queue: .global())
    }
    /// The kind of connection, without Tailscale's own tunnel.
    static var net: String {
        guard let p = path else { return "other" }
        return p.status != .satisfied ? "none" : p.usesInterfaceType(.wifi) ? "Wi-Fi" : p.usesInterfaceType(.cellular) ? "mobile" : p.usesInterfaceType(.wiredEthernet) ? "cable" : "other"
    }
    static var metered: Bool { path?.isExpensive == true || path?.isConstrained == true }
    /// Does this phone hold an address of Tailscale right now?
    static var tailscale: Bool {
        var list: UnsafeMutablePointer<ifaddrs>?
        guard getifaddrs(&list) == 0 else { return false }
        defer { freeifaddrs(list) }
        var p = list
        while let i = p?.pointee { if i.ifa_flags & UInt32(IFF_UP) != 0, let b = Pair.bytes(i.ifa_addr), Pair.inside(b) { return true }; p = i.ifa_next }
        return false
    }
    static var battery: Int? { let v = UIDevice.current.batteryLevel; return v < 0 ? nil : Int((v * 100).rounded()) }
    static var charging: Bool? { switch UIDevice.current.batteryState { case .charging, .full: true; case .unplugged: false; default: nil } }
    private static func disk() -> (free: Double, all: Double)? {
        let v = try? URL(fileURLWithPath: NSHomeDirectory()).resourceValues(forKeys: [.volumeAvailableCapacityForImportantUsageKey, .volumeTotalCapacityKey])
        guard let f = v?.volumeAvailableCapacityForImportantUsage, let a = v?.volumeTotalCapacity, a > 0 else { return nil }
        return (Double(f), Double(a))
    }
    static var storage: Int? { disk().map { Int((100 - 100 * $0.free / $0.all).rounded()) } }
    static var heat: String { switch ProcessInfo.processInfo.thermalState { case .nominal: "normal"; case .fair: "warm"; case .serious: "hot"; case .critical: "very hot"; @unknown default: "not told" } }
    /// "iPhone17,3" is what iOS tells an app; the name the person gave the phone it does not.
    static var model: String {
        if let s = ProcessInfo.processInfo.environment["SIMULATOR_DEVICE_NAME"] { return s }
        var u = utsname(); uname(&u)
        return withUnsafeBytes(of: &u.machine) { String(decoding: $0.prefix { $0 != 0 }, as: UTF8.self) }
    }
    static var version: String { Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "" }

    static func figures() -> J {
        func pct(_ k: String, _ n: Int?) -> [String: Any] { n.map { ["k": k, "v": "\($0)%", "pct": $0] } ?? ["k": k, "v": "not told"] }
        var a: [[String: Any]] = [pct("battery", battery), pct("storage", storage), ["k": "charging", "v": charging.map { $0 ? "yes" : "no" } ?? "not told"], ["k": "network", "v": net], ["k": "warmth", "v": heat]]
        if let d = disk() { a.append(["k": "free space", "v": String(format: "%.1f GB", d.free / 1e9)]) }
        let i = ProcessInfo.processInfo, h = Int(i.systemUptime / 3600)
        a += [["k": "memory in all", "v": String(format: "%.1f GB", Double(i.physicalMemory) / 1e9)], ["k": "processor cores", "v": "\(i.processorCount)"], ["k": "running for", "v": h < 48 ? "\(h) h" : "\(h / 24) days"], ["k": "low power mode", "v": i.isLowPowerModeEnabled ? "on" : "off"], ["k": "Tailscale", "v": tailscale ? "on" : "off"], ["k": "iOS", "v": UIDevice.current.systemVersion], ["k": "model", "v": model]]
        return J(["t": "figures", "title": "", "items": a])
    }
}

/// Where the phone is, about a kilometre exact. iOS is asked for the rough place only, and what leaves the phone is rounded once more.
@MainActor final class Place: NSObject, CLLocationManagerDelegate {
    static let me = Place()
    private let m = CLLocationManager()
    private var asks: [CheckedContinuation<CLLocation?, Never>] = [], allows: [CheckedContinuation<Void, Never>] = []
    override init() { super.init(); m.delegate = self; m.desiredAccuracy = kCLLocationAccuracyReduced }
    var allowed: Bool { m.authorizationStatus == .authorizedWhenInUse || m.authorizationStatus == .authorizedAlways }
    func allow() async -> Bool {
        if m.authorizationStatus == .notDetermined { await withCheckedContinuation { allows.append($0); m.requestWhenInUseAuthorization() } }
        return allowed
    }
    func now() async throws -> (lat: Double, lon: Double) {
        if !allowed { throw Missing("place", "BUCS needs your rough location for this. It is rounded to about a kilometre.") }
        var l = m.location
        if l == nil || Date().timeIntervalSince(l!.timestamp) > 7200 {
            l = await withCheckedContinuation { c in
                asks.append(c); m.requestLocation()
                Task { try? await Task.sleep(nanoseconds: 14_000_000_000); self.give(nil) }
            } ?? l
        }
        guard let l else { throw Missing("", "The phone does not know where it is yet. Is its location switched on?") }
        return ((l.coordinate.latitude * 100).rounded() / 100, (l.coordinate.longitude * 100).rounded() / 100)
    }
    private func give(_ l: CLLocation?) { let a = asks; asks = []; a.forEach { $0.resume(returning: l) } }
    nonisolated func locationManager(_ m: CLLocationManager, didUpdateLocations l: [CLLocation]) { Task { @MainActor in give(l.last) } }
    nonisolated func locationManager(_ m: CLLocationManager, didFailWithError e: Error) { Task { @MainActor in give(nil) } }
    nonisolated func locationManagerDidChangeAuthorization(_ m: CLLocationManager) { Task { @MainActor in if self.m.authorizationStatus != .notDetermined { let a = allows; allows = []; a.forEach { $0.resume() } } } }
}

/// Something this phone could do, if the person allowed it. perm: "place", "calendar", "contacts", or "" when nothing can be asked.
struct Missing: Error { let perm: String, why: String; init(_ p: String, _ w: String) { perm = p; why = w } }
