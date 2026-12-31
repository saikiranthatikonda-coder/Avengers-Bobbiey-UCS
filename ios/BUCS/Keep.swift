import Foundation
import Security

/// Settings, and the passes. A pass lives in the Keychain, readable only while this phone is unlocked and on this phone only: never in iCloud, never in a backup that another phone could read.
enum Keep {
    static let d = UserDefaults.standard
    private static let lock = NSLock()
    private static var held: [String: String] = [:]
    /// The Keychain did not take a pass: it then lives in memory until the app ends, and nowhere else.
    static private(set) var refused = false

    static func start() {
        if !d.bool(forKey: "born") { d.set(true, forKey: "born"); forget("bucs_phone"); forget("bucs_session") }      // the Keychain outlives a deleted app; a new one must not find old passes
    }
    static var base: String { get { d.string(forKey: "base") ?? "" } set { d.set(newValue, forKey: "base") } }
    /// This address lets us in without any pass: the PC itself.
    static var open: Bool { get { d.bool(forKey: "open") } set { d.set(newValue, forKey: "open") } }
    static var ended: Bool { get { d.bool(forKey: "ended") } set { d.set(newValue, forKey: "ended") } }
    static func on(_ k: String, _ or: Bool) -> Bool { d.object(forKey: k) as? Bool ?? or }
    static var tongue: String { get { d.string(forKey: "tongue") ?? "en" } set { d.set(newValue, forKey: "tongue") } }

    static func query(_ name: String) -> [String: Any] { [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: "app.bucs", kSecAttrAccount as String: name] }
    static func pass(_ name: String) -> String {
        lock.lock(); defer { lock.unlock() }
        if let v = held[name] { return v }
        var q = query(name), out: AnyObject?
        q[kSecReturnData as String] = true
        let r = SecItemCopyMatching(q as CFDictionary, &out)
        let v = (out as? Data).map { String(decoding: $0, as: UTF8.self) } ?? ""
        if r == errSecSuccess || r == errSecItemNotFound { held[name] = v }      // a locked phone is no answer: ask again later
        return v
    }
    static func set(_ name: String, _ v: String) {
        lock.lock(); defer { lock.unlock() }
        if held[name] == v && !refused { return }                  // the PC may send the same pass with every answer
        held[name] = v
        SecItemDelete(query(name) as CFDictionary)
        if v.isEmpty { return }
        var q = query(name)
        q[kSecValueData as String] = Data(v.utf8)
        q[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
        q[kSecAttrSynchronizable as String] = false
        refused = SecItemAdd(q as CFDictionary, nil) != errSecSuccess
    }
    static func forget(_ name: String) { set(name, "") }
}
