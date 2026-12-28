# SPDX-License-Identifier: GPL-3.0-or-later
"""Stop a failed solve from damaging the assembly.

When joints conflict, FreeCAD 26.3's solver can drop the constraint that holds the
assembly's own Origin and rotate it for good, or leave parts where no joint is met.
FreeCAD rejects such results while dragging but not after a normal solve. This compares
the assembly before and after each solve and undoes the damage.
"""
import FreeCAD as App
import JointObject as JO

import mate_check

_solve_if_allowed = None
_observer = None


def _origin(assembly):
    for obj in assembly.OutList:
        if obj.TypeId == "App::Origin":
            return obj
    return None


def _differs(a, b):
    """Stricter than Placement.isSame(), which overlooks tilts of a few microradians."""
    change = a.inverse() * b
    return change.Base.Length > 1e-7 or abs(change.Rotation.Angle) > 1e-9


def origin_moved(assembly):
    origin = _origin(assembly)
    return origin is not None and _differs(App.Placement(), origin.Placement)


def _set(obj, placement):
    obj.Placement = placement
    obj.purgeTouched()


def _components(assembly):
    """Objects the solver places. Placements driven by an expression are left alone."""
    result = []
    for obj in assembly.Group:
        if not hasattr(obj, "Placement") or hasattr(obj, "JointType"):
            continue
        if any(path.lstrip(".").startswith("Placement") for path, _ in obj.ExpressionEngine):
            continue
        result.append(obj)
    return result


def _usable(assembly):
    """False while the assembly, or something in it, is being deleted.

    FreeCAD can recompute halfway through a deletion, for example when that closes the
    open sketch. It crashes if the half-deleted assembly is then asked about its parts.
    """
    if assembly.Document is None or assembly.Removing:
        return False
    return not any(obj.Removing for obj in assembly.OutListRecursive)


class Snapshot:
    """The state of an assembly before a solve."""

    def __init__(self, assembly):
        self.assembly = assembly
        self.placements = {obj: obj.Placement for obj in _components(assembly)}
        self.level = not origin_moved(assembly)
        self.met = []
        for joint in mate_check.active_joints(assembly):
            try:
                if mate_check.satisfied(joint):
                    self.met.append(joint.Name)
            except Exception:
                pass

    def settle(self):
        """Call after the solve."""
        assembly = self.assembly
        if not _usable(assembly):
            return
        if origin_moved(assembly):
            # Turn everything back together, which keeps the parts' relative positions.
            origin = _origin(assembly)
            back = origin.Placement.inverse()
            for obj in _components(assembly):
                if not assembly.isPartGrounded(obj):
                    _set(obj, back * obj.Placement)
            _set(origin, App.Placement())
        if not self.level:
            return  # the starting positions were already damaged, don't return to them
        present = set(assembly.Group)
        slipped = any(
            obj in present
            and assembly.isPartGrounded(obj)
            and _differs(placement, obj.Placement)
            for obj, placement in self.placements.items()
        )
        broken = slipped or any(j.Name in self.met for j in mate_check.review(assembly)[0])
        if broken:
            for obj, placement in self.placements.items():
                if obj in present:
                    _set(obj, placement)


def guarded(assembly, solve):
    if assembly is None or assembly.TypeId != "Assembly::AssemblyObject":
        return solve()
    if not _usable(assembly):
        return solve()
    before = Snapshot(assembly)
    result = solve()
    before.settle()
    return result


def _guarded_solve_if_allowed(assembly, storePrev=False):
    return guarded(assembly, lambda: _solve_if_allowed(assembly, storePrev))


class _RecomputeObserver:
    """Recomputing an assembly solves it in C++, so watch from the outside."""

    def __init__(self):
        self.pending = {}

    def slotBeforeRecomputeDocument(self, doc):
        self.pending.pop(doc.Name, None)
        if App.isRestoring() or doc.Transacting:
            return
        try:
            self.pending[doc.Name] = [
                Snapshot(a) for a in doc.findObjects("Assembly::AssemblyObject") if _usable(a)
            ]
        except Exception as err:
            App.Console.PrintLog("ParallelJointFix: solve not guarded, %s\n" % err)

    def slotRecomputedDocument(self, doc):
        for before in self.pending.pop(doc.Name, []):
            try:
                before.settle()
            except Exception as err:
                App.Console.PrintWarning(
                    "ParallelJointFix: could not check the last solve, %s\n" % err
                )


def install():
    global _solve_if_allowed, _observer
    if _observer is None:
        _solve_if_allowed = JO.solveIfAllowed
        JO.solveIfAllowed = _guarded_solve_if_allowed
        _observer = _RecomputeObserver()
        App.addDocumentObserver(_observer)
