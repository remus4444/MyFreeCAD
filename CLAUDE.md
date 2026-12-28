# MyFreeCAD

The user's own version of FreeCAD: official FreeCAD plus their fixes and features as addons in `mods/`. Agents do all the work in this repo. The user states what they want and tries the result in FreeCAD.

FreeCAD's source is not here, so an update needs no merge or rebuild. A fix that can only be made in FreeCAD's C++ needs a patched build: ask the user before starting one.

## Rule: archive before adapting to a new FreeCAD

`FREECAD_VERSION` names the one FreeCAD version this branch is for. Before the first change made for any other version, patch releases included, the state for the old version must be saved as the branch `freecad-<old version>`, for example `freecad-26.3.0`.

`./myfreecad adopt --app <new FreeCAD.app>` does this. It archives `main` under that name, pushes the archive to origin, sets `FREECAD_VERSION` to the new version and clears `tested_with`. The user has approved that push. Always use the command, never do it by hand.

- `test` and `install` refuse any version other than `FREECAD_VERSION`, and `check` doesn't record it. Run `adopt`; don't edit `FREECAD_VERSION` or work around the refusal.
- Archives are frozen: never commit to, move, rebase or delete one.
- If `adopt` refuses, fix the cause it names. Don't create the branch yourself.

## Moving to a new FreeCAD

1. `./myfreecad latest` shows the newest release. Get the new app without replacing the old one.
2. `./myfreecad check --app <new app>` changes nothing. It shows which bugs FreeCAD fixed itself and which features break.
3. From an up-to-date `main`, or a new branch at the same commit: `./myfreecad adopt --app <new app>`.
4. Adapt: fix what broke, and drop what FreeCAD now does itself (see below). `check` can only detect fixed bugs, so read the release notes for features such as in-context editing.
5. Repeat `./myfreecad check --app <new app>` until it passes. It then records the version in `features.json`.
6. Once the new app is in `/Applications` and has been opened once: quit FreeCAD, then `./myfreecad install`.

## Dropping what FreeCAD now has

- One part of a feature: `check` names the line to remove from its `InitGui.py`. Remove its code, probe and tests too.
- A whole feature: `./myfreecad retire <feature> "fixed in FreeCAD 27.1"`. After that its folder can be deleted; the archive still has it.

- Before retiring InContextDesign, move its `crashguard.py` into a feature that stays, unless FreeCAD fixed that crash. FreeCAD 26.3 crashes when an assembly that was opened more than once is deleted, whichever feature is in use. Without the guard, ParallelJointFix's GUI tests can crash too.

## Using an archived version

FreeCAD loads addons through links into this folder, so this checkout is what the user's FreeCAD runs. Never switch it to an archive. Use a worktree:

```bash
git worktree add ../MyFreeCAD-26.3.0 freecad-26.3.0
../MyFreeCAD-26.3.0/myfreecad install --app <old FreeCAD.app>
```

FreeCAD keeps addons per minor version (`v26-3`), so 26.3.0 and 26.3.1 share one set of links, while 26.3 and 27.1 can be installed side by side.

## Working on features

- `./myfreecad new FasterExport "What it does"` starts one. Each is a folder in `mods/` with its tests in `tests/`, and an entry in `features.json`.
- Never edit files inside `FreeCAD.app`.
- If FreeCAD lacks something a feature needs, the feature turns itself off with a message in the Report View.
- A feature that works around a bug has a `tests/probes.py` that reproduces the bug without the addon. Probe widely: a probe that misses the bug tells the next agent to remove a fix that is still needed.
- Features run together, so run all tests before finishing: `./myfreecad test`, about 5 minutes. It uses throwaway settings and opens FreeCAD windows in the background for InContextDesign.
- To narrow a failure: `./myfreecad test InContextDesign --only test_gui.OneFile.test_name -v`. Add `--alone` to see whether it is a clash with another feature.
- After changing `myfreecad`, run `python3 tools/test_adopt.py`.
- `install`, `uninstall` and `retire` need FreeCAD closed. The user may have unsaved work, so ask them to quit it; never kill it.
- Edits in this folder reach the user's FreeCAD at its next start, so don't leave it broken.
- Post nothing to FreeCAD's GitHub or forum without the user's go-ahead.
