import AppIntents

/// Siri, Spotlight and the Shortcuts app may open BUCS at the place meant. They only open it: no order comes in this way.
struct TalkIntent: AppIntent {
    static let title: LocalizedStringResource = "Talk to BUCS"
    static let description = IntentDescription("Opens BUCS and listens.")
    static let openAppWhenRun = true
    @MainActor func perform() async throws -> some IntentResult { Bucs.me.press(0); Bucs.me.talk(); return .result() }
}
struct DayIntent: AppIntent {
    static let title: LocalizedStringResource = "My sections in BUCS"
    static let description = IntentDescription("Opens the sections of BUCS.")
    static let openAppWhenRun = true
    @MainActor func perform() async throws -> some IntentResult { Bucs.me.press(1); return .result() }
}
struct BucsShortcuts: AppShortcutsProvider {
    static var appShortcuts: [AppShortcut] {
        AppShortcut(intent: TalkIntent(), phrases: ["Talk to \(.applicationName)", "Ask \(.applicationName)"], shortTitle: "Talk", systemImageName: "mic.fill")
        AppShortcut(intent: DayIntent(), phrases: ["Open the sections of \(.applicationName)"], shortTitle: "Sections", systemImageName: "square.grid.2x2")
    }
}
