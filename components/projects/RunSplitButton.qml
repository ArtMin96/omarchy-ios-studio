import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../common"
import "../../core"
import "../../lib/Model.js" as Model

// A project's Run button with its run preset menu, as one split control (projects slice):
//   [ ▶ Run | ▾ ]
// The main part runs (with the selected preset, see ProjectService.run); the slim chevron part opens
// a menu: "Default (no preset)", the project's presets (a check on the selected one, its language or
// a short summary beside it) and "Edit presets…". Picking one stores it through the helper
// (`projects presets --select`), so Run uses it from then on, also after a restart.
//   RunSplitButton { project: p; svc: app.projects; disabled: …; tooltip: "…"
//                    onRun: …; onEditRequested: … }
// `disabled` (with `tooltip` saying why) only blocks the Run part: the menu stays usable.
// `primary` (default true) draws it as the solid accent pill; false as the secondary outline (the page makes
// only the highlighted card's Run primary, so there is one solid button in view).
// With `watchSvc` (app.watch) the menu ends with watch mode (compile on save, issue #7), below a hairline:
// "Watch for changes" (a check while this project is watched) and "Run after a clean compile". A row
// that can't be used right now is faint and says why in its detail column (`watchBlocker`, no iPhone…).
// Menu keys: j/k or Up/Down move, Enter picks, Esc closes.
Item {
  id: root

  property var project: ({})
  property var svc: null
  property bool disabled: false
  property string tooltip: ""
  property var watchSvc: null
  property string watchBlocker: ""      // why watch can't start for this project ("" = it can)
  readonly property var watchState: watchSvc ? watchSvc.forProject(project) : null

  readonly property var presets: svc ? svc.presetsOf(project) : (project.runPresets || [])
  readonly property string selected: svc ? svc.selectedPreset(project) : (project.runPreset || "")
  readonly property bool popupOpen: menu.opened

  // Menu rows: { kind: "default" | "preset" | "edit" | "watch" | "autorun", name, detail, on, disabled }
  readonly property var rows: {
    var r = [{ kind: "default", name: "Default (no preset)", detail: "" }]
    for (var i = 0; i < presets.length; i++) {
      var p = presets[i]
      r.push({ kind: "preset", name: p.name, detail: p.language ? Model.languageLabel(p.language) + " · " + p.language : Model.presetSummary(p) })
    }
    r.push({ kind: "edit", name: presets.length ? "Edit presets…" : "New preset…", detail: "" })
    if (watchSvc) {
      var w = root.watchState
      var other = watchSvc.current && !w ? watchSvc.current.name : ""
      r.push({ kind: "watch", name: "Watch for changes", on: !!w, disabled: !w && root.watchBlocker !== "",
               detail: !w && root.watchBlocker !== "" ? root.watchBlocker : (other ? "instead of " + other : "compile on save") })
      var block = watchSvc.autoRunBlockerShort
      var auto = !!(w && w.autoRun)
      r.push({ kind: "autorun", name: "Run after a clean compile", on: auto, disabled: !auto && (block !== "" || (!w && root.watchBlocker !== "")),
               detail: !auto && block !== "" ? block : "" })
    }
    return r
  }

  // Menu sizing: grows to its widest row up to menuMaxWidth; past that the details elide first.
  readonly property real menuMaxWidth: Style.space(420)
  readonly property real detailGap: Theme.gapXl
  readonly property real nameKeep: Style.space(120)
  readonly property real menuNatural: {
    var m = 0
    for (var i = 0; i < rowRepeater.count; i++) { var it = rowRepeater.itemAt(i); if (it) m = Math.max(m, it.natural) }
    return m
  }

  signal run()
  signal editRequested()

  function openMenu() { menu.open() }
  function closeMenu() { menu.close() }

  function pick(i) {
    var r = root.rows[i]
    if (!r) return
    if (r.kind !== "watch" && r.kind !== "autorun") menu.close()
    if (r.kind === "edit") { root.editRequested(); return }
    if (r.kind === "watch" || r.kind === "autorun") {
      if (r.disabled || !root.watchSvc) return
      menu.close()
      if (r.kind === "watch") root.watchSvc.toggle(root.project)
      else root.watchSvc.setAutoRun(root.project, !r.on)
      return
    }
    var name = r.kind === "preset" ? r.name : ""
    if (name !== root.selected && root.svc) root.svc.selectPreset(root.project, name)
  }

  function rowIsCurrent(r) {
    if (r.kind === "watch" || r.kind === "autorun") return !!r.on
    return (r.kind === "default" && root.selected === "") || (r.kind === "preset" && r.name === root.selected)
  }

  implicitWidth: runPart.implicitWidth + divider.width + menuPart.implicitWidth
  implicitHeight: runPart.implicitHeight

  FontMetrics { id: bodyMetrics; font.family: Style.font.family; font.pixelSize: Style.font.body }

  // primary: the solid accent pill of ActionButton kind "primary" (the highlighted card); else the
  // secondary outline. Both parts share one pill; each lights up on its own hover.
  property bool primary: true
  readonly property color _fg: Commons.Color.foreground
  readonly property color _tint: Commons.Color.accent
  readonly property color _label: primary ? Theme.onColor(_tint) : _fg
  readonly property bool _runHot: runMouse.containsMouse && !root.disabled
  readonly property bool _menuHot: menuMouse.containsMouse || menu.opened

  Rectangle {
    id: pill
    anchors.fill: parent
    radius: height / 2
    color: root.primary ? root._tint : Util.alpha(root._fg, 0.03)
    border.width: root.primary ? 0 : Style.normalBorderWidth
    border.color: Util.alpha(root._fg, root._runHot || root._menuHot ? 0.3 : 0.16)
    Behavior on color { ColorAnimation { duration: Theme.durHover } }
    Behavior on border.color { ColorAnimation { duration: Theme.durHover } }
  }

  // Per-part hover wash, clipped square at the divider and round at the outer end.
  Item {
    x: 0; width: runPart.width; height: parent.height; clip: true
    Rectangle {
      width: parent.width + root.height; height: parent.height; radius: height / 2
      color: root.primary ? Qt.rgba(1, 1, 1, 0.14) : Util.alpha(root._fg, 0.08)
      opacity: root._runHot ? 1 : 0
      Behavior on opacity { NumberAnimation { duration: Theme.durHover } }
    }
  }
  Item {
    x: menuPart.x; width: menuPart.width; height: parent.height; clip: true
    Rectangle {
      x: -root.height; width: parent.width + root.height; height: parent.height; radius: height / 2
      color: root.primary ? Qt.rgba(1, 1, 1, 0.14) : Util.alpha(root._fg, 0.08)
      opacity: root._menuHot ? 1 : 0
      Behavior on opacity { NumberAnimation { duration: Theme.durHover } }
    }
  }

  RowLayout {
    anchors.fill: parent
    spacing: 0

    Item {
      id: runPart
      Layout.fillHeight: true
      implicitWidth: runRow.implicitWidth + Theme.controlPadX + Theme.gapMd
      implicitHeight: Theme.controlHeight
      opacity: root.disabled ? 0.45 : 1
      scale: runMouse.pressed && !root.disabled ? Theme.pressScale : 1
      Behavior on scale { NumberAnimation { duration: Theme.durPress; easing.type: Easing.OutCubic } }
      Row {
        id: runRow
        anchors.verticalCenter: parent.verticalCenter
        x: Theme.controlPadX
        spacing: Theme.iconGap
        Icon { anchors.verticalCenter: parent.verticalCenter; glyph: Model.Glyph.play; size: Style.font.icon; color: root._label }
        AppText { anchors.verticalCenter: parent.verticalCenter; text: "Run"; strong: root.primary; tone: "inherit"; color: root._label }
      }
      MouseArea {
        id: runMouse
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: root.disabled ? Qt.ArrowCursor : Qt.PointingHandCursor
        onClicked: if (!root.disabled) root.run()
      }
      PanelToolTip { visible: runMouse.containsMouse && root.tooltip !== "" && !Host.covers(root, Host.top); text: root.tooltip }
    }

    Rectangle {
      id: divider
      Layout.fillHeight: true
      Layout.topMargin: Theme.gapSm
      Layout.bottomMargin: Theme.gapSm
      implicitWidth: Style.normalBorderWidth
      color: root.primary ? Util.alpha(root._label, 0.35) : Theme.hairlineHot
    }

    Item {
      id: menuPart
      Layout.fillHeight: true
      implicitWidth: Theme.controlHeight
      implicitHeight: Theme.controlHeight
      Icon {
        anchors.centerIn: parent
        anchors.horizontalCenterOffset: -Theme.gapXxs
        glyph: Model.Glyph.chevronDown
        rotation: menu.opened ? 180 : 0
        size: Style.font.bodySmall
        color: root._label
        Behavior on rotation { NumberAnimation { duration: Theme.durBase; easing.type: Easing.OutCubic } }
      }
      MouseArea {
        id: menuMouse
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: menu.opened ? menu.close() : menu.open()
      }
      PanelToolTip {
        visible: menuMouse.containsMouse && !menu.opened && !Host.covers(root, Host.top)
        text: (root.selected !== "" ? "Run preset: " + root.selected + ". Change it, edit presets" : "Pick a run preset: launch arguments, environment and language") + (root.watchSvc ? (root.selected !== "" ? ", or watch for changes" : ". Or watch for changes") : "")
      }
    }
  }

  Popup {
    id: menu
    // Right-aligned under the button (it sits at the right edge of the card), wide enough for the rows.
    // Rounded up: a Text laid out a fraction narrower than its implicit width elides.
    width: Math.max(root.width, Math.min(root.menuMaxWidth, Math.ceil(root.menuNatural + leftPadding + rightPadding) + 1))
    x: root.width - width
    y: root.height + Theme.gapXs
    padding: Theme.gapXs
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.dur(120) } }
    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Theme.dur(90) } }
    closePolicy: Popup.CloseOnPressOutsideParent | Popup.CloseOnEscape
    focus: true
    property int cursor: 0

    background: Rectangle {
      color: Commons.Color.popups.background
      border.width: Style.normalBorderWidth
      border.color: Theme.hairlineHot
      radius: Theme.radius
      // Clicks on the padding and the hairlines stop here too.
      MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons }
    }

    onOpened: {
      var at = 0
      for (var i = 0; i < root.rows.length; i++) {
        var k = root.rows[i].kind
        if ((k === "default" || k === "preset") && root.rowIsCurrent(root.rows[i])) at = i
      }
      menu.cursor = at
      menuCol.forceActiveFocus()
    }

    contentItem: ColumnLayout {
      id: menuCol
      spacing: 0
      focus: true
      Keys.onPressed: function(event) {
        var a = Model.keyAction(event)
        if (a === "down") { menu.cursor = Math.min(root.rows.length - 1, menu.cursor + 1); event.accepted = true }
        else if (a === "up") { menu.cursor = Math.max(0, menu.cursor - 1); event.accepted = true }
        else if (a === "activate") { root.pick(menu.cursor); event.accepted = true }
        else if (event.key === Qt.Key_Escape) { menu.close(); event.accepted = true }
      }

      Repeater {
        id: rowRepeater
        model: root.rows
        delegate: ColumnLayout {
          id: menuRow
          required property var modelData
          required property int index
          readonly property bool isCurrent: root.rowIsCurrent(modelData)
          readonly property bool hot: menu.cursor === index
          // The width this row needs to show everything (the menu grows to the widest, up to its cap).
          readonly property real natural: Theme.controlPadXCompact * 2 + Style.font.icon + Theme.gapMd + nameText.implicitWidth
                                          + (rowLayout.hasDetail ? root.detailGap + detailText.implicitWidth : 0)
          Layout.fillWidth: true
          spacing: 0

          // A hairline above "Edit presets…" sets it apart from the choices, one above the watch rows.
          Rectangle {
            Layout.fillWidth: true
            Layout.topMargin: Theme.gapXs
            Layout.bottomMargin: Theme.gapXs
            visible: menuRow.modelData.kind === "edit" || menuRow.modelData.kind === "watch"
            implicitHeight: Style.normalBorderWidth
            color: Theme.hairline
          }

          Rectangle {
            Layout.fillWidth: true
            implicitHeight: Math.max(Theme.controlHeight, rowLayout.implicitHeight + Theme.gapXs * 2)
            radius: Theme.radiusSmall
            color: menuRow.hot && !menuRow.modelData.disabled ? Theme.hoverWash : "transparent"
            Behavior on color { ColorAnimation { duration: Theme.durHover } }

            // Columns: glyph, name, then the detail right-aligned in its own column, at least
            // `detailGap` from the name. When the menu is at its widest, the detail elides first and
            // the name only once it is down to `nameKeep`.
            RowLayout {
              id: rowLayout
              anchors.fill: parent
              anchors.leftMargin: Theme.controlPadXCompact
              anchors.rightMargin: Theme.controlPadXCompact
              spacing: 0
              readonly property bool hasDetail: menuRow.modelData.detail !== ""
              readonly property real textRoom: width - glyphBox.width - Theme.gapMd
              readonly property real detailWidth: hasDetail
                ? Math.max(0, Math.min(detailText.implicitWidth, textRoom - root.detailGap - Math.min(nameText.implicitWidth, root.nameKeep)))
                : 0
              readonly property real nameWidth: Math.max(0, Math.min(nameText.implicitWidth, textRoom - (hasDetail ? root.detailGap + detailWidth : 0)))

              // The glyph box is one text line tall, so the glyph centres on the label's line.
              Item {
                id: glyphBox
                Layout.alignment: Qt.AlignVCenter
                Layout.preferredWidth: Style.font.icon
                Layout.rightMargin: Theme.gapMd
                implicitHeight: bodyMetrics.height
                Icon {
                  anchors.centerIn: parent
                  glyph: menuRow.modelData.kind === "edit" ? (root.presets.length ? Model.Glyph.edit : Model.Glyph.plus)
                         : (menuRow.isCurrent ? Model.Glyph.check : "")
                  size: Style.font.icon
                  color: menuRow.modelData.kind === "edit" ? Theme.dim : Commons.Color.accent
                }
              }
              AppText {
                id: nameText
                Layout.alignment: Qt.AlignVCenter
                Layout.preferredWidth: rowLayout.nameWidth
                text: menuRow.modelData.name
                strong: menuRow.isCurrent
                tone: menuRow.modelData.disabled ? "faint" : (menuRow.modelData.kind === "default" && !menuRow.isCurrent ? "dim" : "primary")
                elide: Text.ElideRight
              }
              Item { Layout.fillWidth: true; Layout.minimumWidth: rowLayout.hasDetail ? root.detailGap : 0 }
              AppText {
                id: detailText
                Layout.alignment: Qt.AlignVCenter
                Layout.preferredWidth: rowLayout.detailWidth
                visible: rowLayout.hasDetail
                text: menuRow.modelData.detail
                size: "small"
                tone: "faint"
                horizontalAlignment: Text.AlignRight
                elide: Text.ElideRight
              }
            }

            HoverHandler { cursorShape: menuRow.modelData.disabled ? Qt.ArrowCursor : Qt.PointingHandCursor; onHoveredChanged: if (hovered) menu.cursor = menuRow.index }
            // A MouseArea, not a TapHandler: a TapHandler only grabs passively, so the click also reached
            // whatever lies under the (non-modal) menu, e.g. a card's settings note.
            MouseArea { anchors.fill: parent; acceptedButtons: Qt.LeftButton; onClicked: root.pick(menuRow.index) }
          }
        }
      }
    }
  }
}
