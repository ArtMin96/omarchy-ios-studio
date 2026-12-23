# Feature pages

One page per feature: what it does, how it works, its limits, the agent (MCP) tools and where the code and
tests are. For the overall picture see [ARCHITECTURE.md](../../ARCHITECTURE.md); for the user-facing walkthrough
see [guide.md](../guide.md).

| Page | Feature |
|---|---|
| [agent-instructions.md](agent-instructions.md) | `AGENTS.md` and `CLAUDE.md` in new and converted projects, the `verify_change` prompt |
| [app-console.md](app-console.md) | What your app prints (`print()`, stdout and stderr) in Logs › Console and `ios_app_console_read` |
| [app-icon.md](app-icon.md) | The app icon from any image: a 1024×1024 PNG without transparency, `iconPath` in `xtool.yml` |
| [app-data.md](app-data.md) | An app's UserDefaults and SwiftData / Core Data stores, editing a default, wipe and clean reinstall |
| [appearance.md](appearance.md) | Testing in dark mode, large text, high contrast and more, and putting the iPhone's own settings back |
| [calls.md](calls.md) | iPhone calls on this computer over Bluetooth: the popup, the Calls page with recent calls and contacts, pairing, limits |
| [crash-symbolication.md](crash-symbolication.md) | File and line numbers for your app's frames in crash reports |
| [editor-debugging.md](editor-debugging.md) | Debug in editor: breakpoints in VS Code and Zed through lldb-dap |
| [editor-setup.md](editor-setup.md) | Swift completion in Zed, Neovim and VS Code |
| [format-lint.md](format-lint.md) | Format with swift-format, style findings from swift-format and SwiftLint |
| [hot-reload.md](hot-reload.md) | Hot reload on the iPhone: saved Swift code swapped into the running app, what can't be reloaded |
| [omarchy-plugin.md](omarchy-plugin.md) | The Omarchy plugin: a bar button that opens iOS Studio or installs it |
| [packages.md](packages.md) | Swift package dependencies: list, add by URL, update, resolve, remove |
| [phone-controls.md](phone-controls.md) | Clipboard, rotate, restart, GPX routes, sysdiagnose and Darwin notifications |
| [project-build-settings.md](project-build-settings.md) | Projects that build through their own scripts: prebuild command, environment, open-file limit |
| [project-check.md](project-check.md) | Config mistakes found before building (`xtool.yml` keys, usage descriptions, icon, entitlements) |
| [run-presets.md](run-presets.md) | Saved launch arguments, environment, language and region per project |
| [screenshot-compare.md](screenshot-compare.md) | Screenshot baselines, visual diffs and screenshot matrices |
| [sdk-version.md](sdk-version.md) | Apps record the real iOS SDK version, so iOS shows them in its current design |
| [toolchain-updates.md](toolchain-updates.md) | Toolchain updates on the Tested or Latest channel: daily check, verified installs, rollback |
| [ui-inspect.md](ui-inspect.md) | The screen as data, pressing elements, Apple's accessibility audit |
| [unit-tests.md](unit-tests.md) | Unit tests of Foundation logic on the computer with `swift test`, the "App with unit tests" template |
| [watch-mode.md](watch-mode.md) | Compile on save |

Related pages outside this folder: [camera-testing.md](../camera-testing.md) (feeding camera code test images),
[mcp.md](../mcp.md) (every agent tool), [deviced-protocol.md](../deviced-protocol.md) (device daemon commands)
and [setup-steps.md](../setup-steps.md) (what Setup installs).

A new feature gets a page here and a row in this table, in the same pull request.
