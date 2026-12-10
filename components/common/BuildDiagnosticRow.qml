import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "../../lib/Model.js" as Model

// One build diagnostic in the build drawer's Problems tab and Logs › Builds (projects slice).
// Compiler problems have a file:line, and a click opens it in the editor. Linker, package, signing,
// device, toolchain and config problems may have no location: they show their category and a hint.
// Issues from the pre-build project check (category "config" with a `check` id, see
// helper/iosstudio/features/project_check.py) carry a "Pre-build check" chip, so they read apart from xtool's output.
// Also used by ProjectCheckView, where every row is such an issue (showChip: false there).
// Style warnings (category "style", from `format-lint`: swift-format and SwiftLint) read as
// "Style · <rule> · file:line" with a dim glyph (amber only for a rule set to error), so they never
// look like a failed build; a click opens the file at the line, like a compiler problem.
// A diagnostic with a `fix` ({label, page, ...}, e.g. project check's "Set icon…") gets a button that calls
// app.nav(fix.page, fix), like ErrorState; pass `app` to show it.
// Row anatomy as ListRow: the glyph on the left of a badge-wide column, 12 px, the text. Inside a Card (in a
// ColumnLayout), `bleed: true` puts the glyph and the open-in-editor mark on the card's content edges while
// the hover wash reaches out by Theme.rowPadX on both sides (as ListRow's `bleed`). In a ListView, where
// Layout margins don't apply, the list itself spans the bleed and the rows set `bleed: true` for the insets.
CursorSurface {
  id: root
  property var diag: ({})
  property string projectPath: ""
  property bool showChip: true
  // false where a section header already names the category (StyleWarningsSection under "Style"),
  // so the location line starts with the rule instead of repeating it.
  property bool showCategory: true
  property var app: null
  property bool bleed: false
  readonly property var fix: diag.fix && diag.fix.page && diag.fix.label ? diag.fix : null
  readonly property bool preBuild: diag.category === "config" && !!diag.check
  readonly property bool style: diag.category === "style"
  readonly property string sev: diag.severity || "error"
  readonly property bool hasFile: !!diag.file
  readonly property string category: diag.category || (hasFile ? "compiler" : "")
  readonly property var categoryLabels: ({ linker: "Linker", package: "Swift packages", signing: "Signing",
                                           device: "iPhone", toolchain: "Toolchain", config: "Project settings", style: "Style", test: "Unit test",
                                           other: "Build" })
  readonly property string relFile: {
    var f = String(diag.file || "")
    if (projectPath && f.indexOf(projectPath + "/") === 0) return f.substring(projectPath.length + 1)
    if (f !== "" && f.charAt(0) !== "/") return f      // already relative to the project (project check)
    return f.split("/").slice(-2).join("/")
  }
  readonly property string where: {
    var parts = []
    if (showCategory && category && category !== "compiler" && !preBuild) parts.push(categoryLabels[category] || category)
    if (style && diag.rule) parts.push(String(diag.rule))
    if (hasFile) parts.push(relFile + (diag.line ? ":" + diag.line + (diag.col ? ":" + diag.col : "") : ""))
    return parts.join(" · ")
  }
  // `where` in pieces for the location line: the lead ("Style · rule"), " · ", the folder and the file
  // name:line. Short of room, the folder goes first (it hides rather than showing a stub), then the lead
  // elides; the file name:line stays whole unless it alone is wider than the row.
  readonly property string _loc: hasFile ? relFile + (diag.line ? ":" + diag.line + (diag.col ? ":" + diag.col : "") : "") : ""
  readonly property string whereLead: hasFile ? (where.length > _loc.length + 3 ? where.slice(0, where.length - _loc.length - 3) : "") : where
  readonly property string whereDir: hasFile ? relFile.slice(0, relFile.lastIndexOf("/") + 1) : ""
  readonly property string whereFile: root._loc.slice(root.whereDir.length)

  // Glyph column: a badge's width (the glyph on its left), so the texts start where ListRow { glyphBadge }
  // titles do, and ProjectCheckView's summary glyph shares it.
  readonly property real iconColumn: Theme.badgeSize
  // Narrower rows (the build drawer) put the chip at the start of the location line instead of
  // squeezing the message; same threshold as ListRow's narrow layout.
  readonly property bool chipBeside: preBuild && showChip && width >= Style.space(560)
  readonly property bool chipBelow: preBuild && showChip && !chipBeside

  signal clicked()
  signal hovered(bool h)

  FontMetrics { id: msgMetrics; font: msg.font }

  Layout.leftMargin: bleed ? -Theme.rowPadX : 0
  Layout.rightMargin: bleed ? -Theme.rowPadX : 0
  implicitHeight: row.implicitHeight + Theme.gapMd * 2
  implicitWidth: Style.space(320)
  radius: Theme.radiusSmall
  fill: Theme.hoverWash          // ListRow's cursor wash

  RowLayout {
    id: row
    anchors.fill: parent
    // Vertical insets here, not by centring: the glyph is top-aligned to the first line, so the
    // text column must start at the same y.
    anchors.topMargin: Theme.gapMd
    anchors.bottomMargin: Theme.gapMd
    anchors.leftMargin: Theme.rowPadX
    anchors.rightMargin: root.bleed ? Theme.rowPadX : Theme.gapSm
    spacing: Theme.gapLg

    // The glyph is centred on the message's first line (its line box), not the row's top edge, and its ink
    // starts on the column's left edge (the content edge in a bled row).
    Item {
      Layout.alignment: Qt.AlignTop
      Layout.preferredWidth: root.iconColumn
      Layout.preferredHeight: msgMetrics.height
      // the ink, not the advance box, on the left edge (an Icon centres its advance in a wider box, and Nerd Font
      // glyphs can carry a side bearing)
      TextMetrics { id: sevInk; font: sevIcon.font; text: sevIcon.glyph }
      Icon {
        id: sevIcon
        x: -Math.round(sevInk.tightBoundingRect.x)
        horizontalAlignment: Text.AlignLeft
        anchors.verticalCenter: parent.verticalCenter
        glyph: root.sev === "error" ? Model.Glyph.error : root.sev === "warning" ? Model.Glyph.warn : Model.Glyph.info
        color: root.style ? (root.sev === "error" ? Theme.warn : Theme.dim)
               : root.sev === "error" ? Theme.error : root.sev === "warning" ? Theme.warn : Theme.dim
        size: Style.font.icon
      }
    }
    ColumnLayout {
      Layout.fillWidth: true
      Layout.alignment: Qt.AlignTop
      spacing: Theme.gapXxs
      RowLayout {
        Layout.fillWidth: true
        spacing: Theme.gapSm
        AppText { id: msg; Layout.fillWidth: true; text: root.diag.message || ""; wrapMode: Text.Wrap; maximumLineCount: 4; elide: Text.ElideRight }
        Badge {
          id: chip
          // Centred on the first line, like the glyph.
          Layout.alignment: Qt.AlignTop
          Layout.topMargin: Math.max(0, (msgMetrics.height - implicitHeight) / 2)
          visible: root.chipBeside
          level: "info"
          text: "Pre-build check"
        }
      }
      AppText {
        Layout.fillWidth: true
        visible: text !== ""
        text: (root.diag.details || []).slice(0, 3).join("\n")
        tone: "faint"; size: "small"; wrapMode: Text.Wrap; maximumLineCount: 3; elide: Text.ElideRight
      }
      AppText {
        Layout.fillWidth: true
        visible: !!root.diag.hint
        text: root.diag.hint || ""
        tone: "dim"; size: "small"; wrapMode: Text.Wrap; maximumLineCount: 3; elide: Text.ElideRight
      }
      RowLayout {
        Layout.fillWidth: true
        visible: root.where !== "" || root.chipBelow
        spacing: Theme.gapSm
        Badge { visible: root.chipBelow; level: "info"; text: "Pre-build check" }
        Item {
          id: loc
          Layout.fillWidth: true
          visible: root.where !== ""
          implicitHeight: fileText.implicitHeight
          readonly property real fileW: Math.min(fileText.implicitWidth, width)
          // The separator's room is reserved from what the lead has, never from whether the lead shows:
          // that made rest → lead width → lead/separator visibility → rest a binding loop.
          readonly property bool hasLead: root.whereLead !== "" && root.hasFile
          readonly property real sepFull: hasLead ? sepText.implicitWidth : 0
          readonly property real sepW: sepText.visible ? sepFull : 0
          readonly property real rest: Math.max(0, width - fileW - sepFull)
          readonly property real dirRoom: rest - leadText.implicitWidth
          // the folder: whole, middle-elided while at least 6 of its characters show (plus the "…"), else hidden
          readonly property real dirW: dirText.implicitWidth <= dirRoom ? dirText.implicitWidth
                                       : dirRoom >= locMetrics.averageCharacterWidth * 8 ? dirRoom : 0
          FontMetrics { id: locMetrics; font: fileText.font }
          AppText {
            id: leadText
            width: Math.max(0, Math.min(implicitWidth, loc.rest - loc.dirW))
            visible: text !== "" && width > 0
            text: root.whereLead; tone: "faint"; size: "small"; elide: Text.ElideRight
          }
          AppText {
            id: sepText
            // after the lead's painted text, so an elided lead leaves no gap
            x: leadText.visible ? Math.min(leadText.width, leadText.contentWidth) : 0
            visible: loc.hasLead && leadText.visible
            text: " · "; tone: "faint"; size: "small"
          }
          AppText {
            id: dirText
            x: sepText.x + loc.sepW
            width: loc.dirW
            visible: loc.dirW > 0
            text: root.whereDir; tone: "faint"; size: "small"; elide: Text.ElideMiddle
          }
          AppText {
            id: fileText
            x: dirText.visible ? dirText.x + Math.min(dirText.width, dirText.contentWidth) : sepText.x + loc.sepW
            width: loc.fileW
            text: root.whereFile; tone: "faint"; size: "small"; elide: Text.ElideRight
          }
        }
      }
    }
    ActionButton {
      Layout.alignment: Qt.AlignVCenter
      visible: !!root.fix && !!root.app
      text: root.fix ? root.fix.label : ""
      kind: "ghost"
      compact: true
      onClicked: root.app.nav(root.fix.page, root.fix)
    }
    Icon { Layout.alignment: Qt.AlignVCenter; glyph: Model.Glyph.openExternal; size: Style.font.bodySmall; color: root.hot && root.hasFile ? Theme.dim : "transparent" }
  }

  readonly property bool hot: hoverH.hovered || hasCursor
  HoverHandler { id: hoverH; cursorShape: root.hasFile ? Qt.PointingHandCursor : Qt.ArrowCursor; onHoveredChanged: root.hovered(hovered) }
  TapHandler { onTapped: if (root.hasFile) root.clicked() }
}
