# SPDX-License-Identifier: GPL-3.0-or-later
"""References between parts of an assembly. No GUI imports here.

A reference is one PartDesign::SubShapeBinder in the edited body. It holds the
whole source body (Relative = False) at a placement captured from the assembly,
so it follows the source's size but not its position.

"Path" below means a subname inside the assembly that ends with a dot, such as
"ElbowLink.BearingLink.". It identifies one instance of a part.
"""

import contextlib
import os

import FreeCAD as App
import Part
import Sketcher

GROUP = "InContext"
LAYOUT_MARK = "InContextLayout"
UP_TO_DATE = "Up to date"
MOVED = "Moved"
FROZEN = "Frozen"
BROKEN = "Broken off"
MISSING = "Source missing"
FAILED = "Source has an error"
UNKNOWN = "Assembly not open"

# FreeCAD's joint solver stops with parts this far off. Not a real move.
POSITION_TOLERANCE = 2e-3  # mm
ANGLE_TOLERANCE = 5e-5  # rad
# Parts this close to parallel or square are meant to be exactly so.
SQUARE_TOLERANCE = 2e-4  # rad, about 0.01 degrees


class InContextError(Exception):
    """A problem whose message can be shown to the user as it is."""


class CircularReferenceError(InContextError):
    pass


# --- transactions ----------------------------------------------------------


@contextlib.contextmanager
def transaction(name, doc):
    """One undo step in doc.

    Undo lists are per document since FreeCAD 26, and App.setActiveTransaction
    only covers the active one. This addon only changes the edited part's file.
    """
    doc.openTransaction(name)
    try:
        yield
    except BaseException:
        doc.abortTransaction()
        raise
    doc.commitTransaction()


# --- finding parts in the assembly -----------------------------------------


def is_body(obj):
    return obj is not None and obj.isDerivedFrom("PartDesign::Body")


def is_sketch(obj):
    return obj is not None and obj.isDerivedFrom("Sketcher::SketchObject")


def is_layout_part(obj):
    """Whether this is a layout that has its own file, like the parts.

    Parts in other files that follow a sketch in the assembly's file would make
    the files refer to each other. FreeCAD then warns about "cyclic dependencies"
    on Save All, and Save leaves the parts out without saying so.
    """
    return obj is not None and hasattr(obj, LAYOUT_MARK)


def is_layout(sketch):
    """Whether parts follow this sketch, so that it cannot follow one itself."""
    parent = sketch.getParentGeoFeatureGroup()
    return parent is not None and (
        parent.isDerivedFrom("Assembly::AssemblyObject") or is_layout_part(parent))


def resolve(asm, path):
    """The real object behind an instance path, or None."""
    obj = asm.getSubObject(path, retType=1)
    return obj.getLinkedObject(True) if obj else None


def split_pick(asm, subname):
    """Split a picked subname into (instance path, source object, element).

    The source is the body that owns the picked geometry. Sketches, and parts
    without a body such as imported STEP files, are their own source.
    """
    names = subname.split(".")
    element = names.pop()
    path, plain = "", None
    for name in names:
        path += name + "."
        obj = resolve(asm, path)
        if obj is None:
            return None
        if is_body(obj):
            check_scale(asm, path)
            shown = asm.getSubObject(subname, retType=1)
            shown = shown.getLinkedObject(True) if shown else obj
            if is_sketch(shown):
                return subname[: len(subname) - len(element)], shown, element
            if shown != obj and shown != obj.Tip:
                # The reference holds the finished shape, not this one.
                raise InContextError(
                    f"{shown.Label} is not the finished shape of {obj.Label}. "
                    "Pick on the finished part."
                )
            return path, obj, element
        if obj.isDerivedFrom("Part::Feature"):
            plain = path, obj
    if not plain:
        return None
    check_scale(asm, plain[0])
    return (*plain, element)


def check_scale(asm, path):
    """Refuse parts that a link shows scaled or mirrored. A reference reads the
    part itself, so its geometry would land somewhere else than it looks."""
    names = path.split(".")[:-1]
    for i in range(len(names)):
        obj = asm.getSubObject(".".join(names[: i + 1]) + ".", retType=1)
        scale = getattr(obj, "ScaleVector", None)
        if scale and (scale - App.Vector(1, 1, 1)).Length > 1e-9:
            raise InContextError(
                f"{obj.Label} is scaled in the assembly. Links only work at full size.")


def frame(asm, path):
    """Global placement that the instance's own geometry is drawn in.

    getSubObject leaves out the linked object's placement when the link has
    LinkTransform set, so it is added here.
    """
    placement = asm.getSubObject(path, retType=3)
    obj = asm.getSubObject(path, retType=1)
    if placement is None or obj is None:
        return None
    if obj.isDerivedFrom("App::Link"):
        _, extra = obj.getLinkedObject(recursive=True, matrix=App.Matrix(), transform=False)
        placement = placement.multiply(App.Placement(extra))
    return placement


def capture(asm, target_path, source_path):
    """Where the source is now, as seen from the target body."""
    target, source = frame(asm, target_path), frame(asm, source_path)
    if target is None or source is None:
        raise InContextError("That part is no longer in the assembly.")
    placement = target.inverse().multiply(source)
    return App.Placement(placement.Base, squared(placement.Rotation))


def shown_edges(asm, item):
    """The edges of something in an assembly, in the assembly's coordinates."""
    try:
        return Part.getShape(asm, item.Name + ".", needSubElement=False).Edges
    except (Part.OCCError, RuntimeError, ValueError, TypeError):
        return []  # joints have no shape


def rounded(point):
    """For comparing points."""
    return round(point.x, 3), round(point.y, 3), round(point.z, 3)


def squared(rotation):
    """Line up axes that are parallel but for the solver's residue.

    A circle seen at the slightest tilt becomes an ellipse in the sketch, and
    then neither joints nor radius dimensions accept it.
    """
    axes = [App.Vector(1, 0, 0), App.Vector(0, 1, 0), App.Vector(0, 0, 1)]
    left = list(axes)
    while left:  # the closest pair first, then any turn around it
        pairs = [
            ((rotation.multVec(ours) - theirs).Length, i, theirs)
            for i, ours in enumerate(left)
            for theirs in (sign * a for a in axes for sign in (1, -1))]
        off, i, theirs = min(pairs, key=lambda pair: pair[0])
        if off > SQUARE_TOLERANCE:
            break
        fix = App.Rotation(rotation.multVec(left.pop(i)), theirs)
        rotation = fix.multiply(rotation)
    return rotation


def same_placement(a, b):
    if (a.Base - b.Base).Length > POSITION_TOLERANCE:
        return False
    return a.Rotation.inverted().multiply(b.Rotation).Angle < ANGLE_TOLERANCE


# --- loop guard ------------------------------------------------------------


def dependency_chain(start, goal):
    """Objects leading from start to goal, or None if start doesn't need goal.

    Walks body contents as well as OutList: OutListRecursive on the body alone
    can miss references that no feature uses yet.
    """
    came_from = {start: None}
    queue = [start]
    while queue:
        obj = queue.pop(0)
        if obj == goal:
            chain = []
            while obj is not None:
                chain.append(obj)
                obj = came_from[obj]
            return chain[::-1]
        for child in list(obj.OutList) + list(getattr(obj, "Group", None) or []):
            if child is not None and child not in came_from:
                came_from[child] = obj
                queue.append(child)
    return None


def check_loop(target, source):
    if target == source:
        raise CircularReferenceError(f"{target.Label} cannot reference itself.")
    chain = dependency_chain(source, target)
    if chain is None:
        return
    parts = [o.Label for o in chain if is_body(o) or o in (source, target)]
    raise CircularReferenceError(
        f"{target.Label} cannot reference {source.Label}: that would be circular.\n"
        + " depends on ".join(parts)
        + "."
    )


# --- references ------------------------------------------------------------

_PROPERTIES = {
    "AssemblyFile": "File of the assembly the position came from, as seen from this file",
    "AssemblyDocument": "Document name of that assembly",
    "AssemblyObject": "Name of that assembly",
    "TargetPath": "This part's path in the assembly",
    "SourcePath": "The referenced part's path in the assembly",
    "SourceLabel": "Name of the referenced part",
}


def is_reference(obj):
    return GROUP in obj.PropertiesList and obj.isDerivedFrom("PartDesign::SubShapeBinder")


def references(body):
    return [o for o in body.Group if is_reference(o)]


def name_of(source):
    """A name for a source that says which part it is in."""
    body = body_of(source)
    return f"{source.Label} in {body.Label}" if body else source.Label


def source_of(ref):
    return ref.Support[0][0] if ref.Support else None


def _relative(doc, base):
    """Path to a document's file from another's, empty if they are the same.

    Never a full path: those break when the folder moves, and give away the
    user's name when the files are shared.
    """
    if doc == base or not doc.FileName:
        return ""
    try:
        path = os.path.relpath(
            os.path.realpath(doc.FileName), os.path.dirname(os.path.realpath(base.FileName)))
    except ValueError:  # on another drive
        path = os.path.basename(doc.FileName)
    return path.replace(os.sep, "/")


def _stamp(ref, asm, target_path, source_path, source):
    if GROUP not in ref.PropertiesList:
        ref.addProperty("App::PropertyBool", GROUP, GROUP, "Made by the In-Context addon")
        for name, doc in _PROPERTIES.items():
            ref.addProperty("App::PropertyString", name, GROUP, doc)
    ref.InContext = True
    ref.AssemblyFile = _relative(asm.Document, ref.Document)
    ref.AssemblyDocument = asm.Document.Name
    ref.AssemblyObject = asm.Name
    ref.TargetPath = target_path
    ref.SourcePath = source_path
    ref.SourceLabel = name_of(source)
    for name in (GROUP, *_PROPERTIES):
        ref.setEditorMode(name, 1)


def find_reference(target, source, asm, target_path, source_path):
    for ref in references(target):
        if (
            source_of(ref) == source
            and ref.SourcePath == source_path
            and ref.TargetPath == target_path
            and find_assembly(ref) == asm
        ):
            return ref
    return None


def add_reference(asm, target, target_path, source, source_path):
    """Return the reference to this source instance, making it if needed."""
    ref = find_reference(target, source, asm, target_path, source_path)
    if ref:
        return ref
    check_loop(target, source)
    if target.Document != source.Document:
        for part in (target, source):
            if not part.Document.FileName:
                raise InContextError(
                    f"Save {part.Document.Label} first. "
                    "FreeCAD can only link between saved files."
                )
    check_scale(asm, target_path)
    check_scale(asm, source_path)
    placement = capture(asm, target_path, source_path)
    ref = target.newObject("PartDesign::SubShapeBinder", "Context")
    ref.Label = f"Context {name_of(source)}"
    ref.Relative = False
    # Otherwise the lines of a sketch are cut up wherever they cross.
    ref.MakeFace = False
    # Always the whole body: single faces and edges can land in the wrong place.
    ref.Support = [(source, ("",))]
    ref.Placement = placement
    _stamp(ref, asm, target_path, source_path, source)
    if ref.ViewObject:
        ref.ViewObject.Visibility = False
    ref.recompute()
    if ref.Shape.isNull():
        raise InContextError(f"FreeCAD could not read the shape of {source.Label}.")
    return ref


def _all_references():
    for doc in App.listDocuments().values():
        for ref in doc.findObjects("PartDesign::SubShapeBinder"):
            if is_reference(ref):
                yield ref


def _links_to(doc):
    """(reference, its file) for links to this file in other open files."""
    for ref in _all_references():
        source = source_of(ref)
        if source and source.Document == doc != ref.Document:
            yield ref, ref.Document


def _looks_like_source(ref, source):
    """Whether a reference still has the size and shape of its source."""
    ours, theirs = ([_fingerprint(e) for e in _local_shape(o).Edges] for o in (ref, source))

    def same():
        return len(ours) == len(theirs) and all(
            abs(a - b) < 1e-5 for x, y in zip(ours, theirs) for a, b in zip(x, y))

    if same():
        return True
    for prints in (ours, theirs):  # sketches are numbered differently
        prints.sort(key=lambda numbers: [round(n, 3) for n in numbers])
    return same()


def _missed_a_change(ref):
    source = source_of(ref)
    return bool(
        source and ref.BindMode == "Synchronized" and not source.Shape.isNull()
        and ("Touched" in ref.State or not _looks_like_source(ref, source)))


def mark_old_shapes(doc):
    """Mark references in this file that got an old shape back from undo.
    Returns whether there are any."""
    old = [ref for ref in _all_references() if ref.Document == doc and _missed_a_change(ref)]
    for ref in old:
        ref.touch()
    return bool(old)


def mark_missed(docs):
    """Mark links that missed a size change while their file was closed.

    FreeCAD notices some of these when it opens a file, and then waits for a
    refresh. It does not if the changed file was opened first. Returns the files
    with the changed sources.
    """
    changed = []
    for ref in _all_references():
        source = source_of(ref)
        if (
            source and source.Document != ref.Document
            and (source.Document in docs or ref.Document in docs) and _missed_a_change(ref)
        ):
            ref.touch()
            changed.append(source.Document)
    return list(dict.fromkeys(changed))


def mark_outdated(doc):
    """Have every link to this file read its shape again."""
    for ref, _ in _links_to(doc):
        ref.touch()


def followers(doc):
    """Other open files with outdated references to this one, then their
    assemblies, which show the result."""
    parts, assemblies = [], []
    for ref, other in _links_to(doc):
        if "Touched" in ref.State:
            asm = find_assembly(ref)
            parts.append(other)
            if asm:
                assemblies.append(asm.Document)
    return list(dict.fromkeys(parts + assemblies))


def links_by_file(doc):
    """(reference, assembly) where one is in this file and the other is not."""
    found = []
    for ref in _all_references():
        asm = find_assembly(ref)
        if asm and asm.Document != ref.Document and doc in (asm.Document, ref.Document):
            found.append((ref, asm))
    return found


def store_file(ref, asm):
    """Note the assembly's file again, after one of the two was saved elsewhere."""
    path = _relative(asm.Document, ref.Document)
    if ref.AssemblyFile != path:
        ref.AssemblyFile = path


def find_assembly(ref):
    """The open assembly a reference was captured from, or None."""
    docs = list(App.listDocuments().values())
    if ref.AssemblyFile:
        here = os.path.dirname(os.path.realpath(ref.Document.FileName))
        wanted = os.path.normcase(os.path.realpath(os.path.join(here, ref.AssemblyFile)))
        found = [
            d for d in docs
            if d.FileName and os.path.normcase(os.path.realpath(d.FileName)) == wanted
        ]
        if not found and not os.path.exists(wanted):  # moved or renamed
            name = os.path.basename(ref.AssemblyFile)
            found = [d for d in docs if os.path.basename(d.FileName) == name]
            if len(found) != 1:
                return _find_renamed(ref, docs)
    else:
        found = [ref.Document]
    for doc in found:
        asm = doc.getObject(ref.AssemblyObject)
        if asm and asm.getSubObject(ref.TargetPath, retType=1):
            return asm
    return None


def _find_renamed(ref, docs):
    """The one open assembly that has both parts where the reference says."""
    found = []
    for doc in docs:
        asm = doc.getObject(ref.AssemblyObject)
        if (
            asm and asm.isDerivedFrom("Assembly::AssemblyObject") and source_of(ref)
            and resolve(asm, ref.TargetPath) == body_of(ref)
            and resolve(asm, ref.SourcePath) == source_of(ref)
        ):
            found.append(asm)
    return found[0] if len(found) == 1 else None


def state(ref):
    if ref.BindMode == "Detached":
        return BROKEN
    source = source_of(ref)
    if source is None or ref.Shape.isNull() or not ref.isValid():
        return MISSING
    if ref.BindMode == "Frozen":
        return FROZEN
    asm = find_assembly(ref)
    if asm is None:
        return UNKNOWN
    if resolve(asm, ref.SourcePath) != source:
        return MISSING
    if not same_placement(ref.Placement, capture(asm, ref.TargetPath, ref.SourcePath)):
        return MOVED
    return FAILED if _has_error(source) else UP_TO_DATE


def _has_error(source):
    """Whether size changes are stuck. The reference keeps the last good shape."""
    return source.Shape.isNull() or not all(
        o.isValid() for o in (source, *getattr(source, "Group", ())))


def update_position(ref):
    """Recapture the source's position. Returns True if it changed."""
    now = state(ref)
    if now in (UP_TO_DATE, FAILED):
        return False
    if now == UNKNOWN:
        name = os.path.basename(ref.AssemblyFile) or ref.AssemblyDocument
        raise InContextError(f"Open the assembly {name} first.")
    if now != MOVED:
        raise InContextError(f"{ref.Label}: {now.lower()}, position not updated.")
    asm = find_assembly(ref)
    ref.Placement = capture(asm, ref.TargetPath, ref.SourcePath)
    return True


def freeze(ref, frozen=True):
    """Stop (or resume) following the source's size."""
    if ref.BindMode == "Detached":
        raise InContextError(f"{ref.Label} is already broken off.")
    ref.BindMode = "Frozen" if frozen else "Synchronized"


def break_link(ref):
    """Drop the link for good. The geometry stays as it is."""
    ref.Support = []  # FreeCAD does this too, but too late for undo to restore it
    ref.BindMode = "Detached"


# --- sketches --------------------------------------------------------------


def body_of(obj):
    parent = obj.getParentGeoFeatureGroup()
    return parent if is_body(parent) else None


def _fingerprint(shape):
    """Numbers that identify an edge, face or vertex by where and what it is."""
    if shape.ShapeType == "Vertex":
        return [*shape.Point]
    box = shape.BoundBox
    size = shape.Area if shape.ShapeType == "Face" else shape.Length
    return [size, *shape.CenterOfMass, box.XMin, box.YMin, box.ZMin,
            box.XMax, box.YMax, box.ZMax]


def _local_shape(obj):
    shape = obj.Shape.copy()
    shape.Placement = App.Placement()
    return shape


def match_element(ref, element):
    """The reference's own name for an element of its source.

    Bodies keep their numbering. Sketches do not: the reference joins their
    lines into wires, which reorders them. So compare the geometry itself.
    """
    source = source_of(ref)
    kind = element.rstrip("0123456789")
    if source is None or kind not in ("Edge", "Face", "Vertex"):
        raise InContextError("Pick an edge, a face or a vertex.")
    kinds = {"Edge": "Edges", "Face": "Faces", "Vertex": "Vertexes"}[kind]
    index = int(element[len(kind):]) - 1
    ours, theirs = (getattr(_local_shape(o), kinds) for o in (ref, source))
    if index >= len(theirs):
        raise InContextError(f"{source.Label} no longer has {element}.")
    wanted = _fingerprint(theirs[index])

    def matches(shape):
        return all(abs(a - b) < 1e-5 for a, b in zip(_fingerprint(shape), wanted))

    if index < len(ours) and matches(ours[index]):
        return element
    for i, shape in enumerate(ours):
        if matches(shape):
            return f"{kind}{i + 1}"
    raise InContextError(
        f"{ref.Label} does not match {source.Label}. Recompute, then try again."
    )


def add_to_sketch(sketch, ref, element, defining=False):
    """Add an element of a reference's source as external geometry.

    Defining geometry is part of the sketch's profile and can be padded or
    pocketed. Otherwise it is only a guide. Returns False if the sketch already
    has the element.
    """
    return add_external(sketch, ref, match_element(ref, element), defining)


def copy_to_sketch(sketch, asm, target, target_path, source, source_path, element,
                   construction=False):
    """Copy an element of another part into the sketch, without a link.
    False if the sketch already has it."""
    doc = sketch.Document
    with transaction("Convert Entities", doc):
        # FreeCAD does the projecting. The link it needs for that goes again.
        known = references(target)
        ref = add_reference(asm, target, target_path, source, source_path)
        element = match_element(ref, element)
        added = add_external(sketch, ref, element)
        copies = [sketch.ExternalGeo[-1 - n].copy() for n in external_numbers(sketch, ref, element)]
        if added:
            remove_external(sketch, ref, element)
        if ref not in known:
            doc.removeObject(ref.Name)
        for copy in copies:
            for name in ("Sketcher::ExternalGeometryExtension", "Sketcher::SketchGeometryExtension"):
                if copy.hasExtensionOfType(name):
                    copy.deleteExtensionOfType(name)
        # Nothing marks a copy as a copy, so a second click looks for the same shape.
        copies = [copy for copy in copies
                  if not any(copy.isSame(old, 1e-6, 1e-6) for old in sketch.Geometry)]
        sketch.addGeometry(copies, construction)
        if not copies:
            doc.abortTransaction()  # no empty undo step
    return bool(copies)


def add_external(sketch, obj, element, defining=False):
    """Add an element of an object in the same body. False if already there."""
    if has_external(sketch, obj, element):
        return False
    try:
        sketch.addExternal(obj.Name, element, defining)
    except (ValueError, RuntimeError) as err:
        raise InContextError(f"FreeCAD could not add {element} to {sketch.Label}.") from err
    return True


def has_external(sketch, obj, element):
    return exists(obj) and any(o == obj and element in names for o, names in sketch.ExternalGeometry)


def external_numbers(sketch, obj, element):
    """The numbers that constraints use for this external geometry."""
    if not has_external(sketch, obj, element):
        return []
    entries = [(o, name) for o, names in sketch.ExternalGeometry for name in names]
    refs = list(dict.fromkeys(ext.Ref for ext in _external_flags(sketch) if ext.Ref))
    ref = refs[entries.index((obj, element))]
    return [
        -1 - i for i, geometry in enumerate(sketch.ExternalGeo)
        if any(getattr(ext, "Ref", None) == ref for ext in geometry.getExtensions())
    ]


def external_geometry(sketch, obj, element):
    """The guide in the sketch that follows this element."""
    numbers = external_numbers(sketch, obj, element)
    if not numbers:
        raise InContextError(f"FreeCAD could not add {element} to {sketch.Label}.")
    return sketch.ExternalGeo[-1 - numbers[0]]


def is_idle(ref):
    """Whether nothing in the part uses this reference."""
    return all(user == body_of(ref) for user in ref.InList)


def exists(obj):
    try:
        return bool(obj.Name)
    except ReferenceError:
        return False


def external_name(sketch, obj, element):
    """What the sketch calls an external edge, or None."""
    numbers = external_numbers(sketch, obj, element)
    return f"ExternalEdge{-2 - numbers[0]}" if numbers and element.startswith("Edge") else None


def external_center(sketch, obj, element):
    """What the sketch calls the centre of a round external edge, or None."""
    spots = [(number, 3) for number in external_numbers(sketch, obj, element)
             if hasattr(sketch.ExternalGeo[-1 - number], "Center")]
    index = 0
    while spots:
        spot = tuple(sketch.getGeoVertexIndex(index))
        if spot in spots:
            return f"Vertex{index + 1}"
        if spot[0] < -len(sketch.ExternalGeo):
            break  # past the last one
        index += 1
    return None


def edge_number(name):
    """The number constraints use for what the sketch calls Edge1 or ExternalEdge1."""
    kind = name.rstrip("0123456789")
    if name == kind or kind not in ("Edge", "ExternalEdge"):
        return None
    number = int(name[len(kind):])
    return number - 1 if kind == "Edge" else -2 - number


def sketch_line(sketch, number):
    """The straight line with this number, a guide included, or None."""
    if number is None or number in (-1, -2):  # the axes
        return None
    try:
        line = sketch.Geometry[number] if number >= 0 else sketch.ExternalGeo[-1 - number]
    except IndexError:
        return None
    return line if isinstance(line, Part.LineSegment) else None


def on_edge_to_middle(sketch, middles):
    """Turn the last constraint, a point on a line, into the point on its middle.

    Only for lines in middles. True if it did. FreeCAD has no constraint of that
    name: the ends of the line are symmetric to the point.
    """
    doc = sketch.Document
    last = sketch.Constraints[-1] if sketch.Constraints else None
    if last is None or last.Type != "PointOnObject" or last.Second not in middles \
            or not doc.UndoNames or not doc.UndoNames[0].startswith("Add point on object"):
        return False
    point, line = (last.First, last.FirstPos), last.Second
    doc.undo()  # or it would take two steps to undo
    with transaction("Add midpoint constraint", doc):
        index = sketch.addConstraint(Sketcher.Constraint("Symmetric", line, 1, line, 2, *point))
        if sketch.solve() != 0 or sketch.RedundantConstraints:
            sketch.delConstraint(index)
            sketch.addConstraint(Sketcher.Constraint("PointOnObject", *point, line))
            sketch.solve()
        doc.recompute()
    return True


def looks_like_a_point(sketch, obj, element):
    """Whether an edge points straight at the sketch, and so shrinks to a dot."""
    numbers = external_numbers(sketch, obj, element)
    return element.startswith("Edge") and any(
        sketch.ExternalGeo[-1 - n].TypeId == "Part::GeomPoint" for n in numbers)


def end_of(obj, edge):
    """The name of a point at the end of an edge."""
    shape = obj.Shape
    end = shape.getElement(edge).Vertexes[0]
    return next(f"Vertex{i + 1}" for i, v in enumerate(shape.Vertexes) if v.isSame(end))


def is_unused_external(sketch, obj, element):
    numbers = external_numbers(sketch, obj, element)
    return bool(numbers) and not any(
        n in numbers for c in sketch.Constraints for n in (c.First, c.Second, c.Third))


def remove_external(sketch, obj, element):
    numbers = external_numbers(sketch, obj, element)
    if numbers:
        sketch.delExternal(-3 - numbers[0])


def _external_flags(sketch):
    for geometry in sketch.ExternalGeo:
        for extension in geometry.getExtensions():
            if type(extension).__name__ == "ExternalGeometryExtension":
                yield extension


def lost_geometry(ref):
    """Sketches using an edge that the source no longer has, with counts.

    FreeCAD keeps a dead copy of such geometry and still calls the sketch
    up to date, so this has to be looked for.
    """
    lost = {}
    body = body_of(ref)
    for obj in body.Group if body else []:
        if not obj.isDerivedFrom("Sketcher::SketchObject"):
            continue
        count = sum(
            1 for ext in _external_flags(obj)
            if ext.Ref.split(".")[0] == ref.Name and ext.testFlag("Missing")
        )
        if count:
            lost[obj] = count
    return lost


def reconnect(ref):
    """Give sketches another chance to find edges that have come back."""
    for sketch in lost_geometry(ref):
        sketch.touch()
