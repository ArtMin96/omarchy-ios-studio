# The SDK version apps record

Every app says in its executable which iOS SDK it was built with. iOS 26 and later show an app built with an
older SDK in a compatibility mode: the old tab bars and controls, no Liquid Glass. Apps built on Linux with xtool 1.x
said their deployment target there (`minos 17.0 sdk 17.0`) although the SDK was 27.1, so they always got the old
look. Setup repairs this by itself.

## What changes for your apps

After the repair, the next build of each app records the real SDK (`minos 17.0 sdk 27.1`), and iOS shows the app in its
current design, as it does for an app built with that Xcode on a Mac. The minimum iOS version stays the same. Check
custom bars, toolbars and backgrounds after that build. You don't need to clean: the next build notices the changed linker
script and links the app again. An app already on your iPhone keeps its look until you build and install it again.

## Keeping the old look

Apple's switch for this is `UIDesignRequiresCompatibility` in the app's `Info.plist` (the file `infoPath` in `xtool.yml`
names):

```xml
<key>UIDesignRequiresCompatibility</key>
<true/>
```

Don't count on it with this SDK. Whether iOS still honours the key in apps built with the iOS 27 SDK, the one iOS Studio
uses, is unverified: it hasn't been tried on an iPhone, and the SDK's files don't mention the key. If iOS ignores it, the
way to a particular look is to style the views yourself.

## How it works

`swiftc` gives clang the SDK as `--sysroot`, but clang takes the SDK version for the linker's `-platform_version` only
from `-isysroot` or `SDKROOT`. Without it, clang passes the deployment target twice
([xtool#351](https://github.com/xtool-org/xtool/issues/351),
[omarchy-apple-dev#170](https://github.com/joshuaswarren/omarchy-apple-dev/issues/170); fixed only in the xtool 2 beta).

Every link goes through `toolset/bin/ld64.lld` in the SDK bundle, a small shell script by xtool that starts the real
linker. `sdk_version.repair()` adds a marked block to it. When a link names the same version twice, the block adds a second
`-platform_version` with the SDK's own version, and the linker takes the last one.

- The versions for iPhone, simulator and Mac come from each SDK's `SDKSettings.json` and are written into the script
  when it is repaired. A link takes a few hundredths of a second longer at most.
- A platform without a readable `SDKSettings.json` keeps its arguments. So do links that already name another SDK version,
  and the `-r` calls that combine object files.
- Very long links arrive as an `@file` of arguments. The block finds the version in that file
  with one `grep`, so 10,000 object files cost no more than a few.
- The write is atomic and keeps the file's mode. SwiftBuild sees a new linker file and links again, without compiling.
- Only the script xtool is known to write (by its SHA-256) is changed. An unknown one is left alone, and the iOS SDK row in Setup says so.
  A script that handles `-platform_version` itself counts as fine.

## When it runs

- `setup check`, which the app runs when it starts and agents run through `ios_status` and `ios_toolchain_check`. This is how
  an SDK installed earlier gets the repair, once. It is the only thing `setup check` ever
  changes (besides its own cache files).
- At the start of every `setup install`, and again after each step, because an SDK build or repair puts xtool's own script back.
- At the end of every SDK repair (`installers.run_sdk_repair`), also the one that puts the old build tools back when an
  update of the iOS build scripts fails.
- Before every build, for one that starts before any `setup check` ran. If it can't write the script, the build goes on.

Only `$XDG_CONFIG_HOME/swiftpm/swift-sdks/darwin.artifactbundle` (`~/.config` by default) is repaired, and nothing in demo mode or in
a dry run. If the script can't be written, the iOS SDK row shows **Repair**.

## What else links

- Hot reload links its patches through the same script, also with a command captured before the repair, so patches record the
  same SDK as the app.
- Unit tests run on the computer with Linux's linker and aren't affected. The debugger and the project check don't read
  the recorded version.

## Limits

- An iPhone's own reaction (the new design after the build) isn't covered by the tests.

## Code and tests

- `helper/iosstudio/features/setup/sdk_version.py`: the block, its state and the repair. Called from `check()`, `Ctx.refresh()` and
  the SDK row in `setup/steps.py`, `run_sdk_repair()` in `setup/installers.py` and `do_build()` in `projects/build.py`.
- `tests/helper/test_setup_sdk_version.py`: xtool's real script (`tests/fixtures/setup/xtool-ld64.lld`) in front of a fake
  linker, Setup's flows, and a real link where Swift and the iOS SDK are installed.
- `tests/support/macho_version.py`: reads `LC_BUILD_VERSION` from a built file.
