# MyFreeCAD

My version of FreeCAD: the official app plus my own fixes and features.

FreeCAD itself is not copied here. Each feature is an addon in `mods/`, linked into the official app, so a FreeCAD update never overwrites my work and there is nothing to merge or rebuild.

| Feature | What it does |
|---|---|
| [InContextDesign](mods/InContextDesign/README.md) | Edit a part inside an assembly and link its sketches to other parts, like SolidWorks |
| [ParallelJointFix](mods/ParallelJointFix/README.md) | Joints solve from any start angle, and overlapping mates are told from real conflicts |

## Everyday use

Run these in this folder.

| Command | What it does |
|---|---|
| `./myfreecad status` | Shows what is installed and tested |
| `./myfreecad install` | Links my features into FreeCAD |
| `./myfreecad test` | Runs all tests (add a feature's name to run only its tests) |
| `./myfreecad new FasterExport "What it does"` | Starts a new feature, with a first test |

Quit FreeCAD before `install`, `uninstall` or `retire`. FreeCAD loads the files in this folder directly. After changing one, quit and reopen FreeCAD.

Tests use separate copies of FreeCAD with throwaway settings, so they never touch my real ones. The InContextDesign tests need a real window: a few FreeCAD windows open in the background and close by themselves. Leave them alone until they're done, about 5 minutes for everything.

When a test fails, `./myfreecad test InContextDesign --only test_gui.OneFile.test_name -v` runs just that one. Add `--alone` to see whether it only fails together with my other features.

## When a new FreeCAD comes out

1. `./myfreecad latest` shows the newest release.
2. Download it, but keep the old one: for example, put the new app in `~/Downloads`.
3. Test it there:

   ```bash
   ./myfreecad check --app ~/Downloads/FreeCAD.app
   ```

   This shows which bugs FreeCAD has fixed itself, and whether my features still work.
4. Fix what fails, or retire what is no longer needed.
5. Move the new app to Applications, open it once, quit it, then run `./myfreecad install`. FreeCAD keeps separate addons for each version, such as 26.3 and 27.1.

## When FreeCAD gets a fix or feature of its own

- **One part of ParallelJointFix:** `check` names the line to remove from its `InitGui.py`. Remove that part's tests too.
- **A whole feature:**

  ```bash
  ./myfreecad retire ParallelJointFix "fixed in FreeCAD 27.1"
  ```

  This unlinks it. The code stays in `mods/` until I delete it, and in Git after that.

`check` can test for bugs, because a bug can be reproduced. It can't tell when FreeCAD gains something like in-context editing, so read the release notes for that.

## Rules for a feature

- It lives in one folder in `mods/`, with its tests in `tests/`, and has an entry in `features.json`.
- It never edits files inside `FreeCAD.app`.
- If this FreeCAD lacks something it needs, it turns itself off with a message in the Report View.
- If it works around a bug, `tests/probes.py` reproduces that bug without the addon.

## If a fix needs FreeCAD's C++ code

An addon can't change that part. It would need a patched build of FreeCAD, which is slow to make and has to be redone for every release. Nothing here needs one so far.

## License

GPL-3.0-or-later, see [LICENSE](LICENSE).
