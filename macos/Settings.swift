import SwiftUI

struct SettingsPage: View {
    @ObservedObject var model: Model
    @State private var zone = ""
    @State private var path = ""
    @State private var choice = ""
    private var s: Snapshot { model.state }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack {
                Text("设置").font(.largeTitle.bold())
                Spacer()
                if s.live {
                    Picker("设置分类", selection: $model.tab) {
                        ForEach(SettingsTab.allCases, id: \.self) { Text($0.rawValue).tag($0) }
                    }.labelsHidden().pickerStyle(.segmented).fixedSize()
                }
            }.padding(.horizontal, 26).padding(.top, 22).padding(.bottom, 4)
            Form {
                if let a = s.asf {
                    switch model.tab {
                    case .general: general; runtime(a)
                    case .account:
                        if s.selected.isEmpty {
                            Section {
                                Text("还没有接入账号").font(.headline)
                                Button("接入或创建账号…") { model.tab = .manage }
                            }
                        } else { account(a) }
                    case .manage: connection(a)
                    }
                } else { general; demo }
            }.formStyle(.grouped).scrollContentBackground(.hidden).id(model.tab)
        }.frame(maxWidth: 900).frame(maxWidth: .infinity)
    }

    private var general: some View {
        Group {
            Section("外观与窗口") {
                Picker("外观", selection: Binding(get: { s.appearance }, set: { model.send("appearance", $0) })) {
                    Text("跟随系统").tag("system")
                    Text("浅色").tag("light")
                    Text("深色").tag("dark")
                }.pickerStyle(.segmented)
                Toggle("界面动效（本次打开）", isOn: model.flag("motion", s.motion))
                Toggle(isOn: model.flag("keepInMenuBar", s.keepInMenuBar)) {
                    Text("关闭窗口后在菜单栏继续运行")
                    Text(s.live ? "计划继续执行。按 ⌘Q 停止计划游戏并退出。" : "仅在演示模式下生效。")
                        .font(.callout).foregroundStyle(.secondary)
                }
            }
            Section("计划与游戏库") {
                HStack {
                    TextField("计划时区", text: $zone)
                        .onChange(of: s.zone, initial: true) { _, value in zone = value }
                    Button("保存") { model.send("zone", zone) }.disabled(zone == s.zone)
                }
                if let a = s.asf {
                    Toggle("自动获取 Steam 游戏名称与封面", isOn: model.flag("media", a.media))
                }
            }
        }
    }

    @ViewBuilder private func runtime(_ a: Connection) -> some View {
        Section("ArchiSteamFarm") {
            LabeledContent(a.runtimeTitle, value: "127.0.0.1:1242")
            Toggle("启动时检查 ASF 更新", isOn: model.flag("autoCheck", a.autoCheck))
            Text(a.runtimeStatus).font(.callout).foregroundStyle(.secondary)
            if !a.internalASF {
                DisclosureGroup("原有 ASF 路径") {
                    TextField("启动路径", text: $path)
                        .onChange(of: a.executable, initial: true) { _, value in path = value }
                    HStack {
                        Button("浏览…") { model.send("browse") }
                        Button("保存路径") { model.send("path", path) }
                        action(a, "使用内置 ASF…", "useASF")
                    }
                }
            }
        }
    }

    private func action(_ a: Connection, _ title: String, _ cmd: String) -> some View {
        Button(title) { model.send(cmd) }.disabled(!a.allowed.contains(cmd))
    }

    @ViewBuilder private func account(_ a: Connection) -> some View {
        Section("当前账号 · " + s.selected) {
            VStack(alignment: .leading, spacing: 5) {
                Text(a.account).font(.headline)
                if !a.meta.isEmpty { Text(a.meta).foregroundStyle(.secondary) }
                if !a.note.isEmpty { Text(a.note).foregroundStyle(.secondary) }
            }.padding(.vertical, 4)
            HStack {
                action(a, a.login, "login").buttonStyle(.borderedProminent)
                action(a, a.refresh, "refresh")
                if a.allowed.contains("resume") { action(a, "恢复计划", "resume") }
                Spacer()
                action(a, "配置…", "options")
                action(a, "断开登录…", "disconnect")
            }
        }
        Section("在线状态与隐私") {
            Picker("Steam 状态", selection: Binding(get: { a.persona }, set: { model.send("persona", String($0)) })) {
                Text("保持 ASF 现有状态").tag(0)
                Text("在线").tag(1)
                Text("离开").tag(2)
                Text("忙碌").tag(3)
                Text("隐身").tag(4)
            }.disabled(!a.allowed.contains("persona"))
            Text(a.personaLabel).foregroundStyle(.secondary)
            Toggle("读取此账号的 Steam 公开游戏和时长", isOn: model.flag("feedback", a.feedback))
                .disabled(!a.allowed.contains("feedback"))
        }
    }

    @ViewBuilder private func connection(_ a: Connection) -> some View {
        Section("添加账号") {
            LabeledContent("已有 Bot") { action(a, "发现本机 Bot", "discover") }
            if !a.choices.isEmpty {
                HStack {
                    Picker("选择 Bot", selection: $choice) {
                        Text("请选择").tag("")
                        ForEach(a.choices, id: \.self) { Text($0).tag($0) }
                    }
                    Button("接入所选 Bot…") { model.send("attach", choice) }
                        .disabled(!a.allowed.contains("attach") || !a.choices.contains(choice))
                }
            }
            Text(a.discovery).foregroundStyle(.secondary)
            LabeledContent("新账号") { action(a, "创建 Bot…", "create") }
        }.onChange(of: a.choices, initial: true) { _, names in
            if !names.contains(choice) { choice = "" }
        }
        if !s.selected.isEmpty {
            Section("移除账号") {
                LabeledContent(s.selected) { action(a, "从 ASFManager 移除…", "detach") }
                Text("确认停止游戏后解除接管。保留账号和计划，再次接入时可恢复。").foregroundStyle(.secondary)
            }
        }
    }

    private var demo: some View {
        Section("演示设置") {
            Toggle("使用固定时间", isOn: model.flag("simulate", s.simulated))
            DatePicker("演示时间", selection: Binding(get: {
                Self.format.date(from: s.demoTime) ?? Date()
            }, set: { model.send("time", Self.format.string(from: $0)) })).disabled(!s.simulated)
            Toggle("账号在线", isOn: model.flag("online", s.online))
            Toggle("模拟连接故障", isOn: model.flag("failure", s.failure))
            Button("体验一次挂机") { model.page = .overview; model.send("try") }
        }
    }

    private static let format: DateFormatter = {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd HH:mm:ss"
        return f
    }()
}
