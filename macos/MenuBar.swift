import AppKit

// Use the menu bar's own contrast, independent of the main window's appearance.
func managerSymbol(dark: Bool) -> NSImage {
    let image = NSImage(size: NSSize(width: 22, height: 22), flipped: false) { _ in
        let ink = dark ? NSColor.white : NSColor.black
        let context = NSGraphicsContext.current!.cgContext
        func disk(_ x: CGFloat, _ y: CGFloat, _ r: CGFloat, _ color: NSColor) {
            color.setFill()
            NSBezierPath(ovalIn: NSRect(x:x-r, y:y-r, width:2*r, height:2*r)).fill()
        }
        ink.setStroke()
        let ring = NSBezierPath()
        ring.lineWidth = 2.05
        ring.lineCapStyle = .round
        ring.appendArc(withCenter: NSPoint(x:11,y:11),radius:8.95,startAngle:90,endAngle:360,clockwise:false)
        ring.stroke()
        let marks = NSBezierPath()
        marks.lineCapStyle = .round
        marks.lineWidth = 1.28
        for angle in [22.5, 45.0, 67.5] {
            let t = angle * .pi / 180
            marks.move(to:NSPoint(x:11+8.35*cos(t),y:11+8.35*sin(t)))
            marks.line(to:NSPoint(x:11+9.55*cos(t),y:11+9.55*sin(t)))
        }
        marks.stroke()
        let ax:CGFloat = 9.55, ay:CGFloat = 8.75, bx:CGFloat = 13.7, by:CGFloat = 12.8
        let bridge = NSBezierPath()
        bridge.move(to:NSPoint(x:8.15,y:9.85))
        bridge.line(to:NSPoint(x:11.52,y:14.35))
        bridge.line(to:NSPoint(x:15.35,y:10.65))
        bridge.line(to:NSPoint(x:10.7,y:7.3))
        bridge.close()
        ink.setFill()
        bridge.fill()
        disk(ax,ay,2.03,ink)
        disk(bx,by,2.79,ink)
        context.saveGState()
        context.setBlendMode(.clear)
        disk(bx,by,1.77,ink)
        disk(ax,ay,1.48,ink)
        context.restoreGState()
        disk(bx, by, 1.29, NSColor(srgbRed: 1, green: 0.75, blue: 0.18, alpha: 1))
        let lever = NSBezierPath()
        lever.lineWidth = 1.92
        lever.lineCapStyle = .round
        lever.move(to:NSPoint(x:5.4, y:10.55))
        lever.line(to:NSPoint(x:ax,y:ay))
        ink.setStroke()
        lever.stroke()
        return true
    }
    image.isTemplate = false
    image.accessibilityDescription = "ASFManager"
    return image
}

@MainActor
final class MenuBar: NSObject, NSMenuDelegate {
    private let model: Model
    private var item: NSStatusItem?
    private var activity: NSObjectProtocol?
    private var darkMenu: Bool?
    private var menuOnly = false
    var available: Bool { item?.button != nil }

    init(model: Model) { self.model = model }

    func update(_ state: Snapshot) {
        if state.keepInMenuBar && item == nil {
            let status = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
            let button = status.button
            button?.imageScaling = .scaleNone
            button?.target = self
            button?.action = #selector(click)
            button?.sendAction(on: [.leftMouseUp, .rightMouseUp])
            button?.toolTip = "ASFManager · 左键显示主界面，右键打开菜单"
            item = status
        } else if !state.keepInMenuBar, let status = item {
            NSStatusBar.system.removeStatusItem(status)
            item = nil
            darkMenu = nil
        }
        if let button = item?.button {
            let dark = button.effectiveAppearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
            if dark != darkMenu {
                button.image = managerSymbol(dark: dark)
                darkMenu = dark
            }
        }
        // Only change policy when closing to the menu bar or reopening a window.
        // Minimizing or hiding the app with Cmd-H should leave its Dock entry alone.
        let hideDock = state.background && available
        if menuOnly != hideDock, NSApp.setActivationPolicy(hideDock ? .accessory : .regular) {
            menuOnly = hideDock
            if !hideDock { NSApp.activate() }
        }
        if state.live && state.background && activity == nil {
            activity = ProcessInfo.processInfo.beginActivity(options: .userInitiatedAllowingIdleSystemSleep,
                                                            reason: "ASFManager 每日计划")
        } else if !state.background, let token = activity {
            ProcessInfo.processInfo.endActivity(token)
            activity = nil
        }
    }

    func finish() {
        if let item { NSStatusBar.system.removeStatusItem(item) }
        item = nil
        if let activity { ProcessInfo.processInfo.endActivity(activity) }
        activity = nil
    }

    @objc private func click() {
        let event = NSApp.currentEvent
        if event?.type == .rightMouseUp || event?.modifierFlags.contains(.control) == true {
            item?.menu = menu()
            item?.button?.performClick(nil)
        } else {
            NSApp.activate()
            model.send("reveal", "overview")
        }
    }

    func menuDidClose(_ menu: NSMenu) { item?.menu = nil }

    func menu() -> NSMenu {
        let state = model.state
        let menu = NSMenu()
        menu.delegate = self
        menu.autoenablesItems = false
        let count = state.accounts.filter(\.online).count
        let summary = state.live ? "已登录 \(count) / \(state.accounts.count) 个账号" : "演示模式"
        menu.addItem(withTitle: "ASFManager · " + summary, action: nil, keyEquivalent: "").isEnabled = false
        menu.addItem(.separator())
        func add(_ text: String, _ symbol: String, _ command: String) {
            let action = menu.addItem(withTitle: text, action: #selector(choose(_:)), keyEquivalent: "")
            action.target = self
            action.representedObject = command
            action.image = NSImage(systemSymbolName: symbol, accessibilityDescription: nil)
            action.isEnabled = command == "overview" || state.asf?.closing != true
        }
        add("显示主界面", "macwindow", "overview")
        add("每日计划", "calendar", "plans")
        add("设置…", "gearshape", "settings")
        menu.addItem(.separator())
        add("退出 ASFManager", "power", "quit")
        return menu
    }

    @objc private func choose(_ sender: NSMenuItem) {
        if let action = sender.representedObject as? String {
            NSApp.activate()
            model.send("reveal", action)
        }
    }
}
