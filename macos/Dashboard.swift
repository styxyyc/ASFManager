import SwiftUI

private struct SidebarRow: ButtonStyle {
    let selected: Bool
    var account = false
    @State private var hovering = false
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .frame(maxWidth: .infinity, minHeight: account ? 46 : 34, alignment: .leading)
            .padding(.horizontal, 10)
            .background {
                RoundedRectangle(cornerRadius: 9).fill(selected ? Color.accentColor.opacity(account ? 0.10 : 0.18)
                    : Color.primary.opacity(configuration.isPressed ? 0.12 : hovering ? 0.06 : 0))
            }
            .contentShape(Rectangle())
            .onHover { hovering = $0 }
            .accessibilityAddTraits(selected ? .isSelected : [])
    }
}

struct Sidebar: View {
    @ObservedObject var model: Model
    private var s: Snapshot { model.state }
    var body: some View {
        VStack(spacing: 4) {
            ForEach([Page.overview, .plans], id: \.self) { page in
                Button { model.page = page } label: {
                    Label(page.title, systemImage: page.symbol)
                        .fontWeight(model.page == page ? .semibold : .regular)
                }.buttonStyle(SidebarRow(selected: model.page == page))
            }
            Divider().padding(.vertical, 7)
            HStack {
                Text("账号").font(.subheadline.bold())
                Spacer()
                Text("\(s.accounts.filter(\.online).count) / \(s.accounts.count) 在线").font(.caption)
            }.foregroundStyle(.secondary).padding(.horizontal, 10).padding(.bottom, 3)
            ScrollViewReader { proxy in
                ScrollView {
                    LazyVStack(spacing: 2) {
                        ForEach(s.accounts) { account in
                            let active = s.selected == account.id
                            Button { model.select(account.id) } label: {
                                HStack(spacing: 9) {
                                    Image(systemName: "person.crop.circle.fill").font(.title)
                                        .foregroundStyle(active ? Color.accentColor : .secondary)
                                        .overlay(alignment: .bottomTrailing) {
                                            Circle().fill(account.online ? .green : .gray).frame(width: 9, height: 9)
                                                .overlay(Circle().stroke(.background, lineWidth: 1))
                                        }
                                    VStack(alignment: .leading, spacing: 3) {
                                        Text(account.name).fontWeight(active ? .semibold : .medium).truncationMode(.middle)
                                        Text(account.status.components(separatedBy: " · ")[0]).font(.caption).foregroundStyle(.secondary)
                                    }.lineLimit(1)
                                    Spacer(minLength: 0)
                                    if active { Image(systemName: "checkmark").fontWeight(.semibold).foregroundStyle(.tint) }
                                }
                            }.buttonStyle(SidebarRow(selected: active, account: true))
                                .help(account.name + " · " + account.status)
                                .accessibilityValue(account.online ? "在线" : "离线").id(account.id)
                        }
                    }
                }.onChange(of: s.selected, initial: true) { _, name in
                    if !name.isEmpty { proxy.scrollTo(name) }
                }
            }
            if s.live {
                Button { model.settings(.manage) } label: {
                    Label("管理账号", systemImage: "person.badge.plus")
                }.buttonStyle(SidebarRow(selected: model.page == .settings && model.tab == .manage))
            }
            Divider().padding(.vertical, 6)
            HStack {
                Button { model.settings(.general) } label: {
                    Label("设置", systemImage: "gearshape")
                }.buttonStyle(SidebarRow(selected: model.page == .settings && model.tab != .manage))
                Button { model.send("help") } label: { Image(systemName: "questionmark.circle").font(.title3) }
                    .buttonStyle(.plain).foregroundStyle(.secondary).help("使用指南").padding(.horizontal, 6)
            }
        }.disabled(s.asf?.closing == true).padding(12)
    }
}

struct Detail: View {
    @ObservedObject var model: Model
    private var s: Snapshot { model.state }
    var body: some View {
        ZStack(alignment: .bottom) {
            Color(nsColor: .windowBackgroundColor).ignoresSafeArea()
            VStack(spacing: 0) {
                if model.page == .settings {
                    SettingsPage(model: model)
                } else {
                    ScrollView {
                        VStack(alignment: .leading, spacing: 20) {
                            HStack {
                                Text(model.page.title).font(.largeTitle.bold())
                                Spacer()
                                if !s.selected.isEmpty {
                                    Toggle("自动执行计划", isOn: model.flag("enable", s.enabled))
                                        .toggleStyle(.switch).disabled(!s.editable)
                                }
                            }
                            if s.selected.isEmpty {
                                ContentUnavailableView {
                                    Label("还没有接入账号", systemImage: "person.crop.circle.badge.plus")
                                } description: {
                                    Text("在设置中发现本机 Bot，再选择要接入的账号。")
                                } actions: {
                                    Button("接入或创建账号") { model.settings(.manage) }.buttonStyle(.borderedProminent)
                                }.frame(minHeight: 380)
                            } else {
                                if model.page == .overview {
                                    Summary(model: model)
                                }
                                ScheduleList(model: model)
                                if model.page == .overview, let asf = s.asf {
                                    Feedback(model: model, asf: asf)
                                }
                            }
                        }.frame(maxWidth: 1060).padding(26).frame(maxWidth: .infinity)
                    }.id(model.page)
                }
                Divider()
                HStack {
                    Text(s.saved)
                    Spacer()
                    Text(s.time).monospacedDigit()
                    Text(s.zone)
                }.font(.caption).foregroundStyle(.secondary).padding(.horizontal, 24).padding(.vertical, 10)
            }.disabled(s.asf?.closing == true)
            if let a = s.asf, a.closing {
                StopProgress(model: model, asf: a)
            } else if !s.notice.isEmpty {
                Text(s.notice)
                    .padding(.horizontal, 20).padding(.vertical, 12)
                    .background(.regularMaterial, in: Capsule()).shadow(radius: 6, y: 2)
                    .padding(.bottom, 48).allowsHitTesting(false)
            }
        }
        .transaction { if !s.motion { $0.disablesAnimations = true } }
    }
}

private struct StopProgress: View {
    let model: Model
    let asf: Connection
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    private var animate: Bool { model.state.motion && !reduceMotion }
    private var total: Int { model.state.accounts.count }
    private var retry: Bool { !asf.checking && !asf.waiting.isEmpty }
    var body: some View {
        VStack(spacing: 14) {
            ZStack {
                Circle().fill(Color.accentColor.opacity(0.09))
                Image(systemName: "moon.stars.fill").font(.system(size: 29))
                    .foregroundStyle(Color.accentColor.gradient)
                    .symbolEffect(.pulse, options: .repeating, isActive: animate)
            }.frame(width: 68, height: 68).accessibilityHidden(true)
            Text("正在安全退出").font(.title2.bold())
            Text("正在结束计划游戏，确认后会自动关闭窗口。")
                .foregroundStyle(.secondary)
            if total > 0 {
                if asf.confirmed == 0 && !retry && animate {
                    ProgressView().progressViewStyle(.linear)
                } else {
                    ProgressView(value: Double(min(total, asf.confirmed)), total: Double(total))
                        .animation(animate ? .easeOut(duration: 0.25) : nil, value: asf.confirmed)
                }
                Text("已确认 \(asf.confirmed) / \(total) 个账号").monospacedDigit().font(.callout)
            }
            if retry {
                Divider()
                Text("等待本机 ASF 回复，5 秒后自动重试。").foregroundStyle(.secondary)
                ViewThatFits(in: .vertical) {
                    Text(asf.waiting.joined(separator: "、")).fixedSize(horizontal: false, vertical: true)
                    ScrollView { Text(asf.waiting.joined(separator: "、")).textSelection(.enabled) }
                }.frame(maxHeight: 72)
                Button("立即重试") { model.send("retryStop") }
            }
        }.multilineTextAlignment(.center).padding(30).frame(width: 390)
            .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 22))
            .overlay(RoundedRectangle(cornerRadius: 22).stroke(.separator.opacity(0.4)))
            .shadow(color: .black.opacity(0.09), radius: 20, y: 6)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background(.thinMaterial)
            .transition(.opacity)
    }
}

private struct Panel<Content: View>: View {
    @ViewBuilder var content: Content
    var body: some View {
        VStack(alignment: .leading, spacing: 14) { content }
            .padding(20).frame(maxWidth: .infinity, alignment: .leading)
            .background(Color(nsColor: .controlBackgroundColor), in: RoundedRectangle(cornerRadius: 16))
            .overlay(RoundedRectangle(cornerRadius: 16).stroke(Color(nsColor: .separatorColor), lineWidth: 0.5))
    }
}

private struct Summary: View {
    @ObservedObject var model: Model
    var s: Snapshot { model.state }
    private var headline: String {
        if s.removing { return "等待移除" }
        if s.maintenance { return "账号维护中" }
        if !s.enabled { return "自动执行已暂停" }
        if !s.target.isEmpty { return s.target }
        if let next = s.upcoming { return next.games }
        return s.slots.isEmpty ? "还没有计划" : "所有时段已暂停"
    }
    var body: some View {
        Panel {
            if let a = s.asf {
                HStack {
                    VStack(alignment: .leading, spacing: 4) {
                        Text(a.account).font(.headline)
                        Text(a.meta).foregroundStyle(.secondary).font(.caption)
                    }
                    Spacer()
                    Button(a.login) { model.send("login") }.disabled(!a.allowed.contains("login"))
                    Button(a.refresh) { model.send("refresh") }.disabled(!a.allowed.contains("refresh"))
                    if a.allowed.contains("resume") {
                        Button("恢复计划") { model.send("resume") }.buttonStyle(.borderedProminent)
                    }
                    Menu {
                        Button("账号设置") { model.settings(.account) }
                        Button("打开终端") { model.send("terminal") }.disabled(!a.allowed.contains("terminal"))
                    } label: { Image(systemName: "ellipsis.circle") }.menuIndicator(.hidden).fixedSize()
                }
                if !a.note.isEmpty { Text(a.note).foregroundStyle(.secondary) }
                Divider()
            }
            HStack(spacing: 20) {
                ZStack {
                    Circle().stroke(.secondary.opacity(0.14), lineWidth: 8)
                    Circle().trim(from: 0, to: s.active.isEmpty ? 0 : s.progress)
                        .stroke(Color.accentColor.gradient,
                                style: StrokeStyle(lineWidth: 8, lineCap: .round)).rotationEffect(.degrees(-90))
                    Image(systemName: s.error.isEmpty ? (s.active.isEmpty ? "clock" : "gamecontroller.fill") : "exclamationmark.triangle")
                        .font(.system(size: 30, weight: .medium)).foregroundStyle(s.error.isEmpty ? Color.accentColor : .orange)
                }.frame(width: 82, height: 82).accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 6) {
                    Text(s.status).foregroundStyle(.secondary)
                    if !s.target.isEmpty || s.upcoming != nil {
                        Text(s.active.isEmpty ? "下一时段" : "计划目标").font(.caption).foregroundStyle(.secondary)
                    }
                    Text(headline).font(.title.bold()).lineLimit(2).help(headline)
                    if let a = s.asf {
                        Text("ASF 上次回读 · " + a.configured).lineLimit(2).help(a.configured).textSelection(.enabled)
                        if a.feedback { Text(a.presence).foregroundStyle(.secondary) }
                    }
                    Text(s.detail).font(.caption).foregroundStyle(.secondary)
                }
                Spacer(minLength: 0)
                VStack(alignment: .trailing, spacing: 6) {
                    if !s.remaining.isEmpty {
                        Text(s.remaining).font(.system(size: 35, weight: .medium, design: .rounded)).monospacedDigit()
                    }
                    if !s.removing {
                        Text(s.timing).multilineTextAlignment(.trailing).foregroundStyle(.secondary)
                    }
                }.frame(maxWidth: 238, alignment: .trailing)
            }
            if !s.error.isEmpty { Text(s.error).foregroundStyle(.orange).textSelection(.enabled) }
            Divider()
            if let a = s.asf {
                HStack {
                    Text(a.diagnosis).font(.callout).foregroundStyle(.secondary)
                    Spacer()
                    if !s.error.isEmpty {
                        Button("重试") { model.send("check") }.disabled(a.checking || s.removing)
                    }
                }
            } else {
                HStack {
                    Text("仅模拟本机运行，不累计 Steam 时长。").foregroundStyle(.secondary)
                    Spacer()
                    Button("体验一次挂机") { model.send("try") }
                }
            }
        }
    }
}

private func durationText(_ minutes: Int) -> String {
    let (hours, rest) = minutes.quotientAndRemainder(dividingBy: 60)
    if hours == 0 { return "\(rest) 分钟" }
    return "\(hours) 小时" + (rest == 0 ? "" : " \(rest) 分钟")
}

private struct ScheduleList: View {
    @ObservedObject var model: Model
    var s: Snapshot { model.state }
    private var rows: [Slot] {
        if model.page == .plans { return s.slots }
        let focus = s.slots.filter { $0.id == s.active } + [s.upcoming].compactMap { $0 }
        return focus.isEmpty ? Array(s.slots.prefix(2)) : focus
    }
    var body: some View {
        let nextID = s.upcoming?.id
        let enabled = s.enabledSlots
        Panel {
            HStack {
                Text(model.page == .overview ? "今日计划" : "每天重复").font(.title2.bold())
                if !enabled.isEmpty {
                    Text("已启用 \(enabled.count) 段 · 合计 " + durationText(enabled.reduce(0) { $0 + $1.duration }))
                        .foregroundStyle(.secondary)
                }
                Spacer()
                if model.page == .overview && !s.slots.isEmpty {
                    Button("查看全部（\(s.slots.count)）") { model.page = .plans }.buttonStyle(.link)
                }
                Button { model.send("new") } label: { Label("新建计划", systemImage: "plus") }
            }
            if let reason = s.pauseReason {
                Label(reason, systemImage: "pause.circle").foregroundStyle(.secondary)
            }
            if s.slots.isEmpty {
                Text("新建时段后选择游戏，每天按设定时间重复。").foregroundStyle(.secondary).padding(.vertical, 12)
            } else {
                if !enabled.isEmpty { Timeline(model: model) }
                ForEach(rows) { slot in
                    Divider()
                    HStack(spacing: 14) {
                        RoundedRectangle(cornerRadius: 3).fill(slotColor(slot, s)).frame(width: 4, height: 32)
                        Button { model.send("edit", slot.id) } label: {
                            HStack(spacing: 12) {
                                VStack(alignment: .leading, spacing: 3) {
                                    Text(slot.hours).monospacedDigit().fontWeight(.medium)
                                    Text(durationText(slot.duration)).font(.caption).foregroundStyle(.secondary)
                                }.frame(width: 148, alignment: .leading)
                                VStack(alignment: .leading, spacing: 3) {
                                    Text(slot.games).lineLimit(model.page == .overview ? 1 : nil)
                                    if !slot.priority.isEmpty {
                                        Text("优先展示 · " + slot.priority).font(.caption).foregroundStyle(.secondary)
                                    }
                                }
                                Spacer(minLength: 0)
                                if slot.id == s.active { Text("当前时段").foregroundStyle(.teal) }
                                else if slot.id == nextID { Text("下一时段").foregroundStyle(.tint) }
                                else if !slot.enabled { Text("已暂停").foregroundStyle(.secondary) }
                            }.contentShape(Rectangle())
                        }.buttonStyle(.plain).help("编辑 · " + slot.games)
                        if model.page == .plans {
                            Toggle("启用时段", isOn: Binding(get: { slot.enabled },
                                set: { model.send("slot", slot.id, enabled: $0) })).labelsHidden().toggleStyle(.switch)
                        }
                        Menu {
                            Button("编辑计划…") { model.send("edit", slot.id) }
                            Button("复制到新时段…") { model.send("duplicate", slot.id) }
                            Button(slot.enabled ? "暂停" : "启用") { model.send("slot", slot.id, enabled: !slot.enabled) }
                            Divider()
                            Button("删除计划…", role: .destructive) { model.send("delete", slot.id) }
                        } label: { Image(systemName: "ellipsis.circle") }.menuIndicator(.hidden).fixedSize().help("计划操作")
                    }
                }
            }
        }.disabled(!s.editable)
    }
}

private func slotColor(_ slot: Slot, _ s: Snapshot) -> Color {
    if !s.scheduled || !slot.enabled { return .secondary }
    return slot.id == s.active ? .teal : .accentColor
}

private struct Timeline: View {
    @ObservedObject var model: Model
    var body: some View {
        let s = model.state
        GeometryReader { geo in
            let scale = geo.size.width / 1440
            let height = geo.size.height - 20
            ZStack(alignment: .topLeading) {
                RoundedRectangle(cornerRadius: 9).fill(.secondary.opacity(0.08)).frame(height: height)
                ForEach(0...8, id: \.self) { i in
                    let x = CGFloat(i * 180) * scale
                    Rectangle().fill(.secondary.opacity(0.2)).frame(width: 1, height: height).offset(x: x)
                    Text(String(format: "%02d", i * 3)).font(.caption.monospacedDigit()).foregroundStyle(.secondary)
                        .offset(x: x - 7, y: height + 5)
                }
                ForEach(s.enabledSlots) { slot in
                    ForEach(slot.intervals, id: \.self) { interval in
                        if !interval.isEmpty {
                            Button { model.send("edit", slot.id) } label: {
                                Capsule().fill(slotColor(slot, s).gradient)
                                    .frame(width: max(2, CGFloat(interval.count) * scale), height: 10)
                            }.buttonStyle(.plain).offset(x: CGFloat(interval.lowerBound) * scale, y: 12)
                                .help(slot.hours + " · " + slot.games).accessibilityLabel(slot.hours)
                        }
                    }
                }
                Rectangle().fill(.orange).frame(width: 2, height: height + 5)
                    .overlay(alignment: .top) { Circle().fill(.orange).frame(width: 8, height: 8) }
                    .offset(x: CGFloat(s.minute) * scale, y: -4).allowsHitTesting(false)
            }
        }.frame(height: 54).padding(.horizontal, 7)
    }
}

private struct Feedback: View {
    let model: Model
    let asf: Connection
    var body: some View {
        Panel {
            HStack {
                Text("Steam 公开反馈").font(.title2.bold())
                Spacer()
                Button("公开反馈设置") { model.settings(.account) }
                if asf.feedback {
                    Button(asf.steamRefresh) { model.send("steam") }.disabled(!asf.allowed.contains("steam"))
                }
            }
            if asf.feedback { Text(asf.presence).font(.headline) }
            Text(asf.evidence).foregroundStyle(.secondary)
            if !asf.playtimes.isEmpty {
                Grid(alignment: .leading, horizontalSpacing: 28, verticalSpacing: 10) {
                    GridRow { Text("游戏 / AppID"); Text("累计时长"); Text("本次观察变化") }.foregroundStyle(.secondary)
                    ForEach(asf.playtimes.indices, id: \.self) { row in
                        GridRow { ForEach(0..<3, id: \.self) { Text(asf.playtimes[row][$0]) } }
                    }
                }
            }
            if !asf.updated.isEmpty { Text(asf.updated).font(.caption).foregroundStyle(.secondary) }
            if !asf.playtimeNote.isEmpty { Text(asf.playtimeNote).font(.caption).foregroundStyle(.secondary) }
        }
    }
}
