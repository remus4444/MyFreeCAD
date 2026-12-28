# SPDX-License-Identifier: GPL-3.0-or-later
"""A plain assembly with one cylinder, for the tests and probes."""
import FreeCAD as App
import JointObject as JO
import UtilsAssembly as U

V, R = App.Vector, App.Rotation
Z = V(0, 0, 1)


def tilt_between(a, b):
    """Degrees between two directions, ignoring which way they point."""
    angle = a.getAngle(b) * 57.29577951308232
    return min(angle, 180 - angle)


class Scene:
    def __init__(self):
        self.doc = App.newDocument()
        self.asm = self.doc.addObject("Assembly::AssemblyObject", "Assembly")
        self.asm.Type = "Assembly"
        self.joints = self.asm.newObject("Assembly::JointGroup", "Joints")
        self.part = self.asm.newObject("Part::Cylinder", "Cylinder")
        self.doc.recompute()
        self.origin = next(o for o in self.asm.OutList if o.TypeId == "App::Origin")
        self.plane = self._datum("XY_Plane")
        self.axis = self._datum("Z_Axis")
        self.x_axis = self._datum("X_Axis")
        self.top = [self.part, ["Face3", "Face3"]]
        self.bore = [self.part, ["Face1", "Face1"]]

    def _datum(self, name):
        obj = next(o for o in self.origin.OutList if o.Name.startswith(name))
        return [self.origin, [obj.Name + "."] * 2]

    def place(self, axis=(1, 0, 0), angle=0, base=(15, -10, 5)):
        for joint in list(self.asm.Joints):
            self.doc.removeObject(joint.Name)
        self.asm.clearUndo()
        self.origin.Placement = App.Placement()
        self.part.Placement = App.Placement(V(*base), R(V(*axis), angle))

    def add(self, kind, ref1, ref2, distance=0):
        self.asm.clearUndo()  # as closing the joint panel does
        joint = self.joints.newObject("App::FeaturePython", kind)
        JO.Joint(joint, JO.JointTypes.index(kind))
        joint.Distance = distance
        joint.Proxy.setJointConnectors(joint, [ref1, ref2])
        return joint

    def mate(self, letter):
        """P, D and C: the three everyday mates."""
        if letter == "P":
            return self.add("Parallel", self.plane, self.top)
        if letter == "D":
            return self.add("Distance", self.plane, self.top, 40)
        return self.add("Cylindrical", self.axis, self.bore)

    def solve(self):
        self.asm.touch()
        self.doc.recompute()

    def tilt(self):
        """Degrees between the cylinder's top and the XY plane as it is now."""
        origin = self.origin.Placement.Rotation.multVec(Z)
        return tilt_between(origin, self.part.Placement.Rotation.multVec(Z))

    def height(self):
        return self.part.Placement.multVec(V(0, 0, self.part.Height.Value)).z

    def origin_angle(self):
        return abs(self.origin.Placement.Rotation.Angle) * 57.29577951308232

    def close(self):
        App.closeDocument(self.doc.Name)
