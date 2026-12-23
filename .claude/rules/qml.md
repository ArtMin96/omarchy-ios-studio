---
paths:
  - "**/*.qml"
  - "lib/**/*.js"
---
# QML rules

APIs: [docs/components.md](../../docs/components.md). Wiring: [docs/development.md#qml-wiring](../../docs/development.md#qml-wiring).

## Data

- Services own data, pages show it. Data that two pages need lives in a service in `services/` as a
  `Resource` property; a page gets `required property var app` and reads `app.<service>`, never calls the
  helper for data a service already has.
- Backend data goes through `core/Resource.qml` + `components/common/StateView.qml`, not hand-rolled
  `status` strings with Skeleton/ErrorState/EmptyState. Fetch with `app.device.fetcher(cmd, args)` or
  `app.cli.fetcher(argv)`; `args`/`argv` may be functions read at each load.
- Refresh after an action with `resource.load(true)` (it queues one more fetch if one is running) or
  `invalidate()`; `reset()` when the device switches. Don't add re-run flags.
- Every async surface has loading, empty and error states; errors show the plain `message` and its fix button.

## Shared helpers (use them, don't re-implement)

- `app.toastError(err, prefix)` as the error callback: `app.cli.call(argv, "", ok, app.toastError)`.
- `app.copyText(text, label)`, `app.openPath(path)`, `app.showInFolder(file)`.
- `app.confirm({...})` for every destructive action (Cancel is the default).
- `Util.fileUrl(path)` (qs.Commons) for `Image.source`, never `"file://" + path`.
- `Model.clock(sec)` / `Model.elapsedSeconds(t)` for timers; `Model.formatBytes`, `relativeTime`,
  `errorMessage`, `plural` and the rest of `lib/Model.js` before writing a new formatter.
- `CommandCheck.check(name)` / `CommandCheck.found[name]` to ask whether a program is on PATH.

## Performance

- Pages and tabs load lazily (`Loader`, asynchronous). A view that does work takes `property bool active`
  and gates on it: `Resource { active: root.active && … }`, `Timer { running: root.active && … }`. Hidden
  views make no requests and run no timers.
- Long or unbounded lists are `ListView`s (virtualized), not `Repeater`s. `Repeater` is fine for short,
  fixed lists (a handful of rows).
- Streaming buffers change in place (`push`/`splice`, `ListModel.append` of a batch), never copied per
  update, and have a cap (see `components/common/LogView.qml`). Batch frequent events before they hit the model.
- Nothing animates unseen: an `Icon` with `spinning` turns only while it's visible and the window isn't
  hidden; bind a StatusPill's `level: "busy"` to work that is running (never leave it on a hidden pill), and
  gate your own animations and timers on `visible`. A hidden spinner keeps the whole window redrawing.

## Files and imports

- Imports between repo folders are relative so qmllint can follow them: pages import `"../components/common"`;
  `components/<area>/` imports `"../common"` and `"../../core"`; `lib/Model.js` as `Model` with the right `../`.
- A new folder must be imported from a file `shell.qml` already reaches, or its types are "not a type" at runtime.
- `calls.qml` and `components/calls/` never import `components/common`, `pages` or `qs.Ui`: Quickshell reads every file of
  an imported folder before the first frame. They import `components/base`, a folder with only a `qmldir` naming the
  parts of `components/common` the popup shares.
- A new file in `components/common/` needs its line in `components/common/qmldir` (`Name 1.0 Name.qml`);
  `tests/qml/test_calls_popup_start.py` says which.
- A widget used by a second area moves to `components/common/`. Check new component names against
  `/usr/lib/qt6/qml/QtQuick/Controls/Basic/` (hence `Theme`, `FilterField`, `ProgressTrack`, `PageTabs`).

## Look and detail

- Sizes from `Style.font.*` and the `Theme` tokens (`controlHeight`, `rowHeight`, `badgeSize`, `cardPadding`…),
  spacing from `Theme.gap*` (`Style.space(px)` only for one-off sizes), colours from `Commons.Color.*` or `Theme.*` (`Theme.levelColor(level)` for ok/warn/error/info/busy). No hard-coded pixels, ms or hex colours.
- Radii: `Theme.radius` (surfaces), `Theme.radiusSmall` (nested rows, fields, tab hovers), `Theme.radiusLarge`
  (sheets, dialogs); pills (`height / 2`) for buttons, chips, badges, meters. Never `Style.cornerRadius` (0 when
  Hyprland rounding is off).
- Form controls: `AppSwitch`, `AppTextField`, `AppSelect`, `AppNumberField`, `AppCheckbox`, `ButtonGroupLite`,
  `FilterField` from components/common, never the kit's `ToggleSwitch` / `TextField` / `Dropdown` / `NumberField`
  directly. Controls and buttons share 28 px (`compact` 24).
- Spacing from `Theme.gap*` (`gapXs` 4 … `gapXxl` 24): `Theme.buttonGap` between buttons in a row,
  `Theme.iconGap` from an icon to its text; don't stack a Layout margin on a Card's padding.
- One left edge per page: title, section headers, cards and row glyphs. Row anatomy: glyph or `IconBadge` in a
  `Theme.badgeSize` column, `Theme.gapLg`, title and subtitle, then right-aligned meta and actions `buttonGap` apart.
- Rows in a Card line up with its content edges through `ListRow { bleed: true }` / `QuietNote { bleed: true }` /
  `ErrorState { banner: true; bleed: true }`, never negative `Layout` margins; header actions already end on the
  content edge (`Theme.ghostBleed`). The only `-Theme.rowPadX` margins are a ListView of bleeding delegates and
  hand-built rows that bleed the same way (listed in docs/components.md › ListRow), both sides, with a comment.
- Durations via `Theme.dur*` (`durPress`, `durHover`, `durBase`, `durSlide`, `durEnter`, `dur(ms)`), never raw
  ms, so reduce-motion works; sliding things use `Easing.Bezier` with `Theme.ease`.
- Depth from alpha layers (`Theme.surface`/`surfaceHover`, `hairline`, `tintFill`/`tintBorder`), no shadows.
  Category hues (`Theme.hueDevice`…) only for icon badges and charts; one prominent card and one solid primary
  button per view. Reuse `IconBadge`, `StatTile`, `LinkTile`, `Card { badge; collapsible; prominent }` and
  `ListRow { glyphBadge; trailingOnHover }`, `SheetHeader`, and `Keycap` / `KeyCombo` for shortcuts before drawing
  your own (docs/components.md › Design language).
- Icons sit vertically centred with their text; gaps and indents use the same tokens as neighbouring rows;
  text wraps or elides cleanly at narrow widths.
- No clutter: fold new controls into existing ones (the split Run button, a ⋮ menu) before adding buttons.
- Check the view in demo mode (`IOSSTUDIO_DEMO=ready qs -n -p .` with private XDG folders, see CLAUDE.md)
  with zoomed screenshots, and review them yourself before calling it done.

## Checks

- `/usr/lib/qt6/bin/qmllint path/to/File.qml`: must exit 0; read the warnings for your file and don't add
  new ones (unresolved `qs.Commons`/`qs.Ui` warnings are expected without the symlinks).
- `.venv/bin/pytest tests/qml` when you touch `core/Resource.qml`, a service or a `lib/*.js` file; add a
  `tst_*.qml` there for new logic in them, and in `tests/qml/ui/` for clicks and keys.
