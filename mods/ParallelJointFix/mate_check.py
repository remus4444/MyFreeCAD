# SPDX-License-Identifier: GPL-3.0-or-later
"""Check whether solved joints are really satisfied, from the geometry alone.

FreeCAD's solver reports any overlap between joints as "over-constrained", whether the
joints agree or not. Comparing each joint's two connectors tells the two cases apart.
The rules mirror AssemblyObject::makeMbdJointOfType in FreeCAD 26.3.
"""
import math

import FreeCAD as App
import UtilsAssembly as U

LINEAR_TOL = 1e-4  # mm
ANGULAR_TOL = 1e-5  # sine of the angle, about 0.0006 degrees

X, Y, Z = App.Vector(1, 0, 0), App.Vector(0, 1, 0), App.Vector(0, 0, 1)


def connectors(joint):
    return (
        U.getJcsGlobalPlc(joint.Placement1, joint.Reference1),
        U.getJcsGlobalPlc(joint.Placement2, joint.Reference2),
    )


def _along(a, b):
    """The two directions lie on the same line, pointing either way."""
    return a.cross(b).Length < ANGULAR_TOL


def _value(quantity):
    return float(getattr(quantity, "Value", quantity))


def _inside_limits(joint, j1, j2):
    kind = joint.JointType
    checks = []
    if kind in ("Slider", "Cylindrical"):
        gap = (j2.Base - j1.Base).dot(j1.Rotation.multVec(Z))
        checks.append(("Length", gap, LINEAR_TOL))
    if kind in ("Revolute", "Cylindrical"):
        x = (j1.inverse() * j2).Rotation.multVec(X)
        checks.append(("Angle", math.degrees(math.atan2(x.y, x.x)), 1e-3))
    for name, value, tol in checks:
        if getattr(joint, "Enable%sMin" % name, False):
            if value < _value(getattr(joint, name + "Min")) - tol:
                return False
        if getattr(joint, "Enable%sMax" % name, False):
            if value > _value(getattr(joint, name + "Max")) + tol:
                return False
    return True


def _shape_kind(ref):
    """'Plane', 'Line', 'Vertex', another surface/curve name, or '' for a datum."""
    element = U.getElementName(ref[1][0])
    if not element:
        return ""
    if element.startswith("Vertex"):
        return "Vertex"
    shape = U.getObject(ref).Shape.getElement(element)
    geometry = shape.Surface if element.startswith("Face") else shape.Curve
    return geometry.TypeId.replace("Part::Geom", "")


def _distance_ok(joint, j1, j2):
    kinds = [_shape_kind(joint.Reference1), _shape_kind(joint.Reference2)]
    z1, z2 = j1.Rotation.multVec(Z), j2.Rotation.multVec(Z)
    gap = j2.Base - j1.Base
    wanted = _value(joint.Distance)
    if "" in kinds or kinds == ["Plane", "Plane"]:
        return _along(z1, z2) and abs(gap.dot(z1) - wanted) < LINEAR_TOL
    if kinds == ["Vertex", "Vertex"]:
        return abs(gap.Length - abs(wanted)) < LINEAR_TOL
    if kinds == ["Plane", "Vertex"]:
        return abs(gap.dot(z1) - wanted) < LINEAR_TOL
    if kinds == ["Vertex", "Plane"]:
        return abs((gap * -1).dot(z2) - wanted) < LINEAR_TOL
    return None


def satisfied(joint):
    """True, False, or None when this kind of joint can't be judged from geometry."""
    kind = joint.JointType
    j1, j2 = connectors(joint)
    gap = j2.Base - j1.Base
    x1, z1 = j1.Rotation.multVec(X), j1.Rotation.multVec(Z)
    x2, z2 = j2.Rotation.multVec(X), j2.Rotation.multVec(Z)
    parallel = _along(z1, z2)
    together = gap.Length < LINEAR_TOL
    on_axis = gap.cross(z1).Length < LINEAR_TOL

    if kind == "Parallel":
        ok = parallel
    elif kind == "Fixed":
        ok = together and parallel and _along(x1, x2)
    elif kind == "Revolute":
        ok = together and parallel
    elif kind == "Cylindrical":
        ok = on_axis and parallel
    elif kind == "Slider":
        ok = on_axis and parallel and _along(x1, x2)
    elif kind == "Ball":
        ok = together
    elif kind == "Perpendicular":
        ok = abs(z1.dot(z2)) < ANGULAR_TOL
    elif kind == "Angle":
        angle = math.radians(abs(_value(joint.Angle)))
        if math.fmod(angle, 2 * math.pi) < 1e-7:
            ok = parallel
        else:
            ok = abs(z1.dot(z2) - math.cos(angle)) < ANGULAR_TOL
    elif kind == "Distance":
        ok = _distance_ok(joint, j1, j2)
    else:
        return None  # gears, belts, screws and racks couple motions, not positions
    if ok and not _inside_limits(joint, j1, j2):
        return None
    return ok


def active_joints(assembly):
    """Joints the solver uses: complete, not suppressed, and connected to ground.

    Connections are followed once from the grounded parts. Asking FreeCAD's
    isPartConnected() for every joint takes seconds on assemblies with 100+ parts.
    """
    joints, by_part = [], {}
    for joint in assembly.Joints:
        if not hasattr(joint, "JointType") or getattr(joint, "Suppressed", False):
            continue
        p1, p2 = U.getMovingPart(joint.Reference1), U.getMovingPart(joint.Reference2)
        if p1 and p2 and p1 != p2:
            joints.append((joint, p1))
            by_part.setdefault(p1, []).append(p2)
            by_part.setdefault(p2, []).append(p1)
    queue = [part for part in by_part if assembly.isPartGrounded(part)]
    reached = set(queue)
    while queue:
        for part in by_part[queue.pop()]:
            if part not in reached:
                reached.add(part)
                queue.append(part)
    return [joint for joint, part in joints if part in reached]


def review(assembly):
    """Return (violated, unknown) lists of active joints."""
    violated, unknown = [], []
    for joint in active_joints(assembly):
        try:
            state = satisfied(joint)
        except Exception:
            state = None
        if state is None:
            unknown.append(joint)
        elif not state:
            violated.append(joint)
    return violated, unknown
