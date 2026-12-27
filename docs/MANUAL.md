# In-Context Design: manual

Edit a part while you see the rest of the assembly, and link its sketches to the parts around it.

> **The one rule.** If a part you linked to changes *size*, your part follows. If it only *moves*, your part stays as it is until you press **Update Position**.

**Contents:** [The toolbar](#the-toolbar) · [First part](#your-first-in-context-part) · [While you edit](#while-you-edit-a-part) · [Drawing on other parts](#drawing-on-other-parts) · [Constraints to other parts](#constraints-to-other-parts) · [Dimensions to other parts](#dimensions-to-other-parts) · [Up to another part](#pads-and-pockets-up-to-another-part) · [A new part in the assembly](#a-new-part-in-the-assembly) · [Changing a size](#changing-a-size) · [Moving the assembly](#moving-the-assembly) · [One sketch that drives everything](#one-sketch-that-drives-everything) · [Working without links](#working-without-links) · [References panel](#the-references-panel) · [Circular references](#circular-references) · [When something goes wrong](#when-something-goes-wrong)

To install, see the [README](../README.md#install).

## The toolbar

It shows up in the Assembly, Part Design and Sketcher workbenches.

![The In-Context toolbar with its nine buttons numbered](images/toolbar.png)

| | Button | What it does |
|---|---|---|
| 1 | **Edit in Context** | Edits the selected part where it sits in the assembly. Press again to go back |
| 2 | **New Part** | Makes a new part on a face of another one |
| 3 | **Layout Sketch** | Opens a sketch in the assembly that drives its parts |
| 4 | **Convert Entities** | Links edges, faces or points of other parts into your sketch |
| 5 | **Smart Dimension** | Dimensions your sketch to edges and points of any part |
| 6 | **No External References** | While pressed, nothing new gets linked |
| 7 | **Update Position** | Moves the links to where the other parts are now |
| 8 | **References** | Shows what the part depends on |
| 9 | **Exit Context** | Goes back to the assembly |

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

The purple circle is now in your sketch and linked to the bearing. It is part of the profile, so you can pad or pocket it straight away. Press **Esc** when you are done picking, then **OK** or **Exit Sketch** to close the sketch.

![The linked circle in the sketch, and Bearing in the References panel](images/linked.png)

> Hold **Shift** while you click to add a guide instead. You can measure and snap to a guide, but it is not part of the profile.

### 4. Cut the seat

Press **Pocket**, set the length to 6 mm (1) and press **OK** (2).

![The Pocket panel with a length of 6 mm](images/pocket.png)

### 5. Exit

Press **Exit Context** (1), or **Exit Part** in the corner of the 3D view. The faded parts come back.

![The finished seat, with Exit Context marked](images/exit.png)

## While you edit a part

![A sketch in context, with the label in the corner, a fully defined circle in black and a loose line in blue](images/editing.png)

- **The label in the corner** (1) says what you are editing. Its button closes the sketch first, and then the part.
- **Edit in Context** stays pressed while you edit a part. Press it again to go back to the assembly.
- **Right-click** a part, in the tree or in the 3D view, for *Edit in Context* and *Exit Context*.
- **The little arrow** next to Edit in Context has two choices: how see-through the other parts are, and whether sketch lines turn blue and black.

**Colours in a sketch.** Lines that can still move are blue (2), fully defined lines are black (3). On a dark background they are light blue and white. FreeCAD's own colours come back when you close the sketch.

## Drawing on other parts

FreeCAD's drawing tools snap to the parts around you while you edit in context. There is nothing to switch on.

1. Open a sketch in context and pick a drawing tool, such as **Line**.
2. Point at an edge, corner or circle centre of another part. A small orange label says where you would land: **On edge**, **Corner**, **Middle** or **Center**. The bottom left corner names the part.
3. Click. The point lands there and gets its constraint by itself.

![A line that is about to start on the bearing's outer edge](images/snap.png)

**Centres:** move towards the middle of a round edge. An orange cross marks the centre as you get close. Click on it to start there. That is the quickest way to draw a hole concentric with a bearing.

![The Circle tool is on the centre of the bearing](images/snap-center.png)

If several round edges share a centre, you get the one in front. To choose another, point at that edge first.

**In line with an edge:** start a line on a straight edge, or where that edge would go on, and draw it within 2° of the edge's direction. The label says **Collinear**, and the line lies exactly along the edge. Click to keep it that way.

![A line drawn past the end of the sleeve's edge, in line with it](images/collinear.png)

This works for **Line** and **Polyline**, at any angle and on both sides of the edge. If the line should not be in line, move the mouse further away.

Good to know:

- The dashed purple guide holds the link, just like with Smart Dimension. If you cancel the tool, it goes away by itself.
- Snapping follows the **Auto constraints** setting in the sketch panel. Switch that off to draw freely.
- Undo takes one step more than usual, and two for a line that is in line with an edge. The last step removes the link.

## Constraints to other parts

You can constrain a sketch to another part afterwards too, without converting anything. This makes a line tangent to the bearing.

1. Click your line (1).
2. Click the outer edge of the bearing (2). It is now selected as well.
3. Press the constraint, here **Tangent** (3).

![A line and the bearing's edge are selected, and Tangent is marked in the toolbar](images/constrain.png)

The line moves until it touches the bearing, and stays that way when the bearing changes size.

![The line is now tangent to the bearing](images/constrain-done.png)

You can also press the constraint first and then click the two things. This works for coincident, horizontal and vertical, parallel, perpendicular, tangent, equal and symmetric.

**Midpoints:** click a point, then an edge near its middle. The label says **Middle**. Press **Coincident**, and the point goes to the middle of that edge. An orange cross shows where the middle is while a tool is on.

![A circle is selected and the mouse is at the middle of the housing's edge](images/middle.png)

This also works for the middle of your sketch's own straight lines, so you can centre a line on a hole. FreeCAD lists it as a *symmetric* constraint. If you want the point on the edge but not at its middle, click the edge further from the middle.

Good to know:

- Edges, corners and circle centres of any part can be clicked, also those of the part you are editing.
- To put a circle on the same axis as a hole, click both centres and press **Coincident**.
- If you select an edge and do nothing with it, its dashed guide goes away when you click somewhere else.
- To undo, press ⌘Z twice (Ctrl+Z): once for the constraint, once for the link.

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

- You can click the two things in either order, or select them before you press Smart Dimension. Edges, circles, centres and corners all work, also those of the part you are editing.
- The one rule applies here too: a new bearing size moves the hole, a moved bearing waits for **Update Position**.
- An edge that points straight at you counts as a point.
- To undo, press ⌘Z twice (Ctrl+Z): once for the dimension, once for the link.
- If you delete a dimension later, delete its dashed guide too if you no longer need it.

## Pads and pockets up to another part

A pad or pocket can end at a face of another part, so its length follows too.

1. Press **Pad** or **Pocket** and set *Type* to **Up to face** (1).
2. Click the face of the other part (2). The bottom left corner says *Up to Bearing, Face4*.
3. Press **OK**.

![The Pad panel set to Up to face, with the top of the bearing picked](images/up-to-face.png)

To pick another face afterwards, press **Select Face** in the panel first.

## A new part in the assembly

You can start a part right where it belongs.

1. Press **New Part** (1).
2. Click the flat face it should sit on. A plane works too. Click empty space to put it at the assembly's origin.

![New Part is pressed and the top of the housing lights up](images/new-part.png)

3. Give it a name and press **OK**.

![The name box](images/new-part-name.png)

The part appears on the face with its first sketch open, ready for Convert Entities, Smart Dimension and drawing.

![The first sketch of the new part, with the other parts faded behind it](images/new-part-sketch.png)

Good to know:

- If the assembly's parts have their own files, the new one gets its own file next to them. Otherwise it goes in the same file.
- A Fixed joint called *InPlace* holds it on the face. If the other part gets thicker, the new part moves along. Delete that joint to place the part differently.
- Undo removes the part from the assembly again. If it had its own file, that file stays on disk.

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

1. Press **Layout Sketch** (1). It opens a sketch on the assembly's XY plane. Select a face or plane first to put it there instead.
2. Draw the layout and give it dimensions, then press **Exit Sketch**.
3. Select a part and press **Edit in Context**, or start one with **New Part**.
4. Open a sketch in that part, press **Convert Entities** and click the lines and circles it needs.
5. Do the same for the other parts.

![An empty layout sketch in the assembly, with the parts faded](images/layout.png)

Good to know:

- Press **Layout Sketch** again to go back to it.
- It drives the parts, so it cannot be linked to them itself.
- If the parts have their own files, the layout gets one too: `Layout.FCStd`, next to the assembly.

`examples/FourBar/FourBar.FCStd` is made this way. Its sketch *Driving* sets all four lengths, the crank angle and the pin size. Double-click a dimension to change it (1), then press **OK** (2).

![The Driving sketch with its dimensions](images/driving-sketch.png)

| Crank 40 mm | Crank 30 mm |
|---|---|
| ![Four-bar with a 40 mm crank](images/crank-40.png) | ![Four-bar with a 30 mm crank](images/crank-30.png) |

Every bar lists *Driving* as its source:

![The crank being edited in context](images/crank-in-context.png)

> If you draw a driving sketch in the assembly yourself, without Layout Sketch, and the parts have their own files, FreeCAD's **Save** skips the parts and **Save All** warns about cyclic dependencies. Use Save All and answer Yes. That is safe.

## Working without links

Press **No External References** when you want to look at the other parts but not depend on them. It stays pressed until you press it again.

While it is on:

- **Convert Entities** copies the geometry. It will not follow the other part.
- Drawing tools still snap to other parts, but add no constraint to them.
- **Smart Dimension**, constraints and **Up to face** refuse other parts and say why.

Links you made before keep working.

## The References panel

It opens with Edit in Context, or when you press **References**. While you edit a part, or have one selected, it lists that part's links. Otherwise it lists every part in the assembly that has links. Double-click a row to select the part it points at.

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
| Source has an error | A feature of the other part failed. Fix it there, and your part follows again |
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
| Smart Dimension or a constraint ignores an edge | Something may be in front of it. Hide that part in the tree, or turn the view |
| A click on another part selects nothing | The bottom left corner says why, for example that the link would go in a circle. A layout sketch cannot use other parts at all, because they follow it |
| The **Distance** constraint does nothing with a point and a circle | FreeCAD does not offer that pair there. Use Smart Dimension |
| "Open this sketch from the assembly" | You opened the part on its own. Select it in the assembly and press Edit in Context |
| "Save … first" | Save every part once before linking parts in different files |
| "… is not the finished shape of …" | You clicked an earlier step of that part. Show its last feature and click that |
| Edge lost | Convert the new edge and delete the old one from the sketch |
| Undo does nothing | It only looks at the file in front, and at the part you are editing in context. For a change in another file, click that file's tab first |
| A drawing tool does not snap to another part | Open the sketch from the assembly, with Edit in Context. Check that **Auto constraints** is on in the sketch panel |
