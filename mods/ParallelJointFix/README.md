# ParallelJointFix

Fixes three problems with joints in FreeCAD 26.3's Assembly workbench.

| Problem in FreeCAD | File | FreeCAD report |
|---|---|---|
| Parallel (and sometimes Distance) does nothing when the planes start exactly 90° apart | `parallel_fix.py` | not reported yet |
| Solving can rotate the assembly's own Origin, even with one Distance joint | `solve_guard.py` | [#32650](https://github.com/FreeCAD/FreeCAD/issues/32650) |
| Mates that overlap but agree are shown as "Over-constrained" | `overlap_status.py` | [#34738](https://github.com/FreeCAD/FreeCAD/issues/34738) |

`mate_check.py` works out from the geometry whether each joint is really met. The other files use it.

What you notice:

- Parallel, Distance and Cylindrical can be added in any order, from any start angle.
- Changing a joint's type to Parallel or Distance turns the part too.
- **Solve Assembly** frees joints that were saved while stuck.
- The status box says "Solved. Overlapping mates agree" or "Conflict", and a conflict names the joints.
- A mate that conflicts can't break the ones that already worked.

Gears, belts, screws and racks can't be checked from positions, so those keep FreeCAD's own message.

Use **Cylindrical** for "concentric". Revolute also fixes the position along the axis.
