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
  property var plan: null
  property var picked: ({})      // target id -> { item key: true }
  property var expanded: ({})    // target id -> true
  property var result: null
  property string error: ""
  property bool confirming: false
  property string waitingFor: "" // plan id running in a terminal
  property real scannedAt: 0
  property string tab: "clean"
  property string notice: ""
  readonly property Item page: tab === "uninstall" ? uninstaller : tab === "memory" ? memoryView : tab === "more" ? moreView : tab === "disk" ? diskView : maintainView

  readonly property string cli: decodeURIComponent(
    Qt.resolvedUrl("bin/dustpan").toString().replace(/^file:\/\//, ""))
  readonly property string stateDir: (Quickshell.env("XDG_STATE_HOME") || Quickshell.env("HOME") + "/.local/state") + "/dustpan"
  readonly property bool busy: scanProc.running || selectProc.running || applyProc.running || undoProc.running || uninstaller.busy || memoryView.busy || maintainView.busy || moreView.busy || rememberProc.running
  readonly property color fg: Commons.Color.popups.text
  readonly property color dim: Util.alpha(fg, 0.62)
  readonly property var targets: plan ? plan.targets : []
  readonly property var pickedTargets: targets.filter(function(t) { return count(t) > 0 })
  readonly property real pickedBytes: {
    var total = 0
    for (var i = 0; i < targets.length; i++) {
      var mine = 0
      for (var j = 0; j < targets[i].items.length; j++)
        if (isPicked(targets[i].id, targets[i].items[j].key)) mine += Math.max(0, targets[i].items[j].bytes)
      total += Math.min(mine, targets[i].bytes) // items may share data
    }
    return total
  }
  readonly property bool needsSudo: pickedTargets.some(function(t) { return t.sudo })
  readonly property bool hasPermanent: pickedTargets.some(function(t) { return t.tier !== "personal" })
  readonly property bool hasTrash: pickedTargets.some(function(t) { return t.tier === "personal" })

  readonly property bool opened: popupOpen
  function open() {
    popupOpen = true
    if (!busy && waitingFor === "" && Date.now() - scannedAt > 60000) scan()
  }
  function close() { popupOpen = false; confirming = false }
  function toggle() { popupOpen ? close() : open() }

  function human(bytes) {
    if (bytes < 0) return "?"
    var units = ["B", "KiB", "MiB", "GiB", "TiB"]
    var i = bytes > 0 ? Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1) : 0
    return Commons.I18n.formatNumber(bytes / Math.pow(1024, i), i === 0 ? 0 : 1) + " " + units[i]
  }

  function label(target) {
    var key = "target." + target.id
    var text = strings.t(key)
    return text === key ? target.label : text
  }

  function isPicked(id, key) { return picked[id] !== undefined && picked[id][key] === true }
  function count(target) { return picked[target.id] === undefined ? 0 : Object.keys(picked[target.id]).length }

  function setItems(target, keys, on) {
    var next = Object.assign({}, picked)
    var mine = Object.assign({}, next[target.id] || {})
    for (var i = 0; i < keys.length; i++) {
      if (on) mine[keys[i]] = true
      else delete mine[keys[i]]
    }
    next[target.id] = mine
    picked = next
    confirming = false
  }

  function toggleTarget(target) {
    // Personal files and unknown folders are chosen one by one.
    if (target.perItem) { toggleExpanded(target.id); return }
    setItems(target, target.items.map(function(i) { return i.key }), count(target) === 0)
  }

  function toggleExpanded(id) {
    var next = Object.assign({}, expanded)
    next[id] = !next[id]
    expanded = next
  }

  function showTab(name) {
    tab = name
    error = ""
    confirming = false
    notice = ""
    if (name === "uninstall") { uninstaller.back(); uninstaller.load() }
    else if (name === "memory") memoryView.load()
    else if (name === "maintain") maintainView.load()
    else if (name === "more") moreView.load()
    else if (name === "disk") diskView.load()
    else if (!busy && waitingFor === "" && Date.now() - scannedAt > 60000) scan()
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
    notice = ""
    confirming = false
    scanProc.running = true
  }

  function acceptScan(text) {
    try {
      var found = JSON.parse(text)
      if (found.ok === false) { error = found.error; return }
      var next = {}
      for (var i = 0; i < found.targets.length; i++) {
        var target = found.targets[i]
        if (!target.selected) continue
        next[target.id] = {}
        for (var j = 0; j < target.items.length; j++) next[target.id][target.items[j].key] = true
      }
      picked = next
      plan = found
      scannedAt = Date.now()
    } catch (e) {
      error = strings.t("error.scan")
    }
  }

  // Exclusions only ever narrow what gets removed, so one click is enough.
  function exclude(value) {
    if (busy) return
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
    return pickedTargets.map(function(t) {
      var size = 0
      for (var i = 0; i < t.items.length; i++)
        if (isPicked(t.id, t.items[i].key)) size += Math.max(0, t.items[i].bytes)
      return strings.t(t.tier === "personal" ? "preview.trash" : "preview.delete")
        .arg(label(t)).arg(count(t)).arg(human(Math.min(size, t.bytes)))
    }).join("\n")
  }

  function clean() {
    if (!plan || busy || pickedTargets.length === 0) return
    if (!confirming) { confirming = true; return }
    confirming = false
    result = null
    var args = [cli, "select", plan.id, "--json"]
    for (var i = 0; i < pickedTargets.length; i++) {
      var id = pickedTargets[i].id
      var keys = Object.keys(picked[id])
      for (var j = 0; j < keys.length; j++) args.push("--item", id + "=" + keys[j])
    }
    selectProc.command = args
    selectProc.running = true
  }

  function runSelected(text) {
    var answer
    try { answer = JSON.parse(text) } catch (e) { error = strings.t("error.clean"); return }
    if (answer.ok === false) { error = answer.error; return }
    if (needsSudo) {
      runInTerminal("apply", plan.id)
    } else {
      applyProc.command = [cli, "apply", plan.id, "--yes", "--json"]
      applyProc.running = true
    }
  }

  function acceptResult(text) {
    var record
    try { record = JSON.parse(text) } catch (e) { error = strings.t("error.clean"); return }
    if (record.ok === false) { error = record.error; return }
    if (record.cancelled) return
    result = record
    plan = null
    picked = ({})
    scannedAt = 0
    Qt.callLater(scan)
    if (tab === "uninstall") Qt.callLater(uninstaller.load)
  }

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  Process {
    id: scanProc
    command: ["nice", "-n", "19", "ionice", "-c", "3", root.cli, "scan", "--json"]
    stdout: StdioCollector { waitForEnd: true; onStreamFinished: root.acceptScan(text) }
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
      onStreamFinished: {
        root.result = null
        root.scannedAt = 0
        Qt.callLater(root.scan)
        if (root.tab === "uninstall") Qt.callLater(uninstaller.load)
      }
    }
  }

  Process {
    id: excludeProc
    stdout: StdioCollector { waitForEnd: true; onStreamFinished: Qt.callLater(root.scan) }
  }
  Process {
    id: rememberProc
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        try {
          var answer = JSON.parse(text)
          if (answer.ok === false) root.error = answer.error
          else root.notice = strings.t("remember.done")
        } catch (e) { root.error = strings.t("error.clean") }
      }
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
      root.waitingFor = ""
      root.acceptResult(text())
    }
  }
  // Polled only while waiting: the file may not exist yet. A terminal that was
  // cancelled never writes it, and "Scan again" stops the wait.
  Timer {
    interval: 2000
    repeat: true
    running: root.waitingFor !== ""
    onTriggered: lastResult.reload()
  }

  IpcHandler {
    target: "io.github.omar-sv88.dustpan"
    // Nothing here removes anything.
    function open(): void { root.open() }
    function close(): void { root.close() }
    function toggle(): void { root.toggle() }
    function scan(): void { root.scan() }
    function show(tab: string): void {
      if (["clean", "uninstall", "memory", "disk", "maintain", "more"].indexOf(tab) < 0) return
      root.open()
      root.showTab(tab)
    }
  }

  WidgetButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: "󰃢"
    active: root.plan !== null && root.plan.freeBytes < root.plan.updateFloorBytes
    tooltipText: active ? strings.t("lowSpace") : "Dustpan"
    onPressed: function(b) { if (b === Qt.RightButton) { root.open(); root.scan() } else root.toggle() }
  }

  component Label: Text {
    textFormat: Text.PlainText
    color: root.fg
    font.family: Style.font.family
    font.pixelSize: Style.font.body
  }

  component Box: Label {
    property bool on: false
    property bool partial: false
    text: partial ? "󰡖" : on ? "󰄲" : "󰄱"
    color: on || partial ? Commons.Color.accent : root.dim
    font.pixelSize: Style.font.icon
  }

  PopupCard {
    id: popup
    anchorItem: button
    bar: root.bar
    owner: root
    open: root.popupOpen
    contentWidth: popup.fittedContentWidth(Style.space(540))
    contentHeight: popup.fittedContentHeight(header.implicitHeight + Style.space(24)
      + (root.tab === "clean" ? list.contentHeight + footer.implicitHeight : root.page.implicitHeight))

    Item {
      anchors.fill: parent

      Column {
        id: header
        width: parent.width
        spacing: Style.space(4)

        Label { text: "Dustpan"; font.pixelSize: Style.font.subtitle; font.bold: true }
        Row {
          spacing: Style.space(8)
          Repeater {
            model: ["clean", "uninstall", "memory", "disk", "maintain", "more"]
            Button {
              required property string modelData
              text: strings.t("tab." + modelData)
              foreground: root.fg
              bordered: true
              selected: root.tab === modelData
              onClicked: root.showTab(modelData)
            }
          }
        }
        Label {
          width: parent.width
          wrapMode: Text.Wrap
          color: root.dim
          font.pixelSize: Style.font.bodySmall
          visible: text !== ""
          text: root.tab === "uninstall"
              ? (root.waitingFor !== "" ? strings.t("status.terminal") : uninstaller.busy ? strings.t("status.working") : "")
            : root.tab !== "clean" ? root.notice
            : scanProc.running ? strings.t("status.scanning")
            : applyProc.running ? strings.t("status.cleaning")
            : root.waitingFor !== "" ? strings.t("status.terminal")
            : root.notice !== "" ? root.notice
            : root.plan ? strings.t("status.summary").arg(root.human(root.plan.totalBytes)).arg(root.human(root.plan.freeBytes))
            : ""
        }
        Label {
          visible: text !== ""
          width: parent.width
          wrapMode: Text.Wrap
          color: root.bar ? root.bar.urgent : Commons.Color.bar.active
          font.pixelSize: Style.font.bodySmall
          text: root.error !== "" ? root.error
            : root.plan && root.plan.freeBytes < root.plan.updateFloorBytes ? strings.t("lowSpace")
            : root.plan && root.plan.errors.length > 0 ? root.plan.errors.join("\n") : ""
        }
        Label {
          visible: root.result !== null
          width: parent.width
          wrapMode: Text.Wrap
          font.pixelSize: Style.font.bodySmall
          text: {
            if (!root.result) return ""
            var first = root.result.targets[0]
            var lines = first && first.label.indexOf("Uninstall ") === 0
              ? [strings.t(first.removed ? "result.uninstalled" : "result.notUninstalled").arg(first.label.slice(10))]
              : [strings.t("result.removed").arg(root.human(root.result.estimatedBytes))
                   .arg(root.human(Math.max(0, root.result.freedBytes)))]
            if (root.result.trashedBytes > 0)
              lines.push(strings.t("result.trashed").arg(root.human(root.result.trashedBytes)))
            var skipped = 0, failed = 0
            for (var i = 0; i < root.result.targets.length; i++) {
              skipped += root.result.targets[i].skipped.length
              failed += root.result.targets[i].failed.length
            }
            if (skipped > 0) lines.push(strings.t("result.skipped").arg(skipped))
            if (failed > 0) lines.push(strings.t("result.failed").arg(failed))
            return lines.join("\n")
          }
        }
        Button {
          visible: root.result !== null && root.result.trashed.length > 0
          text: strings.t("action.undo")
          foreground: root.fg
          bordered: true
          enabled: !root.busy
          onClicked: {
            undoProc.command = [root.cli, "undo", root.result.id, "--json"]
            undoProc.running = true
          }
        }
      }

      ListView {
        id: list
        anchors.top: header.bottom
        anchors.topMargin: Style.space(12)
        anchors.bottom: root.tab === "clean" ? footer.top : parent.bottom
        anchors.bottomMargin: Style.space(12)
        width: parent.width
        visible: root.tab === "clean"
        clip: true
        spacing: Style.space(8)
        model: root.targets

        delegate: Column {
          id: entry
          required property var modelData
          readonly property bool isOpen: root.expanded[modelData.id] === true
          width: list.width
          spacing: Style.space(4)

          Item {
            width: parent.width
            height: Math.max(box.implicitHeight, names.implicitHeight)

            Box {
              id: box
              anchors.verticalCenter: parent.verticalCenter
              on: root.count(entry.modelData) > 0 && root.count(entry.modelData) === entry.modelData.items.length
              partial: root.count(entry.modelData) > 0 && !on
              visible: entry.modelData.items.length > 0
              MouseArea { anchors.fill: parent; onClicked: root.toggleTarget(entry.modelData) }
            }
            Column {
              id: names
              anchors.left: parent.left
              anchors.leftMargin: Style.space(28)
              anchors.right: size.left
              anchors.rightMargin: Style.space(8)
              anchors.verticalCenter: parent.verticalCenter

              Label {
                width: parent.width
                elide: Text.ElideRight
                text: root.label(entry.modelData) + (entry.modelData.sudo ? "  󰒃" : "") + (entry.isOpen ? "  󰅀" : "  󰅂")
              }
              Label {
                width: parent.width
                visible: text !== ""
                wrapMode: Text.Wrap
                color: root.dim
                font.pixelSize: Style.font.caption
                text: {
                  var parts = [strings.t("tier." + entry.modelData.tier)]
                  if (entry.modelData.busy.length > 0)
                    parts.push(strings.t("inUse").arg(entry.modelData.busy.join(", ")))
                  return parts.join(" · ")
                }
              }
            }
            MouseArea { anchors.fill: names; onClicked: root.toggleExpanded(entry.modelData.id) }
            Label {
              id: size
              anchors.right: parent.right
              anchors.verticalCenter: parent.verticalCenter
              text: entry.modelData.unknownSize && entry.modelData.bytes === 0 ? "?" : root.human(entry.modelData.bytes)
            }
          }

          Label {
            visible: entry.isOpen
            x: Style.space(28)
            color: root.dim
            font.pixelSize: Style.font.caption
            text: "󰈉  " + strings.t("exclude.category")
            MouseArea { anchors.fill: parent; onClicked: root.exclude(entry.modelData.id) }
          }

          Repeater {
            model: entry.isOpen ? entry.modelData.items : []

            Item {
              id: row
              required property var modelData
              width: entry.width
              height: Math.max(itemName.implicitHeight, itemBox.implicitHeight)

              Box {
                id: itemBox
                x: Style.space(28)
                on: root.isPicked(entry.modelData.id, row.modelData.key)
              }
              Label {
                id: itemName
                anchors.left: itemBox.right
                anchors.leftMargin: Style.space(8)
                anchors.right: keep.left
                anchors.rightMargin: Style.space(8)
                wrapMode: Text.WrapAnywhere
                font.pixelSize: Style.font.bodySmall
                text: row.modelData.label + (row.modelData.note ? " — " + row.modelData.note : "")
              }
              Label {
                id: itemSize
                anchors.right: parent.right
                color: root.dim
                font.pixelSize: Style.font.bodySmall
                text: root.human(row.modelData.bytes)
              }
              MouseArea {
                anchors.fill: parent
                onClicked: root.setItems(entry.modelData, [row.modelData.key],
                                         !root.isPicked(entry.modelData.id, row.modelData.key))
              }
              // Declared after the row's area so it gets its own clicks.
              Label {
                id: keep
                anchors.right: itemSize.left
                anchors.rightMargin: Style.space(8)
                visible: entry.modelData.id !== "trash" && row.modelData.path !== null
                  && row.modelData.path.indexOf(Quickshell.env("HOME") + "/") === 0
                width: visible ? implicitWidth : 0
                color: root.dim
                text: "󰈉"
                MouseArea { anchors.fill: parent; onClicked: root.exclude(row.modelData.path) }
              }
            }
          }
        }
      }

      Uninstall {
        id: uninstaller
        visible: root.tab === "uninstall"
        anchors.fill: list
        cli: root.cli
        strings: strings
        fg: root.fg
        dim: root.dim
        human: root.human
        onStarted: { root.result = null; root.error = "" }
        onFailed: function(message) { root.error = message }
        onTerminalWanted: function(planId) { root.runInTerminal("uninstall", planId) }
        onFinished: function(text) { root.acceptResult(text) }
      }

      Memory {
        id: memoryView
        visible: root.tab === "memory"
        anchors.fill: list
        cli: root.cli
        strings: strings
        fg: root.fg
        dim: root.dim
        human: root.human
        onFailed: function(message) { root.error = message }
        onNoticed: function(message) { root.error = ""; root.notice = message }
      }

      Maintain {
        id: maintainView
        visible: root.tab === "maintain"
        anchors.fill: list
        cli: root.cli
        strings: strings
        fg: root.fg
        dim: root.dim
        onFailed: function(message) { root.error = message }
        onNoticed: function(message) { root.error = ""; root.notice = message }
        onTerminalWanted: function(task) { root.runJob(task) }
      }

      Disk {
        id: diskView
        visible: root.tab === "disk"
        anchors.fill: list
        cli: root.cli
        strings: strings
        fg: root.fg
        dim: root.dim
        human: root.human
        onFailed: function(message) { root.error = message }
        onNoticed: function(message) { root.error = ""; root.notice = message }
      }

      More {
        id: moreView
        visible: root.tab === "more"
        anchors.fill: list
        cli: root.cli
        strings: strings
        fg: root.fg
        dim: root.dim
        human: root.human
        targetName: function(id, fallback) { return root.label({ id: id, label: fallback }) }
        onFailed: function(message) { root.error = message }
        onNoticed: function(message) { root.error = ""; root.notice = message }
        // The next look at the Clean tab has to scan again.
        onChanged: { root.scannedAt = 0; root.plan = null; root.picked = ({}); root.result = null }
      }

      Column {
        id: footer
        visible: root.tab === "clean"
        anchors.bottom: parent.bottom
        width: parent.width
        spacing: Style.space(6)

        Flickable {
          visible: root.confirming
          width: parent.width
          height: visible ? Math.min(previewText.implicitHeight, Style.space(180)) : 0
          contentHeight: previewText.implicitHeight
          clip: true
          Label {
            id: previewText
            width: parent.width
            wrapMode: Text.Wrap
            color: root.dim
            font.pixelSize: Style.font.bodySmall
            text: root.confirming ? root.preview() : ""
          }
        }
        Label {
          visible: root.confirming
          width: parent.width
          wrapMode: Text.Wrap
          font.pixelSize: Style.font.bodySmall
          font.bold: true
          text: [root.hasPermanent ? strings.t("confirm.permanent") : "",
                 root.hasTrash ? strings.t("confirm.trash") : "",
                 root.needsSudo ? strings.t("confirm.sudo") : ""].filter(Boolean).join(" ")
        }
        Label {
          visible: root.plan !== null && !root.confirming
          color: root.dim
          font.pixelSize: Style.font.caption
          text: "󰆓  " + strings.t("remember.action")
          MouseArea { anchors.fill: parent; onClicked: root.remember() }
        }
        Row {
          width: parent.width
          spacing: Style.space(8)

          Button {
            width: (parent.width - parent.spacing) * 0.68
            text: (root.confirming ? strings.t("action.confirm") : strings.t("action.clean")).arg(root.human(root.pickedBytes))
            foreground: root.fg
            bordered: true
            selected: true
            enabled: !root.busy && root.waitingFor === "" && root.pickedTargets.length > 0
            onClicked: root.clean()
          }
          Button {
            width: (parent.width - parent.spacing) * 0.32
            text: root.confirming ? strings.t("action.cancel") : strings.t("action.scan")
            foreground: root.fg
            bordered: true
            enabled: !root.busy
            onClicked: {
              if (root.confirming) root.confirming = false
              else { root.waitingFor = ""; root.scan() }
            }
          }
        }
      }
    }
  }
}
