# Test your app with other display settings

Dark mode, large text and Reduce Motion are where layouts break, and switching them by hand on the phone for every
check gets old. iOS Studio changes them for you, remembers your own settings and puts them back.

In the app it's iPhone › Appearance; agents use `ios_appearance_get` and `ios_appearance_set`, and
`ios_screenshot_matrix` varies some of them by itself (see
[screenshot-compare.md](screenshot-compare.md#matrix-one-launch-per-config)). They're the iPhone's real settings,
so every app on it is affected.

## What you can change

| Setting | Values | Can iOS Studio read it? |
|---|---|---|
| Appearance (`style`) | light, dark | yes |
| Text size (`textSize`) | the 7 normal sizes (`extraSmall` … `large`, iOS's default … `extraExtraExtraLarge`) and the 5 accessibility ones (`accessibilityMedium` … `accessibilityExtraExtraExtraLarge`) | yes |
| Reduce Motion, Reduce Transparency | on, off | yes |
| Show borders (`showBorders`) | on, off: outlines the layout of every view | yes |
| Colour filter (`colorFilter`) | off, Protanopia (red/green) at full strength | yes |
| Increase Contrast | on, off | no |
| Liquid Glass opacity (`liquidGlass`) | 0 to 1 | no |

Protanopia is the only filter name known to work; another filter you already use is shown and put back as it was.

**What it needs.** Developer Mode and Apple's developer disk image, which iOS Studio mounts. The service behind this
(`com.apple.coredevice.configuration`) is only in the images made for iOS 27 and newer. A setting the phone refuses
isn't shown.

## Your own settings

- Before the first change of a setting, its value is saved on this computer, in
  `~/.local/state/ios-studio/appearance/<udid>.json`. If that can't be written, nothing is changed. The file
  survives a crash or a restart, and is deleted once everything is back. There's one small file per iPhone.
- **Restore** puts everything back at any time. Each changed row says what yours was. Changes stay until then, also
  when you close iOS Studio; the tab shows how many there are.
- **Increase Contrast and Liquid Glass can't be read.** iOS only takes a new value, so nobody can know what yours was.
  Until you change them they show no value, and Restore sets them to off and 1.0 and says so. If you use other values
  yourself, set them again in the iPhone's Settings.
- iOS reports the appearance as light or dark, never as Automatic. If yours follows the time of day, check
  Settings › Display & Brightness after restoring.
- With a colour filter that is switched off, iOS doesn't say which one is chosen. After testing with Protanopia, that
  may be the one selected (but off) in Settings › Accessibility.
- Put a setting back on the iPhone yourself, and iOS Studio notices and forgets it.

**Temporary changes.** The screenshot matrix holds its changes: when it ends, is cancelled or fails, when the agent's
session ends, or after 30 minutes without a change, the settings go back to what they were before it (which can be
something you picked in the Appearance tab). While it runs, other changes are refused, but Restore works. If the
iPhone can't be reached at that moment, the settings go back as soon as it's connected again, also after another iPhone
was selected in between or the iPhone service was restarted. An iPhone that was restarted needs the developer image
again; if this computer has to download it first, the settings go back after that.

## For agents

- `ios_appearance_get()`: every setting (`null` = unknown), `changed` with the user's own values, `unavailable`.
- `ios_appearance_set(style=, text_size=, increase_contrast=, reduce_motion=, reduce_transparency=, show_borders=,
  color_filter=, liquid_glass_opacity=)` changes only what's passed. `ios_appearance_set(restore=true)` puts the
  user's own settings back; do that when you're done.

A typical check: `ios_appearance_set(text_size="accessibilityExtraLarge")`, then `ios_screenshot` and
`ios_a11y_audit`, then `ios_appearance_set(restore=true)`.

## Errors

| Code | Meaning |
|---|---|
| `ddi-outdated` | The developer image on the iPhone is older than this service. Update developer image replaces it (agents: `ios_device_prepare(update_image=true)`). |
| `service-missing` | This iPhone doesn't have the service, and no newer image adds it. |
| `appearance-unavailable` | The iPhone answered for no setting. Unlock it and try again. |
| `not-supported` | This iPhone's iOS refused that setting. |
| `busy` | A screenshot matrix is changing the settings. |
| `developer-mode-off`, `ddi`, `ddi-downloading`, `ddi-download`, `locked`, `unreachable` | As everywhere (see [deviced-protocol.md](../deviced-protocol.md#common-error-codes)). |

## Demo mode

The made-up iPhone starts light, with Large text and everything else off, and follows the same rules. Its settings are
kept in memory; its screenshots don't change with them.

## Code

`helper/iosstudio/device/features/appearance/`: `core.py` (values, what is remembered, holds, restore), `real.py`
(pymobiledevice3's `ConfigurationService`), `demo.py`. The commands are in
[deviced-protocol.md](../deviced-protocol.md#appearance). UI: `components/device/DeviceAppearanceView.qml`. MCP:
`mcp/iosstudio_mcp/tools/appearance.py`, `backends/appearance.py`.
