# SPDX-License-Identifier: GPL-3.0-or-later
"""New Part and Layout Sketch: starting something new inside an assembly.

A new part is a body in the same file as the assembly, or in a file of its own
if that is how the assembly's other parts are kept. The assembly shows it
through a link, as FreeCAD's own assembly workbench does.

"Path" means the same as in core.py.
"""

import contextlib
import os
from typing import NamedTuple

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

from . import core, picker, session, settings
from .dimension import say

ASSEMBLY = "Assembly::AssemblyObject"
LAYOUT = "Layout"
IN_PLACE = "InPlace"
FORBIDDEN = '\\/:*?"<>|'  # in the name of a file, on one system or another


# --- finding the place -----------------------------------------------------


class Spot(NamedTuple):
    """A plane in an assembly for something new to lie on."""

    asm: object  # the assembly on screen
    owner: object  # the assembly the new part goes into; often the same
    owner_path: str
    placement: object  # XY on the plane, Z out of it, as seen from asm
    item: object = None  # the part it is on, as it is in owner
    offset: object = None  # placement as seen from that part
    element: str = ""  # the face or plane it is on, as seen from that part


def _assembly_behind(obj):
    """The assembly that an object shows, or None."""
    real = obj.getLinkedObject(True)
    while real is not None and real.isDerivedFrom("Assembly::AssemblyLink"):
        real = real.LinkedObject
    return real if real is not None and real.isDerivedFrom(ASSEMBLY) else None


def _is_plane(obj):
    return obj.isDerivedFrom("App::Plane") or obj.isDerivedFrom("PartDesign::Plane")


def _holds_parts_only(obj):
    """Folders in the tree. The joints see through these."""
    import UtilsAssembly

    return obj.isDerivedFrom("App::DocumentObjectGroup") or UtilsAssembly.isLinkGroup(obj)


def _walk(asm, subname):
    """(owner, its path, path of the part in it or "") for a pick in asm."""
    owner, owner_path, item_path, path = asm, "", "", ""
    for name in subname.split(".")[:-1]:
        path += name + "."
        obj = asm.getSubObject(path, retType=1)
        if obj is None:
            break
        inner = _assembly_behind(obj)
        if inner:
            owner, owner_path, item_path = inner, path, ""
        elif not item_path and not _holds_parts_only(obj):
            datum = obj.isDerivedFrom("App::LocalCoordinateSystem") or _is_plane(obj)
            if datum or core.is_sketch(obj):
                break  # the assembly's own
            item_path = path
    return owner, owner_path, item_path


def spot_at_origin(asm, owner_path=""):
    """The XY plane of an assembly, or of one inside it."""
    owner = _assembly_behind(asm.getSubObject(owner_path, retType=1)) if owner_path else asm
    return Spot(asm, owner, owner_path, core.frame(asm, owner_path))


def spot_at(asm, subname):
    """The spot for a picked face, plane or layout sketch.

    None if the pick is something else. Raises if it is a face that is no use.
    """
    path, _, element = subname.rpartition(".")
    path += "."
    obj = core.resolve(asm, path) if path != "." else None
    if obj is None:
        return None
    owner, owner_path, item_path = _walk(asm, subname)
    if item_path and core.is_sketch(obj) and core.is_layout_part(obj.getParentGeoFeatureGroup()):
        item_path = ""  # a layout stands for the assembly itself
    if _is_plane(obj) or (core.is_sketch(obj) and not item_path):
        placement, element = asm.getSubObject(path, retType=3), ""
    elif element.startswith("Face"):
        _, source, _ = core.split_pick(asm, subname)  # raises if it is not the finished part
        placement = _on_face(asm, subname, item_path or owner_path)
        if placement is None:
            raise core.InContextError(
                f"That face of {source.Label} is curved. Pick a flat face or a plane.")
    else:
        return None
    if not item_path:
        return Spot(asm, owner, owner_path, placement)
    item = asm.getSubObject(item_path, retType=1)
    offset = asm.getSubObject(item_path, retType=3).inverse().multiply(placement)
    if item.getParentGeoFeatureGroup() != owner:
        item = item.LinkedObject  # an assembly link holds stand-ins for the parts
    rest = path[len(item_path):] + element
    return Spot(asm, owner, owner_path, placement, item, offset, rest)


def _on_face(asm, subname, part_path):
    """A placement on a flat face, or None if it is curved.

    The origin is the part's own origin, straight onto the face: that is where
    FreeCAD puts a sketch on a face, and it does not depend on the outline.
    """
    face = asm.getSubObject(subname)
    if face.findPlane() is None:
        return None
    u, _, v, _ = face.ParameterRange
    normal = face.normalAt(u, v)
    part = asm.getSubObject(part_path, retType=3)
    origin = part.Base.projectToPlane(face.CenterOfMass, normal)
    box = face.BoundBox
    box.enlarge(core.POSITION_TOLERANCE)
    if not box.isInside(origin):  # it would be somewhere in thin air
        origin = face.CenterOfMass
    return App.Placement(origin, _upright(normal, part.Rotation))


def _upright(normal, rotation):
    """Axes on a face: along the part's edges, and the right way up on screen."""
    axes = [App.Vector(1, 0, 0), App.Vector(0, 1, 0), App.Vector(0, 0, 1)]
    up = axes[2] if abs(normal.z) < 0.71 else axes[1]
    # The part's axis that lies in the face, or comes closest to that.
    along = min((rotation.multVec(a) for a in axes), key=lambda a: round(abs(a.dot(normal)), 6))
    along = (along - normal * along.dot(normal)).normalize()
    across = normal.cross(along)
    y = max((along, across, -along, -across), key=lambda a: round(a.dot(up), 6))
    return App.Rotation(y.cross(normal), y, normal, "ZYX")


def _is_assembly(obj):
    return obj is not None and obj.isDerivedFrom(ASSEMBLY)


def selected_spot():
    """The spot for the first useful thing that is selected, or None."""
    for sel in Gui.Selection.getSelectionEx("", 0):
        if _is_assembly(sel.Object):
            for sub in sel.SubElementNames:
                spot = spot_at(sel.Object, sub)
                if spot:
                    return spot
    return None


def current_assembly():
    """(assembly on screen, path of the one inside it that is being edited)"""
    if session.current:
        return session.current.asm, ""
    for sel in Gui.Selection.getSelectionEx("", 0):
        if _is_assembly(sel.Object):
            return sel.Object, ""
    view = Gui.activeView()
    if hasattr(view, "getActiveObject"):
        obj, parent, sub = view.getActiveObject("assembly", False) or (None, None, "")
        if _is_assembly(parent) and parent != obj and sub:
            return parent, sub
        if _is_assembly(obj):
            return obj, ""
    doc = App.ActiveDocument
    found = [o for o in doc.RootObjects if _is_assembly(o)] if doc else []
    if len(found) > 1:  # hidden ones are most likely shown by a link
        found = [o for o in found if o.ViewObject.Visibility]
    if not found:
        raise core.InContextError("Open an assembly first.")
    if len(found) > 1:
        raise core.InContextError("There are several assemblies here. Select one first.")
    return found[0], ""


# --- picking the place -----------------------------------------------------


class SpotPicker(picker.Picker):
    """Asks for a flat face or a plane, in the view or in the tree.

    Calls on_spot(spot). Clicking empty space means the assembly's origin.
    """

    kinds = ("Face", "Edge")  # the edges are for layout sketches
    hint = "New part: click a flat face or a plane, or empty space for the origin. Esc: cancel."
    active = None

    def __init__(self, asm, owner_path, on_spot):
        super().__init__(asm, (), self.pick, self.stopped, self.hover)
        self.owner_path, self.on_spot = owner_path, on_spot

    def start(self):
        SpotPicker.active = self
        Gui.Selection.clearSelection()
        super().start()
        Gui.Selection.addObserver(self, Gui.Selection.ResolveMode.NoResolve)
        say(self.hint)

    def stopped(self):
        SpotPicker.active = None
        Gui.Selection.removeObserver(self)
        say("")

    def find(self, position):
        return super().find(position) or self.find_plane(position)

    def find_plane(self, position):
        """A plane that is shown, where there is nothing else to pick."""
        ratio = self.surface.devicePixelRatioF()
        y = self.view.getSize()[1] - 1 - position.y() * ratio
        hits = self.view.getObjectsInfo((int(position.x() * ratio), int(y))) or []
        for hit in hits:
            if hit.get("ParentObject") == self.asm:
                path = hit["SubName"].rpartition(".")[0] + "."
                obj = core.resolve(self.asm, path) if path != "." else None
                if obj and _is_plane(obj):
                    return hit
        return None

    def eventFilter(self, watched, event):
        if (watched is self.surface and event.type() == QtCore.QEvent.MouseButtonPress
                and event.button() == QtCore.Qt.LeftButton and not self.find(event.position())):
            QtCore.QTimer.singleShot(0, lambda: self.running and self.pick("", False))
            return True
        return super().eventFilter(watched, event)

    def hover(self, asm, subname):
        try:
            spot = spot_at(asm, subname) if subname else None
        except core.InContextError as error:
            say(str(error))
            return
        if spot is None:
            say(self.hint)
            return
        path, _, element = subname.rpartition(".")
        if not element.startswith("Face"):
            element = core.resolve(asm, path + ".").Label
        part = spot.item.getLinkedObject(True).Label + ", " if spot.item else ""
        say(f"New part on {part}{element}")

    def pick(self, subname, _):
        try:
            spot = (spot_at(self.asm, subname) if subname
                    else spot_at_origin(self.asm, self.owner_path))
        except core.InContextError as error:
            _explain(error)
            return
        if spot:
            self.finish(spot)

    def addSelection(self, doc, name, subname, _):
        """Called by FreeCAD for a click in the tree."""
        if (doc, name) == (self.asm.Document.Name, self.asm.Name) and subname:
            QtCore.QTimer.singleShot(0, lambda: self.running and self.pick(subname, False))

    def finish(self, spot):
        self.stop()
        try:
            self.on_spot(spot)
        except core.InContextError as error:
            _explain(error)


def stop_picking():
    if SpotPicker.active:
        SpotPicker.active.stop()


def _explain(error):
    from . import commands

    commands.explain(error)


# --- naming ----------------------------------------------------------------


def _in_own_files(owner):
    """Whether this assembly's parts are kept in files of their own."""
    parts = [_assembly_behind(o) or o.getLinkedObject(True) for o in owner.Group
             if o.isDerivedFrom("App::Link") or o.isDerivedFrom("Assembly::AssemblyLink")]
    apart = sum(p is not None and p.Document != owner.Document for p in parts)
    return bool(owner.Document.FileName) and apart * 2 > len(parts)


def _file_for(owner, name):
    return os.path.join(os.path.dirname(owner.Document.FileName), name + ".FCStd")


def name_problem(owner, name):
    """Why a new part cannot have this name, or an empty text."""
    if not name:
        return "Give the part a name."
    if any(o.Label == name for o in owner.Document.Objects):
        return f"{owner.Document.Label} already has something called {name}."
    if _in_own_files(owner):
        if any(c in FORBIDDEN for c in name) or name.startswith("."):
            return f"A file name cannot start with a dot or contain {' '.join(FORBIDDEN)}"
        path = _file_for(owner, name)
        if os.path.exists(path) or any(
                os.path.normcase(d.FileName) == os.path.normcase(path)
                for d in App.listDocuments().values()):
            return f"There is already a file {name}.FCStd next to the assembly."
    return ""


def prompt(text, name):
    """(name, whether OK was pressed)"""
    return QtWidgets.QInputDialog.getText(
        Gui.getMainWindow(), "New Part", text, QtWidgets.QLineEdit.Normal, name)


def ask_name(owner):
    """A name that can be used, or None if the user cancels."""
    number = 1
    while name_problem(owner, f"Part{number}"):
        number += 1
    name = f"Part{number}"
    text = "Name of the new part:"
    if _in_own_files(owner):
        text = "Name of the new part. It is saved next to the assembly."
    while True:
        name, agreed = prompt(text, name)
        if not agreed:
            return None
        name = name.strip()
        text = name_problem(owner, name)
        if not text:
            return name


# --- New Part --------------------------------------------------------------


def _steps(name, *docs):
    """One undo step in each of these files."""
    stack = contextlib.ExitStack()
    for doc in dict.fromkeys(docs):
        stack.enter_context(core.transaction(name, doc))
    return stack


def _attach(sketch, origin, offset=None):
    """Put a sketch on an XY plane."""
    plane = next(o for o in origin.OriginFeatures if o.Role == "XY_Plane")
    sketch.AttachmentSupport = [(plane, "")]
    sketch.MapMode = "FlatFace"
    if offset:
        sketch.AttachmentOffset = offset


def _add_body(doc, name):
    """An empty part with an empty sketch on its XY plane."""
    body = doc.addObject("PartDesign::Body", name)
    body.Label = name
    sketch = body.newObject("Sketcher::SketchObject", "Sketch")
    _attach(sketch, body.Origin)
    doc.recompute()
    return body, sketch


def _hold(spot, link):
    """Keep a new part in place, like the InPlace mate in SolidWorks.

    On a face or plane this is a Fixed joint, made the way FreeCAD's own joint
    tool does it. FreeCAD would measure a face from its centre of gravity, and
    then cutting a hole in that face makes the part slip sideways. So for a face
    the joint's frame is detached, and ride() moves it with the face instead.
    """
    import JointObject
    import UtilsAssembly

    joints = UtilsAssembly.getJointGroup(spot.owner)
    if spot.item is None:
        joint = joints.newObject("App::FeaturePython", "GroundedJoint")
        JointObject.GroundedJoint(joint, link)
        JointObject.ViewProviderGroundedJoint(joint.ViewObject)
        return
    item, element = UtilsAssembly.getComponentReference(
        spot.owner, spot.owner, f"{spot.item.Name}.{spot.element}")
    joint = joints.newObject("App::FeaturePython", IN_PLACE)
    JointObject.Joint(joint, JointObject.JointTypes.index("Fixed"))
    JointObject.ViewProviderJoint(joint.ViewObject)
    if not element.endswith("."):
        joint.Detach1 = True
        # As seen from the object with the face, which can be deep inside item.
        joint.Placement1 = item.getPlacementOf(element).inverse().multiply(link.Placement)
    joint.Proxy.setJointConnectors(joint, [[item, [element] * 2], [link, ["", ""]]])
    joint.Visibility = False


def _link(spot, body, name):
    """Show a body in the assembly at the spot."""
    label = name if body.Document != spot.owner.Document else name + "Link"
    link = spot.owner.newObject("App::Link", name + "Link")
    link.Label = label
    link.LinkedObject = body
    if spot.item:
        link.Placement = spot.item.Placement.multiply(spot.offset)
    else:
        frame = core.frame(spot.asm, spot.owner_path)
        link.Placement = frame.inverse().multiply(spot.placement)
    return link


def _path_of(spot, link):
    """The new link's path in the assembly on screen."""
    if spot.owner_path:
        shown = spot.asm.getSubObject(spot.owner_path, retType=1)
        if shown.isDerivedFrom("Assembly::AssemblyLink"):
            link = next(o for o in shown.Group if getattr(o, "LinkedObject", None) == link)
    return f"{spot.owner_path}{link.Name}."


def _new_file(name):
    """An empty file, not saved yet.

    Without a window, just like the files that open along with an assembly.
    """
    before = App.ActiveDocument
    doc = App.newDocument(name, name, True)
    # A sketch opens with the view of the active file, and this one has none.
    App.setActiveDocument(before.Name)
    doc.UndoMode = 1
    return doc


def _discard(doc, path):
    App.closeDocument(doc.Name)
    if os.path.exists(path):
        os.remove(path)


def _look_at(view, point):
    """Centre the view on a point. Opening a sketch then turns it around that."""
    camera = view.getCameraNode()
    ahead = view.getViewDirection() * camera.focalDistance.getValue()
    camera.position.setValue(*(point - ahead))


def new_part(spot, name, is_layout=False):
    """Make a part at the spot and open a sketch in it. All of it, or nothing."""
    step = "Layout Sketch" if is_layout else "New Part"
    owner = spot.owner
    if session.current:
        session.leave()
    gui_doc = Gui.getDocument(spot.asm.Document.Name)
    if gui_doc.getInEdit():
        session.stop_editing(gui_doc)
    App.setActiveDocument(spot.asm.Document.Name)
    Gui.Selection.clearSelection()
    file, path = None, ""
    done = []
    try:
        with _steps(step, owner.Document, spot.asm.Document):
            if _in_own_files(owner):
                file, path = _new_file(name), _file_for(owner, name)
            body, sketch = _add_body(file or owner.Document, name)
            if is_layout:
                body.addProperty(  # hidden
                    "App::PropertyBool", core.LAYOUT_MARK, core.GROUP, "Drives other parts", 4)
            if file:
                file.saveAs(path)
                file.clearUndos()
            else:
                body.ViewObject.Visibility = False  # seen through the link
            link = _link(spot, body, name)
            if settings.linking() or is_layout:  # else it is only put there, and can be moved
                _hold(spot, link)
            owner.Document.recompute()
            spot.asm.Document.recompute()
            where = _path_of(spot, link)
        done = list(dict.fromkeys((owner.Document, spot.asm.Document)))
        session.enter(spot.asm, where, body)
        _look_at(session.current.view, spot.placement.Base)
        if not gui_doc.setEdit(spot.asm, 0, f"{where}{sketch.Name}."):
            raise core.InContextError(f"FreeCAD could not open a sketch in {name}.")
    except BaseException:
        session.leave()
        for doc in done:
            doc.undo()
        if file:
            _discard(file, path)
        raise
    say(f"Editing {body.Label} in {spot.asm.Label}")
    return body


def start_new_part():
    """New Part was pressed."""
    if SpotPicker.active:
        stop_picking()
        return
    spot = selected_spot()
    if spot:
        _name_and_make(spot)
    else:
        SpotPicker(*current_assembly(), _name_and_make).start()


def _name_and_make(spot):
    name = ask_name(spot.owner)
    if name:
        new_part(spot, name)


# --- keeping parts on their face -------------------------------------------


def _face_shift(joint, side):
    """How far the face of an in-place joint is from the part on it, or None."""
    item, (element, *_) = getattr(joint, f"Reference{side}")
    face = item.getSubObject(element)
    plane = face.findPlane() if face else None
    if plane is None:
        return None
    here = item.getPlacementOf(element).multiply(getattr(joint, f"Placement{side}"))
    out = here.Rotation.multVec(App.Vector(0, 0, 1))
    slope = out.dot(plane.Axis)
    if abs(slope) < 0.01:  # turned on its side: not the same face any more
        return None
    return (plane.Position - here.Base).dot(plane.Axis) / slope


def ride(changed):
    """Move parts along with the face they were made on.

    Only for a size change in one of these files: a part that is moved takes
    the ones on it along through the joint.
    """
    for doc in App.listDocuments().values():
        for joint in doc.findObjects("App::FeaturePython"):
            if joint.Name.startswith(IN_PLACE) and hasattr(joint, "Detach1"):
                _ride(joint, changed)


def _ride(joint, changed):
    refs = joint.Reference1, joint.Reference2
    side = next((i for i, detached in enumerate((joint.Detach1, joint.Detach2)) if detached), None)
    if side is None or not all(refs) or "Face" not in refs[side][1][0]:
        return
    item, part = refs[side][0], refs[1 - side][0]
    if joint.Suppressed or item.getLinkedObject(True).Document.Name not in changed:
        return
    try:
        shift = _face_shift(joint, side + 1)
    except (ValueError, IndexError, RuntimeError):
        return  # the face is gone, and FreeCAD marks the joint for that
    if shift is None or abs(shift) < core.POSITION_TOLERANCE:
        return
    name = f"Placement{side + 1}"
    frame = getattr(joint, name).multiply(App.Placement(App.Vector(0, 0, shift), App.Rotation()))
    setattr(joint, name, frame)
    # The solver leaves parts alone that are not joined to the ground.
    part.Placement = item.getPlacementOf(refs[side][1][0]).multiply(frame)
    joint.Proxy.getAssembly(joint).solve()


# --- Layout Sketch ---------------------------------------------------------


def _selected_sketch():
    """(assembly, path) of a selected layout, or of another sketch not in a part."""
    for sel in Gui.Selection.getSelectionEx("", 0):
        for sub in sel.SubElementNames if _is_assembly(sel.Object) else ():
            path = sub[:sub.rfind(".") + 1]
            obj = core.resolve(sel.Object, path) if path else None
            if core.is_sketch(obj):
                if (not _walk(sel.Object, sub)[2]
                        or core.is_layout_part(obj.getParentGeoFeatureGroup())):
                    return sel.Object, path
            elif core.is_layout_part(obj):
                return sel.Object, _sketch_path(path, obj)
    return None


def _sketch_path(path, body):
    sketch = next((o for o in body.Group if core.is_sketch(o)), None)
    if sketch is None:
        raise core.InContextError(f"{body.Label} has no sketch any more.")
    return f"{path}{sketch.Name}."


def _find_layout(asm):
    """The path of the layout in an assembly, or None."""
    for obj in asm.Group:
        if core.is_sketch(obj) and obj.Name.startswith(LAYOUT):
            return obj.Name + "."
        if obj.isDerivedFrom("App::Link") and core.is_layout_part(obj.getLinkedObject(True)):
            return _sketch_path(obj.Name + ".", obj.getLinkedObject(True))
    return None


def _add_layout_part(spot):
    number, name = 1, LAYOUT
    while name_problem(spot.owner, name):
        number += 1
        name = f"{LAYOUT}{number}"
    # Parts follow the layout, so it must not be held by one.
    new_part(Spot(spot.asm, spot.asm, "", spot.placement), name, is_layout=True)


def _add_layout(spot):
    asm = spot.asm
    with core.transaction("Layout Sketch", asm.Document):
        sketch = asm.newObject("Sketcher::SketchObject", LAYOUT)
        # On the assembly's own plane, also for a face: parts follow the layout,
        # so it must not follow a part.
        _attach(sketch, asm.Origin, core.frame(asm, "").inverse().multiply(spot.placement))
        asm.Document.recompute()
    return sketch


def _middle(asm):
    """The middle of the parts in an assembly, so that they stay in sight."""
    box = App.BoundBox()
    for obj in asm.Group:
        if obj.ViewObject.Visibility and hasattr(obj, "Placement") and not core.is_sketch(obj):
            box.add(obj.ViewObject.getBoundingBox())
    return box.Center if box.isValid() else core.frame(asm, "").Base


def layout():
    """Layout Sketch was pressed."""
    stop_picking()
    spot, found = None, _selected_sketch()
    if not found:
        spot = selected_spot()
        asm = spot.asm if spot else current_assembly()[0]
        path = None if spot else _find_layout(asm)
        if path is None:
            place = spot or spot_at_origin(asm)
            if _in_own_files(asm):
                _add_layout_part(place)
                if not spot:
                    _look_at(session.current.view, _middle(asm))
                return
            path = _add_layout(place).Name + "."
        found = asm, path
    asm, path = found
    session.leave()
    gui_doc = Gui.getDocument(asm.Document.Name)
    if gui_doc.getInEdit():
        session.stop_editing(gui_doc)
    body = core.body_of(core.resolve(asm, path))
    if body:
        session.enter(asm, path[:path.rstrip(".").rfind(".") + 1], body)
    if not gui_doc.setEdit(asm, 0, path):
        raise core.InContextError("FreeCAD could not open the layout sketch.")
    if not spot:
        # FreeCAD looks at the sketch's origin, and the parts can be far from that.
        _look_at(gui_doc.activeView(), _middle(asm))


def _leave_layout():
    """Closing a layout goes straight back to the assembly, wherever it is kept."""
    now = session.current
    if (now and core.exists(now.body) and core.is_layout_part(now.body)
            and not Gui.getDocument(now.asm.Document.Name).getInEdit()):
        session.leave()


class _Watcher:
    """Fades the parts while a sketch of the assembly itself is open."""

    def __init__(self):
        self.faded = []

    def slotInEdit(self, view_provider):
        stop_picking()
        self.restore()
        sketch = getattr(view_provider, "Object", None)
        if not core.is_sketch(sketch) or not _is_assembly(sketch.getParentGeoFeatureGroup()):
            return
        session.show_dependents(sketch)
        for obj in sketch.getParentGeoFeatureGroup().Group:
            root = getattr(obj.ViewObject, "RootNode", None)
            if root is not None and obj != sketch:
                node = session.fade_node()
                root.insertChild(node, 0)
                self.faded.append((root, node))

    def slotResetEdit(self, _):
        self.restore()
        QtCore.QTimer.singleShot(0, _leave_layout)

    def slotDeletedDocument(self, _):
        stop_picking()

    def restore(self):
        for root, node in self.faded:
            root.removeChild(node)
        self.faded = []


class _Undone:
    """Leaves the context when the part in it is gone, such as after undo."""

    waiting = False

    def slotDeletedObject(self, _):
        if session.current and not self.waiting:
            self.waiting = True
            QtCore.QTimer.singleShot(0, self.check)  # let FreeCAD finish first

    def check(self):
        self.waiting = False
        now = session.current
        try:
            if now and core.resolve(now.asm, now.path) != now.body:
                session.leave()
        except ReferenceError:  # the assembly is gone too
            session.leave()


class _SizeWatcher:
    """Calls ride() after a recompute, undo or redo."""

    def __init__(self):
        self.changed = set()

    def slotRecomputedDocument(self, doc):
        if not self.changed:
            QtCore.QTimer.singleShot(0, self.run)  # let FreeCAD finish first
        self.changed.add(doc.Name)

    slotUndoDocument = slotRedoDocument = slotRecomputedDocument

    def run(self):
        changed, self.changed = self.changed, set()
        ride(changed)


_watcher = _Watcher()
_sizes = _SizeWatcher()
_undone = _Undone()


def install():
    Gui.addDocumentObserver(_watcher)
    App.addDocumentObserver(_undone)
    App.addDocumentObserver(_sizes)
    session.listeners.append(stop_picking)
