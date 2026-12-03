# Why did I build this?

You may be wondering why I built this patch and that's a fair question.  I built
this because it felt unfair for Gameloft to have the last task of the star path
require visiting a temporary event island that ended about 1 month ago.  I didn't
initially develop this hoping Gameloft would fix it themselves but with about a
week left we're running out of time for them to do the right thing and
I don't want the community to be stuck.

This patch is designed to be temporary, it only modifies the running code not
the game files so if your game crashes, your computer loses power or anything
else, there's nothing to uninstall.  It's also setup with a safety measure
to verify that your installed version matches mine and that it's before
**December 11, 2026** because after that the star path is definitely over
and there's no point using this patch.

There are two limitations:
1.) I only own the Steam version of the game.  This will not
work with the Epic game store, Microsoft Store, MacOS, Apple Arcade
or other console versions.  If there is ehough demand for one of the non-console
versions I can work with that person to allow the patcher's safeguards to
accept that version.  Submit a [version/storefront request](https://github.com/gearheart89/ddv-haunted-festival-launcher/issues/new?template=unsupported-version.yml).

2.) Gaining access to the island does not restart any of the spawn timers and I
will not be supporting attempts to do so.  This patch was intended to restore
access to the island to check off the star path task and that's it.

See you in the Valley!


# Haunted Festival Launcher

**v1.0.0 — Steam/Windows x64**

[Download the release](https://github.com/gearheart89/ddv-haunted-festival-launcher/releases/tag/v1.0.0)
and extract `HauntedFestivalLauncher-v1.0.0-win-x64.zip`, or download the
standalone executable and its accompanying notices. Release checksums are in
`SHA256.txt`. No Python installation is needed to run the executable.

Double-click **HauntedFestivalLauncher.exe**. A brief welcome screen explains
that the patch is temporary and offers **Next** and **Close**. Nothing is
launched or patched on that welcome screen. Choosing **Next** opens a separate
acknowledgement page explaining that island access does not restore spawning
for blue skeleton fish, white roses, or raven/crow feathers. Check the
acknowledgement there to enable **Patch** and begin. That page also offers
**Back** and **Close**. The acknowledgement is required each time you open
the launcher.

After acknowledging and choosing Patch, the launcher checks compatibility, starts Disney Dreamlight
Valley through Steam if needed, and enables temporary festival access
automatically. Load your single-player save normally. There is no need to switch
back to the launcher. It minimizes after confirming that access is enabled.

Use the festival portal in the Plaza yourself; the launcher never initiates
travel, completes tasks, claims rewards, or plays inputs.

## Temporary festival well visibility fix

Version 1.0.0 includes a narrow workaround for the Haunted Floating
Festival's fast-travel well becoming invisible after camera fading. It keeps
normal camera fading while preventing two parts of that one well from
interfering with each other. It can also repair that well's already-invisible
state after its current fading finishes.

The workaround runs only for that exact well while you are on the festival
island in single-player. It does not change Main Valley wells or other wells.
Leave the launcher running, minimized, to keep the workaround active. Closing
DDV removes it; nothing is installed in the game files.

## Item spawning is not restored

Enabling festival access does **not** restart the expired item-spawning
schedules. Haunted Skeleton Fish, white roses, and crow feathers may remain
unavailable on the island. This public release restores access for the Star Path
visit requirement and includes the well visibility workaround; it does not
restore all festival activities or puzzles.

Restarting those item spawns is outside the scope of this public release.

When DDV exits or crashes, the launcher returns with a 15-second countdown and
**Restart DDV** / **Close now** buttons. Restart performs the checks again.
Closing the launcher while DDV is running leaves the applied memory override in
place until DDV closes. Monitoring ends when the launcher closes.
The well's duplicate-fading prevention ends too, so its visibility problem
could recur if you close the launcher while continuing to play.
The patch applies only to the current game session. Close DDV to remove it;
there is no unpatch process.

## Compatibility

- Windows 64-bit, Steam DDV only.
- Exact build: `releases_1.26ex-v1.26.2-6-g77de7caf1acf-incremental-22`.
- Allowed through **December 10, 2026**, inclusive, according to the computer's
  local date. Starting December 11, the launcher refuses before starting or
  patching the game. Festival availability also ends at local midnight as
  December 10 becomes December 11, even if DDV is left running.
- Exact hashes for the executable, engine, IL2CPP metadata, item/configuration
  data, addressable catalogs, and identified Halloween festival assets/layouts.
- Presence and size checks for the build's complete installed addressable asset
  inventory. Missing or incomplete assets cause refusal. Other bundles do not
  receive a complete content hash check.
- A different version, altered critical files, unavailable assets, or multiple
  DDV processes cause refusal. There is no force/bypass option.
- After a Steam launch, compatibility is checked again before attachment, even
  if the installation path is unchanged, to catch updates during startup.

Steam and all of its configured library locations are discovered automatically.
If discovery fails, select `ddv.exe` when prompted. If Steam cannot be found, the
launcher tries that executable directly; Steam's own startup requirements still
apply. No Python installation is needed for the packaged executable.

## What changes

The cached `HauntedFloatingFestival2026` definition's end date changes in
DDV's process memory. Its end date is the end of December 10, 2026, in the
computer's local time zone, matching the launcher cutoff. Closing DDV clears
the memory override. The launcher rechecks that
cached definition at most once every two seconds and handles replacement of
the cache without repeatedly scanning the save or world.

The well workaround temporarily excludes only the selected festival well's
outer wrapper from camera-fading detection, leaving its visual child as the
single normal fading owner. If needed, it returns that well's four structure
renderers to their clean, already-loaded source materials after active fading
finishes. Source materials and water effects are not edited. Well discovery
is cached and is only attempted in the exact festival scene. No fading
workaround is applied in multiplayer.

No game or save files are edited. The computer and game clocks remain unchanged.
Normal gameplay can still save quest progress and items obtained during the
session. Closing DDV clears the memory override, but does not undo gameplay.

The launcher records local status/error diagnostics at
`%LOCALAPPDATA%\DDVFestivalLauncher\launcher.log`. Logs contain compatibility,
process/module location, and patch status, not account credentials or save data.

## Validation status

The packaged executable has successfully patched at the title menu, before
loading a save. The game reported the festival as visible and playable; after
loading the save, the player confirmed that the Plaza portal was present.
Nineteen automated tests cover compatibility refusal, expiry, missing/damaged
assets, process polling, Steam updates during startup, and restart/exit states.
Eleven additional tests cover the well workaround's exact scene and
owner scope, multiplayer exclusion, streaming retries, scene changes, cleanup,
waiting for active fades before material repair, and the case where an inactive
multiplayer provider exists during normal single-player play. The underlying temporary
workaround passed two live fading cycles during investigation. The corrected
standalone executable has now started DDV through Steam, enabled festival
access, and reported the festival well workaround ready in a fresh game
process. The player confirmed that the well continued working. The diagnostic
helper was attached only to the previous game process and was not responsible
for this packaged test's result.
The corrected public helper has also been exercised directly in the running
game: it repaired an already-invisible well and the player confirmed that the
well stayed visible after normal camera fading. A provider's existence alone
is not treated as an active multiplayer session.
The packaged verifier also passed three release checks: a wrong build was
rejected before checksum verification started; a correct build with one byte
changed in a copied executable was rejected despite identical file size; and
the unmodified installation passed. The original files were unchanged.

A fresh launch through Steam and automatic patching have also succeeded. An
intentional game exit during compatibility checking was detected and the
launcher automatically closed after its countdown.

The player has confirmed travel through the portal and credit for the Star Path
visit objective. On December 2, 2026, the player also confirmed completion of
return travel, repeated well fading, entering/leaving buildings, returning to
the Main Valley, launcher closing, DDV exit detection, and the **Restart DDV**
button with the well workaround attached. These are user-verified manual checks
in addition to the recorded observations and automated tests above.

The launcher validates build compatibility; this cannot guarantee that all
festival gameplay or quest interactions are safe. This utility is for
single-player use.

## Developer build

Build requirements: Python 3.14 x64, Frida 17.18.0, PyInstaller 6.22.3, Tkinter.
Install build dependencies with `py -3 -m pip install -r requirements-dev.txt`.
Run the checks from this folder:

```powershell
py -3 -m unittest test_launcher -v
node test_well_fix.js
```

The JavaScript checks use Node.js 24. These tests do not need a game
installation and do not patch or start DDV. GitHub Actions runs them on Windows.

`manifest.json` is a pinned release input. Do not regenerate it for another
version to bypass the supported build. `build_manifest.py` independently refuses
an unexpected engine hash or build before generating it.

Build with `build.ps1`. The output is a single executable in `dist`. It bundles
the runtime, manifest, and patch script; ship the executable and this README.
Include `LICENSE`, `THIRD_PARTY_NOTICES.txt`, and `third_party/` with distributions.
Run `py -3 package_release.py --directory dist` to create the release ZIP and
checksums from an already-built executable. For a different build output
folder, pass that folder to `--directory`.

During the initial scan, the launcher explains that it is checking whether the
installed DDV matches the exact version the temporary patch expects. It keeps
that explanation visible while checking the required game files and assets.

The local calendar gate is an expiry policy, not a tamper-proof online license.
The utility makes no separate server request to obtain the date.

### Testing the distributed verifier

The build number is checked before hashing any installed file. A version mismatch
stops without calculating checksums. Any checksum mismatch stops before launching
or attaching to DDV.

`test_release.py` exercises the packaged executable with a wrong-version fixture,
a correct-version fixture with one byte changed in a copy of `ddv.exe` (same file
size), and the unmodified installed game as a read-only positive control. It never
runs the copied game executable. Reports record the rejection reason and whether
checksum verification started.

The executable's `--verify-installation DIRECTORY --verification-report FILE`
diagnostic mode runs the same compatibility verifier without creating a patch
worker, starting the game, or attaching to any process. Reports must be new files
outside the installation being checked. There is no option to override the
embedded version or expected checksums.

## Support and license

[Report a launcher bug](https://github.com/gearheart89/ddv-haunted-festival-launcher/issues/new?template=bug_report.yml)
or [request an unsupported version/storefront](https://github.com/gearheart89/ddv-haunted-festival-launcher/issues/new?template=unsupported-version.yml).

The launcher source is released under the [MIT license](LICENSE).
Third-party components retain their own licenses; see `THIRD_PARTY_NOTICES.txt`
and `third_party/`. This is an unofficial utility and is not affiliated with
Gameloft or Disney. No game assets or save files are distributed in this repository.
