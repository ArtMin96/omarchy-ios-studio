pragma Singleton
import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import "../../lib/Model.js" as Model

// Semantic colours derived from the live theme.
//
// Omarchy themes only guarantee foreground/background/accent/urgent, and the
// named colours in colors.toml are NOT semantic (matte-black's `green` is
// amber). So success / warn / info are picked from colors.toml by hue, and
// synthesised in the theme's own saturation/lightness when no candidate is
// close enough. Re-derived whenever the theme changes.
//
//   import qs.components
//   color: Theme.success          // ok
//   color: Theme.levelColor("warn")
//
// Geometry, motion and size tokens live here too (radius, dur*, controlHeight…): use them instead of
// Style.cornerRadius or raw milliseconds. See docs/components.md › Design tokens.
QtObject {
  id: root

  readonly property color fg: Commons.Color.foreground
  readonly property color bg: Commons.Color.background
  readonly property color accent: Commons.Color.accent
  readonly property color urgent: Commons.Color.urgent

  // Secondary / tertiary text, hairlines and surfaces. Alpha layers of the foreground (never opaque dims),
  // so text and lines keep their hue over tinted surfaces. Depth comes only from these steps: no shadows.
  readonly property color dim: Util.alpha(fg, 0.62)
  readonly property color faint: Util.alpha(fg, 0.42)
  readonly property color hairline: Util.alpha(fg, isDark ? 0.08 : 0.12)
  readonly property color hairlineHot: Util.alpha(fg, isDark ? 0.18 : 0.24)
  readonly property color surface: Util.alpha(fg, isDark ? 0.035 : 0.05)
  readonly property color surfaceHover: Util.alpha(fg, isDark ? 0.06 : 0.08)
  readonly property color surfaceRaised: Util.alpha(fg, isDark ? 0.06 : 0.08)
  readonly property color hoverWash: Util.alpha(fg, isDark ? 0.06 : 0.08)    // rows, tabs, ghost buttons
  readonly property color pressWash: Util.alpha(fg, isDark ? 0.10 : 0.12)
  readonly property color track: Util.alpha(fg, isDark ? 0.07 : 0.10)        // meters, progress tracks
  readonly property color trackSubtle: Util.alpha(fg, isDark ? 0.04 : 0.06)  // segmented tracks, fields
  readonly property color scrim: Util.alpha(bg, 0.72)
  readonly property bool isDark: _lum(bg) < 0.5

  // ---------------------------------------------------------------- geometry
  // Surfaces are rounded even when Hyprland's rounding is 0 (the conductor rule). Small interactive
  // controls (buttons, pills, chips, badges, meters, toggles) are pills: radius height / 2, no token.
  readonly property int radius: Style.cornerRadius > 0 ? Style.cornerRadius : Style.space(8)      // cards, tiles
  readonly property int radiusSmall: Math.max(Style.space(4), radius - Style.space(3))            // nested: rows, fields, tabs
  readonly property int radiusLarge: radius + Style.space(4)                                      // sheets, dialogs, toasts

  // ---------------------------------------------------------------- spacing
  // One scale for every gap in the app. Named uses on the right; reach for these before Style.spacing.*.
  readonly property int gapXxs: Style.space(2)
  readonly property int gapXs: Style.space(4)     // icon buttons side by side, label → control
  readonly property int gapSm: Style.space(6)     // icon → text inside buttons, pills, chips, tabs
  readonly property int gapMd: Style.space(8)     // buttons in a row, card header items, title → subtitle blocks
  readonly property int gapLg: Style.space(12)    // row glyph → text, stacked rows in a card
  readonly property int gapXl: Style.space(16)    // card padding, sections inside a card
  readonly property int gapXxl: Style.space(24)   // between unrelated blocks
  readonly property int iconGap: gapSm
  readonly property int buttonGap: gapMd
  readonly property int controlPadX: Style.space(12)        // text inset in buttons, fields, selects
  readonly property int controlPadXCompact: Style.space(10)
  readonly property int rowHeight: Style.space(44)          // ListRow minimum
  readonly property int rowPadX: Style.space(12)            // ListRow / QuietNote inset (the wash bleeds this far)
  readonly property int sheetPadding: Style.space(20)       // Sheet, ConfirmHost, ShortcutSheet

  readonly property int controlHeight: Style.space(28)
  readonly property int controlHeightCompact: Style.space(24)
  readonly property int badgeSize: Style.space(28)        // IconBadge in rows and card headers
  readonly property int heroBadgeSize: Style.space(40)    // IconBadge in heroes and page headers
  readonly property int cardPadding: Style.space(16)
  readonly property int tilePadding: Style.space(12)
  readonly property int pageGap: Style.space(16)          // between page sections (PageFrame spacing)
  readonly property int gridGap: Style.space(10)          // between tiles in a grid

  // ---------------------------------------------------------------- motion
  // Every duration goes through Style.duration, which is 0 when Hyprland animations are off.
  //   Behavior on color { ColorAnimation { duration: Theme.durHover } }
  //   NumberAnimation { duration: Theme.durSlide; easing.type: Easing.Bezier; easing.bezierCurve: Theme.ease }
  function dur(ms) { return Style.duration(ms) }
  readonly property int durPress: Style.duration(100)
  readonly property int durHover: Style.duration(140)
  readonly property int durBase: Style.duration(180)
  readonly property int durSlide: Style.duration(220)
  readonly property int durEnter: Style.duration(200)
  readonly property var ease: Style.easeOut
  readonly property real pressScale: 0.97        // buttons
  readonly property real pressScaleTile: 0.985   // clickable cards and tiles

  // ---------------------------------------------------------------- tints
  // The conductor recipes. tintFill/tintBorder: a quiet wash (0.07 / 0.32) or a strong one (0.16 / 0.35)
  // in any colour; hotBorder: a clickable surface's border on hover, in its own hue.
  function tintFill(c, strong) { return Util.alpha(c, strong ? 0.16 : 0.07) }
  function tintBorder(c, strong) { return Util.alpha(c, strong ? 0.35 : 0.32) }
  function hotBorder(c) { return Util.alpha(c, 0.45) }
  // Text/glyphs on a solid fill of `c` (primary buttons): the background colour, or the foreground
  // when the fill is too close to the background to read.
  function onColor(c) { return Math.abs(_lum(c) - _lum(bg)) > 0.3 ? bg : fg }

  // How far a trailing control's visible ink sits inside its box: a ghost ActionButton's text padding, an
  // IconButton's space around its glyph. Headers shift their last action out by this much so the ink meets
  // the content edge (the hover wash then bleeds into the padding, like a row's).
  function ghostBleed(item) {
    if (!item || !item.visible || item.width <= 0) return 0
    if (item.kind === "ghost") return item.compact ? controlPadXCompact : controlPadX
    if (item.kind === undefined && item.iconSize !== undefined && item.glyph !== undefined)
      return Math.max(0, Math.floor((item.width - item.iconSize) / 2))
    return 0
  }
  // The last visible child of a row of actions (null when none shows).
  function lastShown(children) {
    for (let i = children.length - 1; i >= 0; i--) {
      const c = children[i]
      if (c && c.visible && c.width > 0) return c
    }
    return null
  }

  // ---------------------------------------------------------------- category hues
  // Named colours from the theme's colors.toml (red, green, blue, cyan, magenta, yellow, orange…), for icon
  // badges and charts only (status uses levelColor). hue(["blue", "cyan"], fallback) takes the first one
  // the theme has that is readable (not grey, not too close to the background).
  property var named: ({})
  function hue(names, fallback) {
    var h = Model.pickNamedHue(root.named, names, String(root.bg))
    return h !== "" ? h : (fallback !== undefined ? fallback : root.accent)
  }
  readonly property color blue: hue(["blue", "cyan"], accent)
  readonly property color cyan: hue(["cyan", "teal", "blue"], accent)
  readonly property color magenta: hue(["magenta", "purple", "blue"], accent)
  readonly property color yellow: hue(["yellow", "orange"], warn)
  readonly property color orange: hue(["orange", "yellow"], warn)
  // Areas: one hue each, used sparingly (icon badges, chart lines).
  readonly property color hueDevice: blue
  readonly property color hueAccount: magenta
  readonly property color hueProjects: accent
  readonly property color hueLogs: yellow
  readonly property color hueToolchain: cyan

  property color success: "#7fb77e"
  property color warn: "#d9a44a"
  readonly property color error: urgent
  // The error hue at a saturation and lightness that stay red over any background: a pale urgent colour
  // tinted over a green theme otherwise mixes to brown. For fills and borders behind error content
  // (ErrorState; DiffView's removed lines use the same recipe). Text and glyphs keep `error`.
  readonly property color errorTint: Qt.hsla(urgent.hslHue, Math.max(urgent.hslSaturation, 0.7), 0.5, 1)
  readonly property color info: accent

  function levelColor(level) {
    switch (String(level || "")) {
    case "ok": case "ready": case "success": case "done": return root.success
    case "warn": case "warning": case "needs-setup": return root.warn
    case "error": case "failed": return root.error
    case "busy": case "loading": case "running": return root.accent
    default: return root.dim
    }
  }

  // Tinted background for pills/banners of a level.
  function levelFill(level) { return Util.alpha(levelColor(level), level === "info" || !level ? 0.08 : 0.14) }

  // ---------------------------------------------------------------- derive
  function _lum(c) { return 0.2126 * c.r + 0.7152 * c.g + 0.0722 * c.b }

  function _hsl(hex) {
    var c = Qt.color(hex)
    return { h: c.hslHue * 360, s: c.hslSaturation, l: c.hslLightness, c: c }
  }

  function _hueDist(a, b) { var d = Math.abs(a - b) % 360; return d > 180 ? 360 - d : d }

  function _pick(cands, target, avoidHues, maxDist) {
    var best = null, bestD = 999
    for (var i = 0; i < cands.length; i++) {
      var k = cands[i]
      if (k.s < 0.28 || k.l < 0.3 || k.l > 0.82) continue
      var bad = false
      for (var j = 0; j < avoidHues.length; j++) if (_hueDist(k.h, avoidHues[j]) < 14) bad = true
      if (bad) continue
      var d = _hueDist(k.h, target)
      if (d < bestD) { bestD = d; best = k }
    }
    return bestD <= maxDist ? best.c : null
  }

  function _synth(hue) {
    var a = _hsl(String(root.accent))
    var s = Math.max(0.38, Math.min(0.62, a.s * 0.8))
    var l = root.isDark ? Math.max(0.56, Math.min(0.68, _hsl(String(root.fg)).l * 0.85)) : 0.38
    return Qt.hsla(hue / 360, s, l, 1)
  }

  function derive(raw) {
    var cands = []
    var lines = String(raw || "").split("\n")
    for (var i = 0; i < lines.length; i++) {
      var m = lines[i].match(/^\s*([A-Za-z0-9_-]+)\s*=\s*["']?(#[0-9A-Fa-f]{6})/)
      if (!m || /background|foreground|selection|muted/.test(m[1])) continue
      cands.push(_hsl(m[2]))
    }
    var accentHue = _hsl(String(root.accent)).h
    var urgentHue = _hsl(String(root.urgent)).h
    root.named = Model.themeNamedColors(raw)
    root.success = _pick(cands, 135, [urgentHue], 35) || _synth(135)
    root.warn = _pick(cands, 42, [urgentHue, accentHue], 18) || _synth(_hueDist(accentHue, 42) < 16 ? 52 : 40)
  }

  property FileView _colors: FileView {
    path: Commons.Color.currentThemePath + "/colors.toml"
    printErrors: false
    onLoaded: root.derive(text())
  }

  property Connections _watch: Connections {
    target: Commons.Color
    function onAccentChanged() { root._colors.reload() }
    function onUrgentChanged() { root._colors.reload() }
    function onBackgroundChanged() { root._colors.reload() }
  }
}
