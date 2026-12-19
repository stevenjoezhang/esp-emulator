import AppKit
import CoreBluetooth
import CoreImage

final class Bridge: NSObject, NSApplicationDelegate, CBPeripheralManagerDelegate {
  var ble: CBPeripheralManager!
  var window: NSWindow!
  let title = NSTextField(labelWithString: "Starting ESP32…")
  let status = NSTextField(labelWithString: "Waiting for Bluetooth")
  let image = NSImageView()
  let proc = Process(), input = Pipe(), output = Pipe()
  var service: CBMutableService?
  var name = "", labels = [String: String]()
  var adding = false
  var pending = [CBATTRequest]()
  var cache = [String: Data]()
  func log(_ text: String) {
    status.stringValue = text
    FileHandle.standardError.write(Data((text + "\n").utf8))
  }
  func applicationDidFinishLaunching(_ notification: Notification) {
    window = NSWindow(
      contentRect: NSRect(x: 0, y: 0, width: 490, height: 475),
      styleMask: [.titled, .closable, .miniaturizable], backing: .buffered, defer: false)
    window.title = "NeoBridge · ESP32 emulator"
    window.isReleasedWhenClosed = false
    let note = NSTextField(labelWithString: "Virtual Wi-Fi only     NeoLab   /   NeoLab1234")
    title.font = .boldSystemFont(ofSize: 20)
    note.font = .monospacedSystemFont(ofSize: 15, weight: .medium)
    let stack = NSStackView(views: [title, image, note, status])
    stack.orientation = .vertical
    stack.spacing = 15
    stack.frame = NSRect(x: 10, y: 16, width: 470, height: 443)
    image.widthAnchor.constraint(equalToConstant: 310).isActive = true
    image.heightAnchor.constraint(equalToConstant: 310).isActive = true
    window.contentView!.addSubview(stack)
    window.center()
    window.makeKeyAndOrderFront(nil)
    NSApp.activate(ignoringOtherApps: true)
    ble = CBPeripheralManager(delegate: self, queue: nil)
    let folder = Bundle.main.bundleURL.deletingLastPathComponent()
    proc.currentDirectoryURL = folder
    proc.executableURL = folder.appendingPathComponent(".venv/bin/python")
    proc.arguments = [folder.appendingPathComponent("bridge.py").path]
    proc.standardInput = input
    proc.standardOutput = output
    do { try proc.run() } catch {
      log("Startup failed \(error)")
      return
    }
    DispatchQueue.global().async {
      var buffer = Data()
      while true {
        let data = self.output.fileHandleForReading.availableData
        if data.isEmpty { break }
        buffer.append(data)
        while let i = buffer.firstIndex(of: 10) {
          let line = Data(buffer[..<i])
          buffer.removeSubrange(...i)
          if let obj = try? JSONSerialization.jsonObject(with: line) as? [String: Any] {
            DispatchQueue.main.async { self.receive(obj) }
          }
        }
      }
      DispatchQueue.main.async {
        self.ble.stopAdvertising()
        self.log("Bridge stopped. Close and relaunch.")
      }
    }
    DispatchQueue.main.asyncAfter(deadline: .now() + 1700) { NSApp.terminate(nil) }
  }
  func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
  func applicationWillTerminate(_ notification: Notification) {
    if ble.state == .poweredOn {
      ble.stopAdvertising()
      ble.removeAllServices()
    }
    input.fileHandleForWriting.closeFile()
  }
  func receive(_ m: [String: Any]) {
    if let text = m["status"] as? String {
      if text.hasPrefix("Flash restored") { title.stringValue = "Provisioned · Flash restored" }
      if text == "Provisioning stopped" {
        ble.stopAdvertising()
        ble.removeAllServices()
        service = nil
        image.image = nil
        title.stringValue = "Provisioning ended · Emulator running"
        cache.removeAll()
      }
      log(text)
      return
    }
    if let uuid = m["service"] as? String, let qr = m["qr"] as? String,
      let endpoints = m["chars"] as? [String: String]
    {
      labels = endpoints
      let original = String(qr.dropFirst(3).prefix(while: { $0 != "|" }))
      // Fit the complete name alongside the 128-bit service UUID.
      name = "PROV_" + original.suffix(3)
      let localQR = qr.replacingOccurrences(of: "NP:" + original + "|", with: "NP:" + name + "|")
      title.stringValue = name
      let filter = CIFilter(
        name: "CIQRCodeGenerator",
        parameters: ["inputMessage": Data(localQR.utf8), "inputCorrectionLevel": "M"])!
      let ci = filter.outputImage!.transformed(by: CGAffineTransform(scaleX: 9, y: 9))
      let cg = CIContext().createCGImage(ci, from: ci.extent)!
      image.image = NSImage(cgImage: cg, size: NSSize(width: cg.width, height: cg.height))
      image.wantsLayer = true
      image.layer?.backgroundColor = NSColor.white.cgColor
      let s = CBMutableService(type: CBUUID(string: uuid), primary: true)
      s.characteristics = endpoints.keys.sorted().map { k in
        let ch = CBMutableCharacteristic(
          type: CBUUID(string: k), properties: [.read, .write], value: nil,
          permissions: [.readable, .writeable])
        ch.descriptors = [
          CBMutableDescriptor(type: CBUUID(string: "2901"), value: endpoints[k]! as NSString)
        ]
        return ch
      }
      service = s
      log("Found \(labels.count) endpoints · Bluetooth state \(ble.state.rawValue)")
      advertise()
      return
    }
    guard !pending.isEmpty else { return }
    let req = pending.removeFirst()
    guard m["ok"] as? Bool == true else {
      log("Forwarding failed")
      ble.respond(to: req, withResult: .unlikelyError)
      return
    }
    if let raw = m["data"] as? String, let data = Data(base64Encoded: raw) {
      cache[req.characteristic.uuid.uuidString] = data
      respond(req, data)
    } else {
      ble.respond(to: req, withResult: .success)
    }
  }
  func advertise() {
    guard ble.state == .poweredOn, let s = service, !adding else { return }
    adding = true
    ble.add(s)
  }
  func peripheralManagerDidUpdateState(_ peripheral: CBPeripheralManager) {
    log("Bluetooth state \(peripheral.state.rawValue)")
    if peripheral.state != .poweredOn { adding = false }
    advertise()
  }
  func peripheralManager(
    _ peripheral: CBPeripheralManager, didAdd service: CBService, error: Error?
  ) {
    if let e = error {
      log(e.localizedDescription)
      return
    }
    ble.startAdvertising([
      CBAdvertisementDataLocalNameKey: name, CBAdvertisementDataServiceUUIDsKey: [service.uuid],
    ])
  }
  func peripheralManagerDidStartAdvertising(_ peripheral: CBPeripheralManager, error: Error?) {
    log(error?.localizedDescription ?? "Advertising \(name) · Scan in RainMaker Home")
  }
  func forward(_ req: CBATTRequest, _ bytes: Data?) {
    let key = req.characteristic.uuid.uuidString
    guard let label = labels[key], proc.isRunning, pending.count < 16 else {
      ble.respond(to: req, withResult: .unlikelyError)
      return
    }
    var obj = ["id": key]
    if let data = bytes {
      obj["write"] = data.base64EncodedString()
      cache.removeValue(forKey: key)
    }
    log((bytes == nil ? "Read " : "Write ") + label)
    pending.append(req)
    var json = try! JSONSerialization.data(withJSONObject: obj)
    json.append(10)
    input.fileHandleForWriting.write(json)
  }
  func respond(_ req: CBATTRequest, _ data: Data) {
    guard req.offset <= data.count else {
      ble.respond(to: req, withResult: .invalidOffset)
      return
    }
    req.value = Data(data.dropFirst(req.offset))
    ble.respond(to: req, withResult: .success)
  }
  func peripheralManager(_ peripheral: CBPeripheralManager, didReceiveRead request: CBATTRequest) {
    if request.offset > 0, let value = cache[request.characteristic.uuid.uuidString] {
      respond(request, value)
    } else {
      forward(request, nil)
    }
  }
  func peripheralManager(
    _ peripheral: CBPeripheralManager, didReceiveWrite requests: [CBATTRequest]
  ) {
    guard let first = requests.first else { return }
    var data = Data()
    for r in requests {
      guard r.characteristic.uuid == first.characteristic.uuid, r.offset == data.count,
        let chunk = r.value
      else {
        ble.respond(to: first, withResult: .invalidOffset)
        return
      }
      data.append(chunk)
    }
    forward(first, data)
  }
}
let app = NSApplication.shared
let bridge = Bridge()
app.setActivationPolicy(.regular)
app.delegate = bridge
app.run()
