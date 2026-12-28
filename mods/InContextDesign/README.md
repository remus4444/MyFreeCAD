# In-Context Design for FreeCAD

Edit a part while you see the rest of the assembly, and link its sketches to the parts around it. Like editing in context in SolidWorks.

**The one rule:** if a part you linked to changes *size*, your part follows. If it only *moves*, your part stays as it is until you press **Update Position**. So you can fold an arm without its parts changing shape.

Needs FreeCAD 26.3. Tested on macOS only.

## Install

1. In FreeCAD, open **Edit → Preferences → Addon Manager** and add this under custom repositories:
   `https://github.com/remus4444/FreeCadDesignWithContext`, branch `main`
2. Open **Tools → Addon Manager**, search for **In-Context Design** and press **Install**.
3. Restart FreeCAD.

Or by hand: run `App.getUserAppDataDir()` in FreeCAD's Python console, open the `Mod` folder there (make it if it is missing), put this repository in it, and restart FreeCAD.

The **In-Context** toolbar shows up in Part Design, Sketcher and Assembly.

| Button | What it does |
|---|---|
| Edit in Context | Edits the selected part in place. Other parts fade but can still be picked. Press again to go back. |
| New Part | Makes a new part on a face you click, with its first sketch open. |
| Layout Sketch | Opens a sketch in the assembly that drives its parts. |
| Convert Entities | With a sketch open, click edges, faces or points of other parts to link them. |
| Smart Dimension | With a sketch open, dimension it straight to edges or points of any part. |
| No External References | While pressed, geometry of other parts is copied or snapped to, but not linked. |
| Update Position | Moves the links to where the other parts are now. |
| References | Shows what the part depends on. Update, freeze or break each link. |
| Exit Context | Puts the view back as it was. |

While you edit a part in context:

- FreeCAD's drawing tools **snap to other parts**: edges, corners, middles and circle centres. They add the constraint by themselves.
- Lines drawn within 2° of a straight edge **get in line with it**.
- **Constraints take other parts too.** Click your line and an edge of another part, then press Tangent, Coincident or another constraint. Nothing has to be converted first. Coincident also takes the middle of a straight edge.
- Sketch lines are **blue until they are defined, then black**. The little arrow at Edit in Context switches that off.
- Pads and pockets can go **up to a face of another part**.
- A label in the 3D view says what you are editing and has a button to leave.

**[Illustrated manual](docs/MANUAL.md)**: every step with pictures.

## Two-minute walkthrough

Copy `examples/Arm` somewhere first, then open `Arm.FCStd`. A bearing sits 1 mm proud of a housing, on an arm that folds.

1. Click the top of the blue housing. Press **Edit in Context**. The other parts fade.
2. The face is still selected. Press **New Sketch**.
3. Press **Convert Entities**, click the outer edge of the bearing, then press Esc. The circle is now in your sketch, linked.
4. Close the sketch. Press **Pocket**, 6 mm deep. That is the bearing seat.
5. Press **Exit Context**. Open `Bearing.FCStd`, change the outer diameter in the sketch *Rings* from 32 to 35 and close the sketch. The seat follows.
6. Back in `Arm.FCStd`, double-click *Assembly* and drag the arm to fold it. The housing does not change.
7. Edit the housing in context again. The References panel says *Moved*. Press **Update Position** and the seat moves under the bearing.

## One sketch that drives everything

You can link to a sketch in the assembly too. Press **Layout Sketch** and draw the layout, then edit each part in context and convert the lines it needs. Change a dimension in the layout and every part follows. `examples/FourBar` is a finished four-bar made this way: open `FourBar.FCStd`, edit the sketch *Driving* and change a length.

## Good to know

- **Shift+click** links a line as a guide only. It is not part of the profile, so it is not padded or pocketed.
- When lines overlap, the one in front is picked. The status bar says which part it belongs to before you click. Hide a part to reach what is behind it.
- Parts can be in one file or each in their own. Files must be saved before they can be linked.
- If the parts have their own files, Layout Sketch makes one for the layout too. A driving sketch that you draw in the assembly yourself also works, but then FreeCAD's Save skips the parts, and Save All asks about "cyclic dependencies". Use Save All and answer Yes.
- Links that go in a circle are refused, and the message names the parts involved.
- If a linked edge disappears from the other part, the panel says *Edge lost*. FreeCAD itself does not warn about this.
- If two parts are within 0.01° of parallel or square, Update Position makes them exactly so. FreeCAD's joints leave tiny tilts that would turn circles into ellipses.

## Known limits

- FreeCAD 26.3 crashes if an assembly was opened for editing more than once, its file is closed and the workbench changes. This addon prevents that. In that one case, other addons may not notice workbench changes until you restart FreeCAD.
- If a part made with New Part moves along with its face, its links to that part say *Moved* until you press Update Position.
- When a part is in its own file, *Undo* in FreeCAD's Edit menu only looks at the assembly. The undo keys and the undo button work on the part.
- Smart Dimension, constraints and the drawing tools cannot use an edge that is hidden behind another part. Hide that part first.

## Tests

```bash
freecadcmd tests/run_core.py
```

`tests/run_gui.py` runs inside FreeCAD with its window open. `tests/build_examples.py` makes the example files.

## License

GPL-3.0-or-later
