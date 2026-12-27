# In-Context Design: manual

Edit a part while you see the rest of the assembly, and link its sketches to the parts around it.

> **The one rule.** If a part you linked to changes *size*, your part follows. If it only *moves*, your part stays as it is until you press **Update Position**.

**Contents:** [The toolbar](#the-toolbar) · [First part](#your-first-in-context-part) · [Dimensions to other parts](#dimensions-to-other-parts) · [Changing a size](#changing-a-size) · [Moving the assembly](#moving-the-assembly) · [One sketch that drives everything](#one-sketch-that-drives-everything) · [References panel](#the-references-panel) · [Circular references](#circular-references) · [When something goes wrong](#when-something-goes-wrong)

To install, see the [README](../README.md#install).

## The toolbar

It shows up in the Assembly, Part Design and Sketcher workbenches.

![The In-Context toolbar with its six buttons numbered](images/toolbar.png)

| | Button | What it does |
|---|---|---|
| 1 | **Edit in Context** | Edits the selected part where it sits in the assembly |
| 2 | **Convert Entities** | Links edges, faces or points of other parts into your sketch |
| 3 | **Smart Dimension** | Dimensions your sketch to edges and points of any part |
| 4 | **Update Position** | Moves the links to where the other parts are now |
| 5 | **References** | Shows what the part depends on |
| 6 | **Exit Context** | Goes back to the assembly |

## Your first in-context part

This cuts a seat for a bearing into a housing. Copy the folder `examples/Arm` somewhere and open `Arm.FCStd` to follow along.

### 1. Select the part and press Edit in Context

Click the face you want to work on, here the top of the blue housing. Then press **Edit in Context** (1).

![The top face of the housing is selected](images/select.png)

### 2. Start a sketch

The other parts fade, but you can still pick them. The part you are editing is green in the tree. The face is still selected, so press **New Sketch** (1).

![The housing is solid, the arm and bearing are faded](images/in-context.png)

### 3. Convert an edge

Press **Convert Entities** (1) and point at the outer edge of the bearing. It lights up, and the bottom left corner says what you would link: *Link to Bearing, Edge3*. Click it.

![The outer edge of the bearing lights up under the mouse](images/convert.png)

The purple circle is now in your sketch and linked to the bearing. It is part of the profile, so you can pad or pocket it straight away. Press **Esc** when you are done picking, then **OK** to close the sketch.

![The linked circle in the sketch, and Bearing in the References panel](images/linked.png)

> Hold **Shift** while you click to add a guide instead. You can measure and snap to a guide, but it is not part of the profile.

### 4. Cut the seat

Press **Pocket**, set the length to 6 mm (1) and press **OK** (2).

![The Pocket panel with a length of 6 mm](images/pocket.png)

### 5. Exit

Press **Exit Context** (1). The faded parts come back.

![The finished seat, with Exit Context marked](images/exit.png)

## Dimensions to other parts

You can dimension straight to another part, without converting its edges first. This puts a screw hole 5 mm from the bearing.

1. Edit the housing in context, start a sketch and draw a circle for the hole.
2. Press **Smart Dimension** (1), or **D** on the keyboard.
3. Click your circle (2), then the outer edge of the bearing (3). The bottom left corner says what you are pointing at: *Dimension to Bearing, Edge3*.

![Smart Dimension is on, the circle is picked and the bearing's edge lights up](images/dimension-pick.png)

4. Click empty space to place the dimension. Type 5 and press **OK**.

![The value box](images/dimension-value.png)

The hole now stays 5 mm from the bearing. Go on with the next dimension, or press **Esc** to finish.

![The finished dimension of 5 mm between the hole and the bearing](images/dimension-done.png)

The dashed purple line is only a guide. FreeCAD needs it to hold the dimension, and it is not part of the profile. If you cancel, it goes away by itself.

Good to know:

- You can click the two things in either order. Edges, circles and corner points all work, also those of the part you are editing.
- The one rule applies here too: a new bearing size moves the hole, a moved bearing waits for **Update Position**.
- An edge that points straight at you counts as a point.
- To undo, press ⌘Z twice (Ctrl+Z): once for the dimension, once for the link.
- If you delete a dimension later, delete its dashed guide too if you no longer need it.

## Changing a size

Double-click *Bearing* in the tree and open its sketch *Rings*. Double-click **OD** (1), type 35 and press **OK** (2).

![The bearing sketch with the outer diameter marked](images/bearing-size.png)

The seat follows by itself, also when each part has its own file.

| 32 mm | 35 mm |
|---|---|
| ![Bearing at 32 mm](images/bearing-before.png) | ![Bearing at 35 mm, the seat has grown with it](images/bearing-after.png) |

## Moving the assembly

Double-click *Assembly* and drag the arm. The bearing moves away and the seat stays where it was. That is on purpose: folding an arm must not reshape its parts.

![The arm is folded and the bearing no longer sits in its seat](images/fold.png)

If you *do* want the seat to move, edit the housing in context again. The References panel says **Moved**. Press **Update Position** (1).

![The References panel says Moved](images/moved.png)

The seat jumps under the bearing.

![The seat is under the bearing again](images/updated.png)

## One sketch that drives everything

You can link to a sketch in the assembly too. Put the key dimensions in one sketch, and have every part take its lengths from there.

1. In the assembly, draw a sketch with the layout and its dimensions.
2. Select a part and press **Edit in Context**.
3. Open a sketch in that part, press **Convert Entities** and click the lines and circles it needs.
4. Do the same for the other parts.

`examples/FourBar/FourBar.FCStd` is made this way. Its sketch *Driving* sets all four lengths, the crank angle and the pin size. Double-click a dimension to change it (1), then press **OK** (2).

![The Driving sketch with its dimensions](images/driving-sketch.png)

| Crank 40 mm | Crank 30 mm |
|---|---|
| ![Four-bar with a 40 mm crank](images/crank-40.png) | ![Four-bar with a 30 mm crank](images/crank-30.png) |

Every bar lists *Driving* as its source:

![The crank being edited in context](images/crank-in-context.png)

> If your parts are in their own files, put the driving sketch in its own file too. Otherwise **Save All** warns about cyclic dependencies. Answering Yes is safe.

## The References panel

It opens with Edit in Context, or when you press **References**.

![The References panel with its buttons numbered](images/panel.png)

| | Button | What it does |
|---|---|---|
| 1 | **Update** | Same as Update Position, for the rows you selected |
| 2 | **Freeze** | Stops following size changes until you press Unfreeze |
| 3 | **Break** | Removes the link for good and keeps the geometry |

| State | Meaning |
|---|---|
| Up to date | Nothing to do |
| Moved | The other part has moved since you linked it |
| Frozen | Frozen by you |
| Broken off | Broken by you |
| Edge lost | The other part no longer has the edge you used |
| Source missing | The other part is gone or was replaced |
| Assembly not open | Open the assembly to check the position |

## Circular references

If the housing depends on the bearing, the bearing cannot depend on the housing. The addon refuses and names the parts:

![Bearing cannot reference Housing: that would be circular. Housing depends on Bearing.](images/circular.png)

Reference both from a third thing instead, such as a driving sketch.

## When something goes wrong

| You see | Do this |
|---|---|
| Convert Entities or Smart Dimension is greyed out | Open a sketch first |
| Smart Dimension ignores an edge | Something may be in front of it. Hide that part in the tree, or turn the view |
| "Open this sketch from the assembly" | You opened the part on its own. Select it in the assembly and press Edit in Context |
| "Save … first" | Save every part once before linking parts in different files |
| "… is not the finished shape of …" | You clicked an earlier step of that part. Show its last feature and click that |
| Edge lost | Convert the new edge and delete the old one from the sketch |
| The undo button does nothing | It only looks at the file in front. While you edit in context, use ⌘Z (Ctrl+Z). For a change you made in another file, click that file's tab first |
