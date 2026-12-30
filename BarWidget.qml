pragma ComponentBehavior: Bound

import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// The panel only paints and asks: every decision about what may be removed
// lives in bin/dustpan.
BarWidget {
  id: root
  moduleName: "io.github.omar-sv88.dustpan"

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  property bool popupOpen: false
  property string screen: "home"  // home, pick, confirm, apps, disk, memory, care, settings
  property var status: null       // disk, memory and the stored scan
  property var plan: null
  property var picked: ({})      // target id -> { item key: true }
  property var result: null
  property string error: ""
  property string notice: ""
  property string waitingFor: "" // plan id running in a terminal
  property real now: Date.now()

  readonly property string cli: decodeURIComponent(
    Qt.resolvedUrl("bin/dustpan").toString().replace(/^file:\/\//, ""))
  readonly property string stateDir: (Quickshell.env("XDG_STATE_HOME") || Quickshell.env("HOME") + "/.local/state") + "/dustpan"
  readonly property bool scanning: scanProc.running
  readonly property bool busy: scanProc.running || selectProc.running || applyProc.running || undoProc.running
  // A scan is only good for cleaning while its plan is still valid.
  readonly property bool fresh: plan !== null && now / 1000 - plan.created < 3500
  readonly property var targets: plan ? plan.targets : []
  readonly property var pickedTargets: targets.filter(function(t) { return count(t) > 0 })
  readonly property real pickedBytes: {
    var total = 0
    for (var i = 0; i < targets.length; i++) total += sizeOf(targets[i])
    return total
  }
  readonly property bool needsSudo: pickedTargets.some(function(t) { return t.sudo })
  readonly property bool hasPermanent: pickedTargets.some(function(t) { return t.tier !== "personal" })
  readonly property bool hasTrash: pickedTargets.some(function(t) { return t.tier === "personal" })
  readonly property var views: ({ home: homeView, pick: pickView, confirm: confirmView, apps: appsView,
    disk: diskView, memory: memoryView, care: careView, settings: settingsView })

  readonly property bool opened: popupOpen
  function open() {
    popupOpen = true
    now = Date.now()
    error = ""
    screen = "home"
    refresh()
  }
  function close() { popupOpen = false }
  function toggle() { popupOpen ? close() : open() }

  // Reads what is already known. Looking for things to clean is always asked for.
  function refresh() {
    if (!statusProc.running && !busy) statusProc.running = true
  }

  function t(key) { return strings.t(key) }

  function go(name) {
    if (!views[name]) return
    error = ""
    notice = ""
    screen = name
    if (name === "home") refresh()
    else if (views[name].load) views[name].load()
    if (name !== "apps") keys.forceActiveFocus()
  }

  function back() {
    if (screen === "apps" && appsView.dismiss()) return
    if (screen === "confirm" || screen === "home") {
      if (screen === "home") close()
      else go("home")
      return
    }
    go("home")
  }

  function human(bytes) {
    if (bytes < 0) return "?"
    var units = ["B", "KiB", "MiB", "GiB", "TiB"]
    var i = bytes > 0 ? Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1) : 0
    return Commons.I18n.formatNumber(bytes / Math.pow(1024, i), i === 0 ? 0 : 1) + " " + units[i]
  }

  function age() {
    if (!plan) return ""
    var minutes = Math.max(0, Math.floor((now / 1000 - plan.created) / 60))
    if (minutes < 1) return t("age.now")
    if (minutes < 60) return t("age.minutes").arg(minutes)
    if (minutes < 48 * 60) return t("age.hours").arg(Math.floor(minutes / 60))
    return t("age.days").arg(Math.floor(minutes / 1440))
  }

  function label(target) {
    var key = "target." + target.id
    var text = strings.t(key)
    return text === key ? target.label : text
  }

  function isPicked(id, key) { return picked[id] !== undefined && picked[id][key] === true }
  function count(target) { return picked[target.id] === undefined ? 0 : Object.keys(picked[target.id]).length }

  function sizeOf(target) {
    var mine = 0
    for (var i = 0; i < target.items.length; i++)
      if (isPicked(target.id, target.items[i].key)) mine += Math.max(0, target.items[i].bytes)
    return Math.min(mine, target.bytes) // items may share data
  }

  function setItems(target, keys_, on) {
    var next = Object.assign({}, picked)
    var mine = Object.assign({}, next[target.id] || {})
    for (var i = 0; i < keys_.length; i++) {
      if (on) mine[keys_[i]] = true
      else delete mine[keys_[i]]
    }
    next[target.id] = mine
    picked = next
  }

  function toggleTarget(target) {
    setItems(target, target.items.map(function(i) { return i.key }), count(target) === 0)
  }

  // Anything that needs sudo happens where the user can read it. The terminal
  // gets a command name and a validated plan id, nothing else.
  function runInTerminal(command, planId) {
    if (!/^[0-9a-f]{16}$/.test(planId)) return
    result = null
    waitingFor = planId
    Quickshell.execDetached(["omarchy-launch-floating-terminal-with-presentation",
                             Util.shellQuote(cli) + " " + command + " " + planId])
    popupOpen = false
  }

  // Only a job name from the CLI's fixed list reaches the terminal.
  function runJob(task) {
    if (!/^[a-z]+$/.test(task)) return
    Quickshell.execDetached(["omarchy-launch-floating-terminal-with-presentation",
                             Util.shellQuote(cli) + " maintain " + task])
    popupOpen = false
  }

  function scan() {
    if (busy) return
    error = ""
    result = null
    scanProc.running = true
  }

  // A new scan brings its own ticks; the same one keeps the user's.
  function use(found) {
    if (!found) { plan = null; picked = ({}); return }
    if (plan && plan.id === found.id) { plan = found; return }
    var next = {}
    for (var i = 0; i < found.targets.length; i++) {
      var target = found.targets[i]
      if (!target.selected) continue
      next[target.id] = {}
      for (var j = 0; j < target.items.length; j++) next[target.id][target.items[j].key] = true
    }
    picked = next
    plan = found
  }

  function answer(text, fallback) {
    try {
      var value = JSON.parse(text)
      if (value && value.ok === false) { error = value.error; return null }
      return value
    } catch (e) {
      error = t(fallback)
      return null
    }
  }

  // Exclusions only ever narrow what gets removed, so one click is enough.
  function exclude(value) {
    if (busy || excludeProc.running) return
    excludeProc.command = [cli, "exclude", "add", value, "--json"]
    excludeProc.running = true
  }

  function remember() {
    if (!plan || busy) return
    var whole = targets.filter(function(t) {
      return !t.perItem && t.items.length > 0 && count(t) === t.items.length
    }).map(function(t) { return t.id })
    rememberProc.command = [cli, "remember", "--plan", plan.id, "--only", whole.join(","), "--json"]
    rememberProc.running = true
  }

  // What the button is about to do, one line per target.
  function preview() {
    return pickedTargets.map(function(target) {
      return {
        name: label(target),
        detail: t(target.tier === "personal" ? "preview.trash" : "preview.delete").arg(count(target)),
        size: human(sizeOf(target))
      }
    })
  }

  function clean() {
    if (!fresh || busy || pickedTargets.length === 0) return
    result = null
    var args = [cli, "select", plan.id, "--json"]
    for (var i = 0; i < pickedTargets.length; i++) {
      var id = pickedTargets[i].id
      var chosen = Object.keys(picked[id])
      for (var j = 0; j < chosen.length; j++) args.push("--item", id + "=" + chosen[j])
    }
    selectProc.command = args
    selectProc.running = true
  }

  function runSelected(text) {
    if (!answer(text, "error.clean")) return
    if (needsSudo) {
      runInTerminal("apply", plan.id)
    } else {
      applyProc.command = [cli, "apply", plan.id, "--yes", "--json"]
      applyProc.running = true
      go("home")
    }
  }

  function acceptResult(text) {
    var record = answer(text, "error.clean")
    if (!record || record.cancelled) return
    result = record
    plan = null
    picked = ({})
    Qt.callLater(refresh)
  }

  function resultText() {
    if (!result) return ""
    var first = result.targets[0]
    var lines = first && first.label.indexOf("Uninstall ") === 0
      ? [t(first.removed ? "result.uninstalled" : "result.notUninstalled").arg(first.label.slice(10))]
      : [t("result.removed").arg(human(result.estimatedBytes)).arg(human(Math.max(0, result.freedBytes)))]
    if (result.trashedBytes > 0) lines.push(t("result.trashed").arg(human(result.trashedBytes)))
    var skipped = 0, failed = 0
    for (var i = 0; i < result.targets.length; i++) {
      skipped += result.targets[i].skipped.length
      failed += result.targets[i].failed.length
    }
    if (skipped > 0) lines.push(t("result.skipped").arg(skipped))
    if (failed > 0) lines.push(t("result.failed").arg(failed))
    return lines.join("\n")
  }

  function undo(id) {
    if (busy) return
    undoProc.command = [cli, "undo", id, "--json"]
    undoProc.running = true
  }

  // On a left or right bar the widget is as wide as the bar and one icon tall.
  implicitWidth: root.vertical ? root.barSize : button.implicitWidth
  implicitHeight: root.vertical ? button.implicitHeight : root.barSize

  // The low space warning needs the figures before the panel is ever opened.
  Component.onCompleted: refresh()

  Process {
    id: statusProc
    command: [root.cli, "status", "--json"]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        var value = root.answer(text, "error.scan")
        if (!value) return
        root.status = value
        root.now = Date.now()
        root.use(value.scan)
      }
    }
  }
  Process {
    id: scanProc
    command: ["nice", "-n", "19", "ionice", "-c", "3", root.cli, "scan", "--json"]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        var found = root.answer(text, "error.scan")
        if (!found) return
        root.now = Date.now()
        root.use(found)
        if (found.errors.length > 0) root.error = found.errors.join("\n")
        Qt.callLater(root.refresh)
      }
    }
  }
  Process {
    id: selectProc
    stdout: StdioCollector { waitForEnd: true; onStreamFinished: root.runSelected(text) }
  }
  Process {
    id: applyProc
    stdout: StdioCollector { waitForEnd: true; onStreamFinished: root.acceptResult(text) }
  }
  Process {
    id: undoProc
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: { root.answer(text, "error.clean"); root.result = null; Qt.callLater(root.refresh) }
    }
  }
  Process {
    id: excludeProc
    stdout: StdioCollector { waitForEnd: true; onStreamFinished: { root.answer(text, "error.more"); Qt.callLater(root.refresh) } }
  }
  Process {
    id: rememberProc
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: { if (root.answer(text, "error.clean")) root.notice = root.t("remember.done") }
    }
  }

  // A cleanup that ran in a terminal reports back through this file.
  FileView {
    id: lastResult
    path: root.stateDir + "/last-result.json"
    printErrors: false
    onLoaded: {
      if (root.waitingFor === "") return
      try {
        if (JSON.parse(text()).id !== root.waitingFor) return
      } catch (e) { return }
      var contents = text()
      root.waitingFor = ""
      root.acceptResult(contents)
    }
  }
  // Polled only while waiting: the file may not exist yet.
  Timer {
    interval: 2000
    repeat: true
    running: root.waitingFor !== ""
    onTriggered: lastResult.reload()
  }
  Timer {
    interval: 30000
    repeat: true
    running: root.popupOpen
    onTriggered: root.now = Date.now()
  }

  IpcHandler {
    target: "io.github.omar-sv88.dustpan"
    // Nothing here removes anything.
    function open(): void { root.open() }
    function close(): void { root.close() }
    function toggle(): void { root.toggle() }
    function scan(): void { root.scan() }
    function show(screen: string): void {
      if (["home", "pick", "apps", "disk", "memory", "care", "settings"].indexOf(screen) < 0) return
      root.open()
      root.go(screen)
    }
  }

  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    active: root.status !== null && root.status.freeBytes < root.status.floorBytes
    tooltipText: active ? root.t("lowSpace") : "Dustpan"
    onPressed: function(b) { root.toggle() }
    iconComponent: Component {
      Logo {
        small: true
        color: button.active ? button.activeColor : button.foreground
      }
    }
  }

  KeyboardPanel {
    id: popup
    anchorItem: button
    bar: root.bar
    owner: root
    open: root.popupOpen
    focusTarget: keys
    contentWidth: popup.fittedContentWidth(Style.space(420))
    contentHeight: popup.fittedContentHeight(header.implicitHeight + Style.space(10)
      + (message.visible ? message.implicitHeight + Style.space(6) : 0)
      + root.views[root.screen].implicitHeight)

    FocusScope {
      id: keys
      anchors.fill: parent
      focus: true
      // Keys the search box ignores bubble up to here.
      Keys.onEscapePressed: root.back()

      Item {
        id: header
        width: parent.width
        // The home screen carries the brand; the others just say where you are.
        implicitHeight: root.screen === "home" ? Style.space(48) : Style.space(30)
        height: implicitHeight

        Row {
          anchors.left: parent.left
          anchors.verticalCenter: parent.verticalCenter
          visible: root.screen === "home"
          spacing: Style.space(10)

          Logo {
            anchors.verticalCenter: parent.verticalCenter
            width: Style.space(38)
            height: width
            color: Commons.Color.accent
          }
          Column {
            anchors.verticalCenter: parent.verticalCenter
            Txt { text: "Dustpan"; font.pixelSize: Style.font.title; font.bold: true; font.letterSpacing: 1 }
            Txt { text: root.t("home.tagline"); opacity: 0.6; font.pixelSize: Style.font.caption }
          }
        }

        Icon {
          id: backButton
          anchors.left: parent.left
          anchors.verticalCenter: parent.verticalCenter
          visible: root.screen !== "home"
          width: visible ? implicitWidth : 0
          iconText: Commons.I18n.rightToLeft ? "󰅂" : "󰅁"
          onClicked: root.back()
        }
        Txt {
          anchors.left: backButton.right
          anchors.leftMargin: Style.space(6)
          anchors.verticalCenter: parent.verticalCenter
          visible: root.screen !== "home"
          font.pixelSize: Style.font.subtitle
          font.bold: true
          text: root.screen === "home" ? "" : root.t("title." + root.screen)
        }
        Icon {
          anchors.right: parent.right
          anchors.verticalCenter: parent.verticalCenter
          visible: root.screen === "home"
          iconText: "󰒓"
          tooltipText: root.t("title.settings")
          onClicked: root.go("settings")
        }
      }
      Txt {
        id: message
        anchors.top: header.bottom
        anchors.topMargin: Style.space(6)
        width: parent.width
        wrapMode: Text.Wrap
        visible: text !== ""
        color: root.error !== "" && root.bar ? root.bar.urgent : Commons.Color.popups.text
        font.pixelSize: Style.font.bodySmall
        text: root.error !== "" ? root.error : root.notice
      }

      Item {
        anchors.top: message.visible ? message.bottom : header.bottom
        anchors.topMargin: Style.space(10)
        anchors.bottom: parent.bottom
        width: parent.width

        Flickable {
          anchors.fill: parent
          visible: root.screen === "home" || root.screen === "confirm" || root.screen === "care"
          clip: true
          contentHeight: root.views[root.screen].implicitHeight

          Home { id: homeView; panel: root; width: parent.width; visible: root.screen === "home" }
          Confirm { id: confirmView; panel: root; width: parent.width; visible: root.screen === "confirm" }
          Care { id: careView; panel: root; width: parent.width; visible: root.screen === "care" }
        }
        Pick { id: pickView; panel: root; anchors.fill: parent; visible: root.screen === "pick" }
        Apps { id: appsView; panel: root; anchors.fill: parent; visible: root.screen === "apps" }
        Disk { id: diskView; panel: root; anchors.fill: parent; visible: root.screen === "disk" }
        Memory { id: memoryView; panel: root; anchors.fill: parent; visible: root.screen === "memory" }
        Settings { id: settingsView; panel: root; anchors.fill: parent; visible: root.screen === "settings" }
      }
    }
  }
}
