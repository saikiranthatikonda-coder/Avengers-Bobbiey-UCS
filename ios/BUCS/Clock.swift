import SwiftUI
import UserNotifications
#if canImport(AlarmKit)
import ActivityKit
import AlarmKit
#endif

/// Timers and alarms. iOS lets no app into its own clock. From iOS 26 on AlarmKit rings like a real alarm, also in silent mode; before that it is a notification, which stays quiet there, and BUCS says so.
@MainActor enum Clock {
    struct One: Codable { let id: String, name: String, at: Date, loud: Bool }
    private static var list: [One] {
        get { Keep.d.data(forKey: "clock").flatMap { try? JSONDecoder().decode([One].self, from: $0) } ?? [] }
        set { Keep.d.set(try? JSONEncoder().encode(newValue), forKey: "clock") }
    }
    static var all: [One] { let n = list.filter { $0.at > Date() }.sorted { $0.at < $1.at }; if n.count != list.count { list = n }; return n }

    /// → it is set, and whether it rings in silent mode, too; nil when the person allowed neither way.
    static func set(_ name: String, at: Date) async -> One? {
        let id = UUID()
        if await alarm(id, name, at) { return keep(One(id: id.uuidString, name: name, at: at, loud: true)) }
        let n = UNUserNotificationCenter.current()
        guard (try? await n.requestAuthorization(options: [.alert, .sound])) == true else { return nil }
        let c = UNMutableNotificationContent()
        c.title = name; c.body = "BUCS"; c.sound = .default; c.interruptionLevel = .timeSensitive
        let r = UNNotificationRequest(identifier: id.uuidString, content: c, trigger: UNTimeIntervalNotificationTrigger(timeInterval: max(1, at.timeIntervalSinceNow), repeats: false))
        guard (try? await n.add(r)) != nil else { return nil }
        return keep(One(id: id.uuidString, name: name, at: at, loud: false))
    }
    private static func keep(_ o: One) -> One { list = all + [o]; return o }
    static func drop(_ id: String) {
        guard let o = list.first(where: { $0.id == id }) else { return }
        list.removeAll { $0.id == id }
        UNUserNotificationCenter.current().removePendingNotificationRequests(withIdentifiers: [id])
        #if canImport(AlarmKit)
        if #available(iOS 26.0, *), o.loud, let u = UUID(uuidString: id) { try? AlarmManager.shared.cancel(id: u) }
        #endif
    }
    private static func alarm(_ id: UUID, _ name: String, _ at: Date) async -> Bool {
        #if canImport(AlarmKit)
        if #available(iOS 26.0, *) {
            let m = AlarmManager.shared
            guard let may = try? await m.requestAuthorization(), may == .authorized else { return false }
            let alert = AlarmPresentation.Alert(title: LocalizedStringResource(stringLiteral: name), stopButton: AlarmButton(text: "Stop", textColor: .white, systemImageName: "stop.fill"))
            let look = AlarmAttributes<Nothing>(presentation: AlarmPresentation(alert: alert), tintColor: Ui.cyan)
            return (try? await m.schedule(id: id, configuration: .alarm(schedule: .fixed(at), attributes: look))) != nil
        }
        #endif
        return false
    }
}
#if canImport(AlarmKit)
@available(iOS 26.0, *) struct Nothing: AlarmMetadata {}
#endif
