// Flowtide Timer: a small native window around the timer page.
// It starts the local helper (helper.py), then shows http://127.0.0.1:47831/ in its own window.
import Cocoa
import WebKit

let port = 47831
let pageURL = URL(string: "http://127.0.0.1:\(port)/")!
let hostName = "Flowtide Timer"

final class AppDelegate: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate {
    var window: NSWindow!
    var web: WKWebView!
    var helper: Process?
    var retries = 0
    var keepOnTop: NSMenuItem?

    // Asks the helper who it is; returns the raw JSON text or "".
    func ping() -> String {
        var out = ""
        let sem = DispatchSemaphore(value: 0)
        var req = URLRequest(url: pageURL.appendingPathComponent("api/ping"))
        req.timeoutInterval = 1
        URLSession.shared.dataTask(with: req) { data, _, _ in
            if let d = data, let s = String(data: d, encoding: .utf8) { out = s }
            sem.signal()
        }.resume()
        _ = sem.wait(timeout: .now() + 1.5)
        return out
    }

    func startHelper() {
        let p = ping()
        if p.contains("\"v\": 8") && p.contains("\"host\": \"\(hostName)\"") { return }
        // An older helper (for example one started by the browser version) is replaced.
        let kill = Process()
        kill.executableURL = URL(fileURLWithPath: "/usr/bin/pkill")
        kill.arguments = ["-f", "Resources/helper.py"]
        try? kill.run(); kill.waitUntilExit()
        guard let script = Bundle.main.resourcePath.map({ $0 + "/helper.py" }) else { return }
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        proc.arguments = [script, String(port), hostName]
        proc.standardOutput = FileHandle.nullDevice
        proc.standardError = FileHandle.nullDevice
        do { try proc.run(); helper = proc } catch { NSLog("Flowtide: could not start helper: \(error)") }
    }

    func applicationDidFinishLaunching(_ note: Notification) {
        startHelper()
        let cfg = WKWebViewConfiguration()
        cfg.mediaTypesRequiringUserActionForPlayback = []   // let the end-of-session chime play
        web = WKWebView(frame: .zero, configuration: cfg)
        web.navigationDelegate = self
        web.uiDelegate = self
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 820, height: 840),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.title = hostName
        window.contentView = web
        window.minSize = NSSize(width: 380, height: 560)
        window.center()
        window.setFrameAutosaveName("FlowtideMainWindowWide")
        buildMenu()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        web.load(URLRequest(url: pageURL))
    }

    // The helper needs a moment to start: try again if the first load is refused.
    func webView(_ w: WKWebView, didFailProvisionalNavigation n: WKNavigation!, withError e: Error) {
        guard retries < 40 else { return }
        retries += 1
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) { w.load(URLRequest(url: pageURL)) }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ s: NSApplication) -> Bool { true }
    func applicationWillTerminate(_ n: Notification) { helper?.terminate() }

    @objc func toggleOnTop(_ sender: NSMenuItem) {
        let on = window.level != .floating
        window.level = on ? .floating : .normal
        sender.state = on ? .on : .off
    }
    @objc func reload(_ sender: Any?) { web.reload() }

    func buildMenu() {
        let main = NSMenu()
        func add(_ title: String, _ items: [NSMenuItem]) {
            let top = NSMenuItem(); main.addItem(top)
            let m = NSMenu(title: title); items.forEach { m.addItem($0) }; top.submenu = m
        }
        func item(_ t: String, _ sel: Selector?, _ key: String = "", _ mods: NSEvent.ModifierFlags = .command) -> NSMenuItem {
            let i = NSMenuItem(title: t, action: sel, keyEquivalent: key); i.keyEquivalentModifierMask = mods; return i
        }
        add(hostName, [item("Hide \(hostName)", #selector(NSApplication.hide(_:)), "h"),
                       NSMenuItem.separator(),
                       item("Quit \(hostName)", #selector(NSApplication.terminate(_:)), "q")])
        add("Edit", [item("Undo", Selector(("undo:")), "z"), item("Redo", Selector(("redo:")), "Z"),
                     NSMenuItem.separator(),
                     item("Cut", #selector(NSText.cut(_:)), "x"), item("Copy", #selector(NSText.copy(_:)), "c"),
                     item("Paste", #selector(NSText.paste(_:)), "v"), item("Select All", #selector(NSText.selectAll(_:)), "a")])
        let top = item("Keep on Top", #selector(toggleOnTop(_:)), "t", [.command, .shift]); top.target = self
        let rel = item("Reload", #selector(reload(_:)), "r"); rel.target = self
        add("View", [top, rel])
        add("Window", [item("Minimize", #selector(NSWindow.performMiniaturize(_:)), "m")])
        NSApp.mainMenu = main
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
