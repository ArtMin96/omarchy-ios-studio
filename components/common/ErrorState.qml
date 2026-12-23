import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import "../../lib/Model.js" as Model

// Plain-language error with a one-click fix. Feed it the helper's error object
// as-is ({code, message, fix?: {label, page, step?, action?}, detail?}).
//   ErrorState { app: root.app; error: svc.error; onRetry: svc.refresh() }
//   ErrorState { app: root.app; message: "Couldn't reach your iPhone."; compact: true }
// The fix button opens fix.url when present, else calls app.nav(fix.page, fix) — so a fix with step: "swift"
// lands on Setup with that step opened. `banner: true` renders a slim inline
// strip for use above content instead of replacing it.
// The fix button is the view's call to action ("primary"). Where the view has its primary button already (a step's
// own button above the strip), say `fixKind: "secondary"`: one solid button per view.
Item {
  id: root
  property var app: null
  property var error: null
  property string title: "Something needs attention"
  property string message: Model.errorMessage(error)
  property bool compact: false
  property bool banner: false
  // Banner in a Card next to ListRow { bleed: true } rows: the strip reaches out by Theme.rowPadX on both sides,
  // so its glyph sits on the card's content edge and its text in the rows' title column (like QuietNote.bleed).
  property bool bleed: false
  Layout.leftMargin: banner && bleed ? -Theme.rowPadX : 0
  Layout.rightMargin: banner && bleed ? -Theme.rowPadX : 0
  property bool showRetry: true
  property string retryText: "Try again"
  property string fixKind: "primary"
  readonly property var fix: error && error.fix ? error.fix : null
  readonly property string detail: error && error.detail ? String(error.detail) : ""
  property bool _showDetail: false

  signal retry()
  signal fixed(var fix)

  // The fix as it is now: whoever hears `fixed` may take the error away (a new try starts clean), and the button still
  // goes where it said.
  function runFix() {
    const fix = root.fix
    if (!fix) return
    root.fixed(fix)
    if (fix.url) Qt.openUrlExternally(fix.url)
    else if (root.app && fix.page) root.app.nav(fix.page, fix)
  }

  implicitHeight: banner ? bannerBox.implicitHeight : (col.implicitHeight + (compact ? Theme.gapLg : Style.spacing.huge * 2) * 2)
  implicitWidth: banner ? bannerBox.implicitWidth : col.implicitWidth

  // ----- banner
  Rectangle {
    id: bannerBox
    visible: root.banner
    anchors.left: parent.left
    anchors.right: parent.right
    implicitHeight: bannerRow.implicitHeight + Theme.gapMd * 2
    radius: Theme.radius
    color: Util.alpha(Theme.errorTint, 0.10)
    border.width: Style.normalBorderWidth
    border.color: Util.alpha(Theme.errorTint, 0.4)
    // A row's parts: the glyph (ink on the left edge) at Theme.rowPadX, Theme.gapLg, then the message.
    // Among a card's rows (`bleed`) the glyph stands in ListRow's Theme.badgeSize column, so the message is on the
    // rows' title x. On its own there is no column to share and the glyph takes only its own width: an empty
    // column there is a hole between the two.
    RowLayout {
      id: bannerRow
      anchors.fill: parent
      anchors.topMargin: Theme.gapMd
      anchors.bottomMargin: Theme.gapMd
      anchors.leftMargin: Theme.rowPadX
      anchors.rightMargin: Theme.gapMd
      spacing: Theme.gapLg
      // the glyph centred on the message's first line, not on the whole block (one line: all centred)
      FontMetrics { id: bannerMetrics; font: bannerText.font }
      Item {
        readonly property real column: root.bleed ? Theme.badgeSize : Math.ceil(bannerInk.tightBoundingRect.width)
        Layout.alignment: bannerText.lineCount > 1 ? Qt.AlignTop : Qt.AlignVCenter
        Layout.preferredWidth: column
        Layout.minimumWidth: column
        implicitHeight: bannerMetrics.height
        TextMetrics { id: bannerInk; font: bannerIcon.font; text: bannerIcon.glyph }
        Icon {
          id: bannerIcon
          x: -Math.round(bannerInk.tightBoundingRect.x)
          anchors.verticalCenter: parent.verticalCenter
          glyph: Model.Glyph.error
          color: Commons.Color.urgent
          horizontalAlignment: Text.AlignLeft
        }
      }
      // The message takes what the buttons leave (preferredWidth 0: a long unbroken path or id never
      // pushes the row wider) and wraps anywhere when a word doesn't fit; the buttons never shrink (ActionButton's minimumWidth).
      AppText {
        id: bannerText
        Layout.fillWidth: true
        Layout.preferredWidth: 0
        Layout.alignment: lineCount > 1 ? Qt.AlignTop : Qt.AlignVCenter
        text: root.message
        wrapMode: Text.Wrap
      }
      ActionButton { visible: !!root.fix; text: root.fix ? root.fix.label : ""; kind: root.fixKind; compact: true; onClicked: root.runFix() }
      ActionButton { visible: root.showRetry && !root.fix; text: root.retryText; glyph: Model.Glyph.refresh; kind: "ghost"; compact: true; onClicked: root.retry() }
    }
  }

  // ----- full
  ColumnLayout {
    id: col
    visible: !root.banner
    anchors.centerIn: parent
    width: Math.min(parent.width - Style.spacing.huge * 2, Style.space(460))
    spacing: Theme.gapMd

    IconBadge {
      Layout.alignment: Qt.AlignHCenter
      Layout.bottomMargin: Theme.gapXs
      size: root.compact ? Style.space(48) : Style.space(64)
      glyph: Model.Glyph.warn
      tint: Theme.errorTint
      glyphColor: Commons.Color.urgent
      bordered: true
    }
    AppText { Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter; text: root.title; size: root.compact ? "subtitle" : "title"; strong: true; wrapMode: Text.Wrap }
    AppText { Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter; text: root.message; size: "small"; tone: "dim"; wrapMode: Text.Wrap; lineHeight: 1.2 }
    Row {
      Layout.alignment: Qt.AlignHCenter
      Layout.topMargin: Theme.gapSm
      spacing: Theme.buttonGap
      ActionButton { visible: !!root.fix; text: root.fix ? root.fix.label : ""; glyph: Model.Glyph.wrench; kind: root.fixKind; onClicked: root.runFix() }
      ActionButton { visible: root.showRetry; text: root.retryText; glyph: Model.Glyph.refresh; kind: root.fix ? "ghost" : "secondary"; onClicked: root.retry() }
    }
    AppText {
      Layout.alignment: Qt.AlignHCenter
      visible: root.detail !== ""
      text: root._showDetail ? "Hide details" : "Show details"
      size: "small"; tone: "faint"
      font.underline: detailHover.hovered
      HoverHandler { id: detailHover; cursorShape: Qt.PointingHandCursor }
      TapHandler { onTapped: root._showDetail = !root._showDetail }
    }
    Rectangle {
      Layout.fillWidth: true
      visible: root._showDetail && root.detail !== ""
      implicitHeight: detailText.implicitHeight + Theme.gapMd * 2
      radius: Theme.radiusSmall
      color: Theme.surface
      border.width: Style.normalBorderWidth
      border.color: Theme.hairline
      TextEdit {
        id: detailText
        anchors.fill: parent
        anchors.margins: Theme.gapMd
        text: root.detail
        readOnly: true
        selectByMouse: true
        wrapMode: TextEdit.WrapAnywhere
        color: Theme.dim
        font.family: Style.font.family
        font.pixelSize: Style.font.caption
        textFormat: TextEdit.PlainText
      }
    }
  }
}
