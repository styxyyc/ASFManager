import AppKit
import SwiftUI

// UI data only. No IPC client, credentials, Steam identifiers or login challenges.
struct Account: Decodable, Identifiable {
    let name, status: String
    let online: Bool
    var id: String { name }
}

struct Slot: Decodable, Identifiable {
    let id, games, priority: String
    let start, end: Int
    let enabled: Bool
    var duration: Int { (end - start + 1440) % 1440 }
    var intervals: [Range<Int>] { start < end ? [start..<end] : [start..<1440, 0..<end] }
    var hours: String {
        String(format: "%02d:%02d – %@%02d:%02d", start / 60, start % 60, start < end ? "" : "次日 ", end / 60, end % 60)
    }
}

struct Connection: Decodable {
    let allowed, choices, waiting: [String]
    let checking, internalASF, autoCheck: Bool
    let updateVersion: String
    let updatePercent, confirmed: Int
    let steamRefresh, runtimeTitle, runtimeStatus: String
    let account, meta, note, diagnosis, login, refresh, configured, personaLabel: String
    let presence, evidence, updated, playtimeNote, discovery, executable: String
    let playtimes: [[String]]
    let persona: Int
    let media, feedback, closing: Bool
}

struct Snapshot: Decodable {
    let selected, zone, appearance, active, time, status, target, detail, timing: String
    let remaining, error, saved, notice, demoTime: String
    let live, enabled, editable, motion, simulated, online, failure, maintenance, removing: Bool
    let keepInMenuBar, background: Bool
    let minute: Int
    let progress: Double
    let accounts: [Account]
    let slots: [Slot]
    let asf: Connection?

    var scheduled: Bool { enabled && !maintenance && !removing }
    var enabledSlots: [Slot] { slots.filter(\.enabled) }
    var upcoming: Slot? {
        guard scheduled else { return nil }
        let available = enabledSlots.filter { $0.id != active }
        return available.first { $0.start > minute } ?? available.first
    }
    var pauseReason: String? {
        if removing { return "正在停止游戏并等待移除确认" }
        if maintenance { return "账号维护中，原计划已保留。登录后可在总览恢复计划。" }
        if !enabled { return "此账号已暂停自动执行。打开开关后按已启用的时段运行。" }
        return nil
    }

    static func read(_ json: UnsafePointer<CChar>) -> Self? {
        try? JSONDecoder().decode(Self.self, from: Data(bytes: json, count: strlen(json)))
    }
}

enum Page: Int, CaseIterable {
    case overview, plans, settings
    var title: String { ["总览", "每日计划", "设置"][rawValue] }
    var symbol: String { ["rectangle.3.group", "calendar", "gearshape"][rawValue] }
}

enum SettingsTab: String, CaseIterable {
    case general = "通用", account = "Steam 账号", manage = "接入管理"
}

public typealias Callback = @convention(c) (UnsafePointer<CChar>) -> Void

@MainActor
final class Model: ObservableObject {
    @Published var state: Snapshot
    @Published var page = Page.overview
    @Published var tab = SettingsTab.general
    func settings(_ tab: SettingsTab) {
        self.tab = tab
        page = .settings
    }

    func select(_ id: String) {
        if page == .settings && tab != .account { page = .overview }
        if id != state.selected { send("select", id) }
    }

    let callback: Callback
    init(_ state: Snapshot, _ callback: @escaping Callback) {
        self.state = state
        self.callback = callback
    }

    func send(_ action: String, _ value: String = "", enabled: Bool = false) {
        let payload: [String: Any] = ["action": action, "value": value, "bot": state.selected, "enabled": enabled]
        guard let data = try? JSONSerialization.data(withJSONObject: payload) else { return }
        String(decoding: data, as: UTF8.self).withCString(callback)
    }

    func flag(_ action: String, _ current: Bool) -> Binding<Bool> {
        Binding(get: { current }, set: { self.send(action, $0 ? "1" : "0") })
    }
}
