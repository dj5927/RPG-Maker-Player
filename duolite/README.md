# Duo Lite RPG Maker Player — development branch

This branch is independent of the released SteamOS and Android versions.
It is **not** a flashable firmware/OTA or a claim of physical device support.

## Architecture and source review (2026-12-30)

- **XP/VX/VX Ace:** keep the native BananaLinux-Duo MKXP-Z supervisor, its
  existing Ruby 1.8/1.9/3.1/3.2 choices, controller mapping, fonts, casefold
  handling, RTP, media save locations and menu/pause lifecycle. Reuse the
  RPG-Maker-Player schema-2 registry and shared Ruby preload via
  `rgss_profile.py` and `mkxp-profile-hook.rb`. Do not load the hook until
  the firmware's established parent-owned native launch is qualified.
- **MV/MZ:** primary candidate is [PMJS](https://github.com/bbbreaddd/pmjs)
  (MIT, separate dependency notices), pinned 5569021 / release
  v2026.12.15-065756.25.1. Its native SDL/GLES host runs JS/plugins with
  bundled Node. The upstream CLI supports separate game, state and save
  paths, and a pre-bootstrap `--patch` adapter. Our generator validates
  local JSON and uses the official `PMJS.plugins.interceptLoad` API for
  direct, active plugin scripts, without editing the game. Unknown plugins
  delegate unchanged. Core and HTML edits are deliberately refused in this
  backend until an appropriate tested extension point exists.
- **Alternative:** [QuixJS 0.7.0](https://github.com/lowlevel-1989/quixjs/tree/0.7.0)
  (GPL-3.0, original component licenses) runs both engines using
  JavaScriptCore, SDL2 and GLES. It can generate script order from HTML,
  explicit game TOML, control and memory limits, and a private asset overlay.
  The actual ARM64 binary rejected external ROM and save paths by design.
  Do not weaken its sandbox. Prepared ports must keep their ROM *inside*
  the port directory. The included headless QA copies only marked synthetic
  fixture projects, not a user's game library. Quix is not yet the default
  generic loose-folder launcher.
- **SteamOS v1.7.1 / Android a169:** the existing
  [central compatibility guide](../docs/CENTRAL_PATCH_DB_GUIDE.md),
  [JSON patch guide](../docs/PATCHES_JSON_GUIDE.md), Android
  `MvMzCentralPatches` / `MvMzGamePatches`, and
  `runtime/mvmz/compat_patch_loader.py` already support engine-specific
  matching and local manifest fallback. Keep this format; don't blindly
  import old JoiPlay patches with duplicate keys or broad replacements.
- **PortMaster:** the [Blackmoon Prophecy bundle](https://github.com/PortsMaster/PortMaster-New/blob/main/ports/blackmoonprophecyremake/blackmoonprophecyremake/pmjs.json)
  uses hashes of bootstrap inputs, composition files and asset index.
  Adopt the integrity model, not its game-specific rendering changes.
  The [Reborn launcher](https://github.com/PortsMaster-MV/PortMaster-MV-New/blob/main/ports/reborn/Pokemon%20Reborn.sh)
  separates config, controller mappings and runtime libraries.
  No wholesale import of a title-specific preset or destructive move.
- **ROCKNIX:** the full non-truncated next tree reviewed on this date has
  PortMaster integration and EasyRPG libretro, but no named MKXP/PMJS/QuixJS/
  NW.js package found. Its
  [PortMaster launcher](https://github.com/ROCKNIX/distribution/blob/next/projects/ROCKNIX/packages/apps/portmaster/scripts/start_portmaster.sh)
  imports controller mappings. Reuse the device mapping concept, not its
  filesystem paths or directory cleanup. Our target uses the Duo Lite
  controller database and existing BananaOS parent lease.
- **Kawariki / cicpoffs:** the existing
  [Duo MKXP reference review](https://github.com/dj5927/BananaLinux-Duo/blob/main/system/rpg/mkxp/REFERENCE-REVIEW.md)
  already covers selective Win32, keyboard, font and script corrections.
  Leave known fixes intact. No generic plugin deletion, false native DLL
  success, license/DRM bypass, or substitute Windows binary.
- **JoiPlay / Maldives:** [JoiPlay RGA](https://github.com/joiplay/rga)
  confirms a per-project metadata approach; our shared registry implements
  content matching instead of relying on folder names. The
  [Maldives Play listing](https://play.google.com/store/apps/details?id=net.miririt.maldivesplayer)
  describes automatic plugin fixes and user-defined scripts, but no public
  implementation was established. Learn from the workflow, not proprietary
  code. Preserve original assets and save data.

## Current entry points

```sh
python3 duolite/player.py inspect /path/to/project --data /path/to/scratch-data
python3 duolite/player.py pmjs-prepare /path/to/project --data /path/to/scratch-data
python3 duolite/player.py rgss-route /path/to/project/Game.ini --data /path/to/scratch-data
python3 duolite/test_player.py -v
```

`inspect` never executes game code. It reports engine, exact entry, content
hashes, enabled plugin names and native-module references. It recognises
loose XP/VX/VX Ace, MV root/www/data/www and MZ. Unknown or ambiguous
projects, conflicting case variants and unsafe links are rejected.
`pmjs-prepare` writes a private per-game configuration and adapter
and prints an **unexecuted** argument vector. `rgss-route` prints the
existing firmware route. No live display, audio, pad or OTA is invoked.

User-editable registry on the target design:
`/data/banana/rpgmaker/_compat/patches.json`. Matching schema-2 profile
requires both original System+Scripts (RGSS) or System.json+plugins.js
(MV/MZ) hashes; a local `rpgmp-patches.json` remains schema-1 fallback.
Unknown versions are not matched by name. The template is disabled.
Profile data is local; generated adapters may contain user-owned game
source and must stay private.

PMJS initial baseline disables optional offline asset preparation, so it
does not impose a heavy first-launch preparation pass before measurements.
Quix supports optional bounded FPS, texture budget, memory and WebGL settings.
Do not assume those are equivalent PMJS settings. The runtime choice stays
per-game, not a global downgrade.

## Tests and runtime pins

The official release archives may be placed in the ignored local
`.duolite-qa/` directory. Do not commit or publish downloads as part of this
source branch. Verify their SHA-256:
- [QuixJS ARM64 0.7.0](https://github.com/lowlevel-1989/quixjs/releases/tag/0.7.0):
  `724014d98f48cc6a8644298122eefc57e5c830188b7188f7b72dfed94157c138`.
- [PMJS ARM64 5569021](https://github.com/bbbreaddd/pmjs/releases/tag/v2026.12.15-065756.25.1):
  `0395b4d926740196659fcf3f84788dde4ef8cbd13843afc89ec8c8677a280a46`.

`qa_arm64.py` uses QEMU user mode and the host ARM64 Debian/Ubuntu libraries
to inspect ELF dependencies and execute actual ARM64 release components;
`qa_rgss.py` tests the existing shared preload with local Ruby versions.
Host/ARM64 dummy tests are not physical frame-rate measurements.

Recorded verification: 11 Python unit tests; 27 RGSS profile cases across
Ruby 1.8.7, 1.9.3 and 3.2.3 (3.1 still pending); PMJS ARM64 package
inventory/native-addon self-test (317 files); two actual Quix ARM64 synthetic
MV/MZ boots, profile enable/disable and localStorage reopen; actual PMJS
ARM64 Node plugin interceptor tests for both engine labels. These are
synthetic workloads, not commercial game compatibility or physical FPS tests.
The x86_64 Quix release is not compatible with the Ubuntu 24.04 QA host
(GLIBC_2.43/ICU77); ARM64 portable quix and node report max GLIBC_2.28.

## Duo Lite display and save integration checkpoint

The actual [Beta 74 firmware](https://github.com/dj5927/BananaLinux-Duo/tree/v0.8.0.42-beta74)
has a qualified native RPG owner route for EasyRPG/MKXP. Its upper DSI-1
portrait panel is logically rotated 270 degrees; the lower panel is DP-1.
PMJS's pinned supervisor originally forwards only stdin/stdout/stderr and
IPC to its Node worker, losing the inherited display descriptor. The candidate
`pmjs-supervisor-lease.patch` and `pmjs-parent-fd.cjs` forward the already
qualified upper-panel descriptor to the child at FD 4, with a matching
environment value. Install the helper under the patched runner/process
directory as duolite-parent-fd.cjs. The helper does not open a GPU device or
grant permissions. The patch dry-run matched the pinned ARM64 package;
actual ARM64 Node verified descriptor transfer to a harmless child using
/dev/null, and rejects that non-DRM descriptor in normal operation. No real
DRM lease was used in QA.

The native SDL rendering/rotation path, F-menu pause/resume and audio
ownership still require end-to-end validation; suspending the entire worker
would interfere with its supervisor heartbeat, so do not treat SIGSTOP as a
qualified menu implementation. The shipped firmware remains unchanged.

PMJS preparation checks both the state and save directory ancestry and refuses
unsafe links or non-directory ancestors. A regression test verified that a
linked save root does not write into the linked destination. The save ID is
stable under a changed mount prefix only if the path relative to data remains
unchanged; moving/renaming a game creates a new ID. Do not silently claim
existing saves or merge different engine backends. Explicit verified import
is needed for moved games and format changes.

## Required before shipping

1. Integrate native renderer with the parent-owned Duo Lite display lease,
   upper portrait panel transform and lower menu. Compare the existing
   EasyRPG native owner contract; do not run unrestricted KMS or alter
   DRM, bootloader, GPU permissions, kernel or existing menu state.
2. Use the actual packaged Duo Lite SDL2/Mesa/ALSA build. Validate
   upper/lower display, pause/resume, F menu, exit, audio and input before
   advertising support. Keep separate RGSS/MV/MZ logging and failure reports.
3. Add library scanner entry and compact global/per-game settings in
   Banana's existing style; select MV/MZ via content, not Game.exe.
4. Test actual legitimately supplied RPG Maker games, Korean paths,
   MV 1.6.x/MZ Pixi versions, save/reopen/rollback, script-heavy and
   graphics-heavy titles. Keep per-backend saves separated until their
   native formats and config semantics are verified. Existing game saves
   must be explicitly imported and hash-verified; no automatic overwrite.
5. Build reproducible firmware packages from pinned sources with the full
   applicable licenses/notices and corresponding-source obligations.
   Do not bundle game data, commercial music/assets or local generated
   adapters. Only publish an installable candidate after package, device
   and standard OTA verification. No firmware mainline change in this phase.
