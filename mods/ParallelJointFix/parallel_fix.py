# SPDX-License-Identifier: GPL-3.0-or-later
"""Make Parallel and plane-to-plane Distance joints solve from any start angle.

FreeCAD 26.3 pre-positions parts for Fixed, Revolute, Cylindrical, Slider and Ball
joints, but not for Parallel or Distance. At exactly 90 degrees those two get stuck
and are reported as over-constrained. This rotates the part first when the joint is
created, when its type changes, and when Solve is pressed on a joint that is stuck.
"""
import FreeCAD as App
import JointObject as JO
import UtilsAssembly as U

import mate_check
import solve_guard

TYPES = ("Parallel", "Distance")
SOLVING_PROPERTIES = ("JointType", "Offset1", "Offset2", "Distance", "Angle")
Z = App.Vector(0, 0, 1)
_original = {}


def _is_planar(ref):
    """True for datum/origin planes and flat faces."""
    try:
        obj = U.getObject(ref)
        if obj is None:
            return False
        element = U.getElementName(ref[1][0])
        if not element:
            return "Plane" in obj.TypeId
        if not element.startswith("Face"):
            return False
        return obj.Shape.getElement(element).Surface.TypeId == "Part::GeomPlane"
    except Exception:
        return False


def _handles(joint):
    return (
        joint.JointType in TYPES
        and getattr(joint, "Reference1", None) is not None
        and getattr(joint, "Reference2", None) is not None
        and _is_planar(joint.Reference1)
        and _is_planar(joint.Reference2)
    )


def _solves_now(assembly):
    prefs = JO.Preferences.preferences()
    return assembly.Type == "Assembly" and prefs.GetBool("SolveInJointCreation", True)


def _connected(assembly, joint, part):
    was = joint.Suppressed
    joint.Suppressed = True
    try:
        return assembly.isPartConnected(part)
    finally:
        joint.Suppressed = was


def _align(joint):
    """Turn one part so the joint's planes are parallel.

    Returns {part: old placement}, empty when nothing had to turn.
    """
    if not _handles(joint):
        return {}
    proxy = joint.Proxy
    assembly = proxy.getAssembly(joint)
    if assembly is None or assembly.Type != "Assembly":
        return {}
    proxy.updateJCSPlacements(joint)
    p1, p2 = U.getMovingPart(joint.Reference1), U.getMovingPart(joint.Reference2)
    if not p1 or not p2 or p1 == p2:
        return {}
    j1, j2 = mate_check.connectors(joint)
    z1, z2 = j1.Rotation.multVec(Z), j2.Rotation.multVec(Z)
    dot = z1.dot(z2)
    c1, c2 = _connected(assembly, joint, p1), _connected(assembly, joint, p2)
    held = c1 and c2
    if held and (abs(dot) > 1e-3 or not _solves_now(assembly)):
        return {}  # held by other joints and not stuck: leave it to the solver
    g1, g2 = assembly.isPartGrounded(p1), assembly.isPartGrounded(p2)
    if g1 and g2:
        return {}  # never move a grounded part
    move_first = not g1 and (g2 or (c2 and not c1))
    part, mj, mz, target = (p1, j1, z1, z2) if move_first else (p2, j2, z2, z1)
    if dot < -1e-9:
        target = target * -1  # keep the side the part already faces
    turn = App.Rotation(mz, target)
    step = App.Placement(App.Vector(), turn, mj.Base)  # spin about the plane's own point
    parts = [part] + [
        p for p in assembly.getDownstreamParts(part, joint) if not assembly.isPartGrounded(p)
    ]
    moved = {p: p.Placement for p in parts}
    for p in parts:
        p.Placement = step * p.Placement
    return moved


def _restore(moved):
    for part, placement in moved.items():
        part.Placement = placement


def _pre_solve(self, joint, savePlc=True):
    if joint.JointType not in TYPES:
        return _original["preSolve"](self, joint, savePlc)
    moved = _align(joint)
    if savePlc and moved:
        self.partsMovedByPresolved = moved


def _set_joint_connectors(self, joint, refs):
    # Guard the whole step: FreeCAD may move a part before it starts the solve.
    solve_guard.guarded(
        self.getAssembly(joint), lambda: _original["setJointConnectors"](self, joint, refs)
    )


def _on_changed(self, joint, prop):
    if prop not in SOLVING_PROPERTIES or App.isRestoring() or joint.Document.Transacting:
        return _original["onChanged"](self, joint, prop)

    def change():
        _original["onChanged"](self, joint, prop)
        if prop == "JointType":
            _type_changed(self, joint)

    solve_guard.guarded(self.getAssembly(joint), change)


def _type_changed(proxy, joint):
    if getattr(joint, "Reference1", None) is None or getattr(joint, "Reference2", None) is None:
        return
    assembly = proxy.getAssembly(joint)
    if assembly is None:
        return
    moved = _align(joint)
    if moved:
        # Keep the earliest saved positions, so clearing the picks still puts parts back.
        if not getattr(proxy, "partsMovedByPresolved", None):
            proxy.partsMovedByPresolved = moved
    elif JO.activeTask is None or getattr(JO.activeTask, "joint", None) != joint:
        return
    else:
        proxy.updateJCSPlacements(joint)  # the panel is open: keep its status current
    JO.solveIfAllowed(assembly)


def repair(assembly):
    """Free joints that are stuck at 90 degrees. Returns the joints that now solve."""
    fixed = []
    for joint in mate_check.active_joints(assembly):
        if not _handles(joint) or mate_check.satisfied(joint) is not False:
            continue
        moved = _align(joint)
        if not moved:
            continue
        solve_guard.guarded(assembly, assembly.solve)
        if mate_check.satisfied(joint) and not mate_check.review(assembly)[0]:
            fixed.append(joint)
        else:
            _restore(moved)
            solve_guard.guarded(assembly, assembly.solve)
    return fixed


def _solve_activated(self):
    """Solve Assembly, then free any stuck joints, as a single undo step."""
    assembly = U.activeAssembly()
    if not assembly:
        return
    App.setActiveTransaction("Solve assembly")
    assembly.recompute(True)
    try:
        fixed = repair(assembly)
        if fixed:
            names = ", ".join(j.Label for j in fixed)
            App.Console.PrintMessage("Freed stuck joints: %s\n" % names)
    except Exception as err:
        App.Console.PrintWarning("ParallelJointFix: could not check for stuck joints, %s\n" % err)
    JO.Gui.ActiveDocument.commitCommand()


def _check_compatible():
    """Raise if this FreeCAD lacks anything the patch relies on."""
    joint = (
        "preSolve onChanged setJointConnectors getAssembly updateJCSPlacements undoPreSolve"
    )
    utils = "getObject getElementName getMovingPart getJcsGlobalPlc activeAssembly"
    for owner, names in ((JO.Joint, joint), (U, utils), (JO, "solveIfAllowed")):
        for name in names.split():
            if not callable(getattr(owner, name, None)):
                raise RuntimeError("this FreeCAD version has no %s.%s" % (owner.__name__, name))
    if not isinstance(JO.JointUsingPreSolve, list):
        raise RuntimeError("JointUsingPreSolve is not a list in this FreeCAD version")


def install():
    if _original:
        return
    _check_compatible()
    solve_command = None
    if App.GuiUp:
        import CommandSolveAssembly

        solve_command = CommandSolveAssembly.CommandSolveAssembly
        solve_command.Activated  # raises here, before anything is changed, if it moved
    for name, function in (
        ("preSolve", _pre_solve),
        ("setJointConnectors", _set_joint_connectors),
        ("onChanged", _on_changed),
    ):
        _original[name] = getattr(JO.Joint, name)
        setattr(JO.Joint, name, function)
    for name in TYPES:
        if name not in JO.JointUsingPreSolve:
            JO.JointUsingPreSolve.append(name)
    if solve_command:
        solve_command.Activated = _solve_activated
