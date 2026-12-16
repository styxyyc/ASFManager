import AppKit
import SwiftUI

@MainActor
private final class Shell: NSSplitViewController, NSToolbarDelegate {
    let model: Model
    lazy var status = MenuBar(model: model)
    let add = NSToolbarItem(itemIdentifier: .init("new"))
    let check = NSToolbarItem(itemIdentifier: .init("check"))
    let toggle = NSToolbarItem(itemIdentifier: .init("sidebar"))
    let picker = NSPopUpButton()
    let upgrade = NSToolbarItem(itemIdentifier: .init("upgrade"))
    lazy var updateButton = NSButton(title: "", target: self, action: #selector(updateASF))
    weak var window: NSWindow?

    init(host: NSView, window: NSWindow, model: Model) {
        self.model = model
        self.window = window
        super.init(nibName: nil, bundle: nil)
        let sidebar = NSSplitViewItem(sidebarWithViewController: NSHostingController(rootView: Sidebar(model: model)))
        sidebar.minimumThickness = 190
        sidebar.maximumThickness = 310
        sidebar.preferredThicknessFraction = 0.2
        sidebar.canCollapse = true
        addSplitViewItem(sidebar)
        let detail = NSHostingController(rootView: Detail(model: model))
        addSplitViewItem(NSSplitViewItem(viewController: detail))
        view.frame = host.bounds
        view.autoresizingMask = [.width, .height]
        host.addSubview(view)
        let toolbar = NSToolbar(identifier: "ASFManager")
        toolbar.delegate = self
        toolbar.displayMode = .iconOnly
        window.toolbarStyle = .unified
        window.toolbar = toolbar
        window.titleVisibility = .visible
        picker.target = self
        picker.action = #selector(selectAccount)
        picker.setAccessibilityLabel("当前账号")
        update(model.state)
    }

    required init?(coder: NSCoder) { fatalError() }

    func update(_ state: Snapshot) {
        model.state = state
        status.update(state)
        let names = state.accounts.map(\.name)
        if names != picker.itemTitles {
            picker.removeAllItems()
            picker.addItems(withTitles: names)
        }
        picker.selectItem(withTitle: state.selected)
        picker.isEnabled = !names.isEmpty && state.asf?.closing != true
        if let toolbar = window?.toolbar {
            let index = toolbar.items.firstIndex { $0.itemIdentifier == upgrade.itemIdentifier }
            if let a = state.asf, !a.updateVersion.isEmpty, !a.closing {
                let busy = a.updatePercent >= 0
                updateButton.title = busy ? "下载中 \(a.updatePercent)%" : "更新 ASF"
                let symbol = busy ? "xmark.circle" : "arrow.up.circle.fill"
                updateButton.image = NSImage(systemSymbolName: symbol, accessibilityDescription: nil)
                updateButton.imagePosition = .imageLeading
                updateButton.contentTintColor = .controlAccentColor
                updateButton.toolTip = busy ? "取消下载" : "下载并安装 ASF \(a.updateVersion)"
                updateButton.isEnabled = a.allowed.contains(busy ? "cancelASF" : "installASF")
                updateButton.sizeToFit()
                if index == nil {
                    let position = toolbar.items.firstIndex { $0.itemIdentifier == .init("account") } ?? toolbar.items.count
                    toolbar.insertItem(withItemIdentifier: upgrade.itemIdentifier, at: position)
                }
            } else if let index { toolbar.removeItem(at: index) }
        }
        toggle.isEnabled = state.asf?.closing != true
        add.isEnabled = state.editable
        check.isEnabled = state.asf?.closing != true
        let appearance: NSAppearance.Name? = state.appearance == "system" ? nil : state.appearance == "dark" ? .darkAqua : .aqua
        if window?.appearance?.name != appearance {
            window?.appearance = appearance.flatMap { NSAppearance(named: $0) }
        }
    }

    @objc func updateASF() {
        guard let a = model.state.asf, !a.closing else { return }
        model.send(a.updatePercent < 0 ? "installASF" : "cancelASF")
    }

    @objc func selectAccount() {
        if let name = picker.titleOfSelectedItem { model.select(name) }
    }

    @objc func performItem(_ sender: NSToolbarItem) {
        switch sender.itemIdentifier {
        case toggle.itemIdentifier: toggleSidebar(nil)
        case add.itemIdentifier: model.send("new")
        case check.itemIdentifier: model.send("check")
        default: break
        }
    }

    func toolbarAllowedItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] {
        [toggle.itemIdentifier, .sidebarTrackingSeparator, .flexibleSpace, upgrade.itemIdentifier, .init("account"), check.itemIdentifier, add.itemIdentifier]
    }

    func toolbarDefaultItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] {
        toolbarAllowedItemIdentifiers(toolbar).filter { $0 != upgrade.itemIdentifier }
    }

    func toolbar(_ toolbar: NSToolbar, itemForItemIdentifier id: NSToolbarItem.Identifier,
                 willBeInsertedIntoToolbar flag: Bool) -> NSToolbarItem? {
        let item: NSToolbarItem
        switch id {
        case toggle.itemIdentifier:
            item = toggle
            item.label = "切换侧栏"
            item.image = NSImage(systemSymbolName: "sidebar.left", accessibilityDescription: item.label)
        case add.itemIdentifier:
            item = add
            item.label = "新建计划"
            item.image = NSImage(systemSymbolName: "plus", accessibilityDescription: item.label)
            if #available(macOS 26, *) { item.style = .prominent }
        case check.itemIdentifier:
            item = check
            item.label = "立即检查计划"
            item.image = NSImage(systemSymbolName: "arrow.clockwise", accessibilityDescription: item.label)
        case upgrade.itemIdentifier:
            upgrade.label = "更新 ASF"
            upgrade.view = updateButton
            upgrade.visibilityPriority = .high
            upgrade.autovalidates = false
            return upgrade
        case .init("account"):
            item = NSToolbarItem(itemIdentifier: id)
            item.label = "当前账号"
            item.view = picker
            return item
        default: return nil
        }
        item.autovalidates = false
        item.toolTip = item.label
        item.target = self
        item.action = #selector(performItem)
        item.isBordered = true
        return item
    }
}

// Qt retains ownership of the NSWindow and its close delegate, including stop confirmation.
@MainActor private var shell: Shell?

@MainActor @_cdecl("asfmanager_mount")
public func mount(_ pointer: UnsafeMutableRawPointer, _ callback: @escaping Callback, _ json: UnsafePointer<CChar>) -> Bool {
    let host = Unmanaged<NSView>.fromOpaque(pointer).takeUnretainedValue()
    guard let window = host.window, let state = Snapshot.read(json) else { return false }
    shell = Shell(host: host, window: window, model: Model(state, callback))
    return true
}

@MainActor @_cdecl("asfmanager_update")
public func update(_ json: UnsafePointer<CChar>) {
    if let state = Snapshot.read(json) { shell?.update(state) }
}

@MainActor @_cdecl("asfmanager_navigate")
public func navigate(_ page: Int32) {
    guard let shell else { return }
    guard shell.model.state.asf?.closing != true else { return }
    if page == 2 { shell.model.settings(.general) }
    else if let target = Page(rawValue: Int(page)) { shell.model.page = target }
    else if page == 3 { shell.toggleSidebar(nil) }
    else if page == 4 { shell.model.send("new") }
}

@MainActor @_cdecl("asfmanager_menu_available")
public func menuAvailable() -> Bool { shell?.status.available ?? false }

@MainActor @_cdecl("asfmanager_dock_visible")
public func dockVisible() -> Bool { NSApp.activationPolicy() == .regular }

// Give unbundled development windows an identity before Qt registers with the Dock.
@MainActor @_cdecl("asfmanager_prepare_source")
public func prepareSource(_ icon: UnsafePointer<CChar>) {
    ProcessInfo.processInfo.processName = "ASFManager"
    let app = NSApplication.shared
    if let image = NSImage(contentsOfFile: String(cString: icon)) { app.applicationIconImage = image }
}

// A background executor may still be unwinding after Qt closes its last window.
@MainActor @_cdecl("asfmanager_finish")
public func finish() {
    shell?.status.finish()
    NSApp.setActivationPolicy(.accessory)
}
