# SPDX-License-Identifier: GPL-3.0-or-later
"""Dimensions straight to other parts, without converting edges first.

FreeCAD's own Dimension tool takes edges of the part being edited, but not of
other parts. While that tool runs in a sketch opened from an assembly, this
watches the clicks. For an edge or point of another part it adds a guide linked
to it, and hands that to the tool. The preview, the label and the value box
are all FreeCAD's.
"""

import contextlib

import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets

from . import core, marks, picker, session, settings

TOOL = "Sketcher_Dimension"
GROUP = "Sketcher_CompDimensionTools"
HINT = "Click sketch geometry, or an edge or point of any part. Esc: finish."
_LEFT = QtCore.Qt.LeftButton
PRESS = (QtCore.QEvent.MouseButtonPress, QtCore.QEvent.MouseButtonDblClick)

SPOTS = {"center": "the center of ", "middle": "the middle of ", "corner": "a corner of "}

active = None  # the running Helper, if any


class Helper(picker.Picker):
    """Feeds the running Dimension tool with geometry of the whole assembly."""

    kinds = ("Vertex", "Edge")
    step = "Link for dimension"  # in the undo list
    verb = "Dimension to"
    near = marks.NEAR  # how close centres are marked

    def __init__(self, asm, path, sketch):
        super().__init__(asm, path + sketch.Name + ".", None, None)
        self.asm_path, self.sketch = path, sketch
        self.cursor = self.surface.cursor()
        self.picked = set()  # what the tool has so far for this dimension
        self.guides = []  # (object, element) added here
        self.links = []  # references made here
        self.steps = 0  # undo steps for them
        self.linked = None  # the last (object, element)
        self.hint = HINT  # said when nothing is under the mouse
        self.allowed = False  # to take what is hovered
        self.handled = False  # the button that is down was dealt with here
        self.busy = False  # a click is being linked, or handed on
        self.released = None  # the button came up meanwhile
        self.marks = marks.Marks(self, self.near)

    def tool_runs(self):
        """FreeCAD does not say when a tool ends, but its cursor goes away."""
        now = self.surface.cursor()
        if is_tool_cursor(now):
            return now.pixmap().cacheKey() == self.cursor.pixmap().cacheKey()
        # The view can replace the cursor for a moment. The tool's hint in the
        # status bar stays until the end.
        hint = Gui.getMainWindow().findChild(QtWidgets.QLabel, "hintLabel")
        return bool(hint and hint.text())

    def start(self):
        self.running = True
        QtWidgets.QApplication.instance().installEventFilter(self)
        core.App.addDocumentObserver(self)

    def tidy(self):
        """Before the guides without a use are taken out."""

    def forget(self):
        global active
        active = None

    def stop(self):
        if not self.running:
            return
        self.running = False
        self.forget()
        try:
            self.marks.close()
        except RuntimeError:
            pass  # the view is gone
        QtWidgets.QApplication.instance().removeEventFilter(self)
        core.App.removeDocumentObserver(self)
        say("")
        try:
            if self.hovered:
                Gui.Selection.clearPreselection()
        except (ReferenceError, RuntimeError):
            return  # the file was closed
        self.clean()

    def clean(self):
        """Take out what was linked and is not used."""
        try:
            if self.sketch.Document.getBookedTransactionID():
                # The next tool has its undo step open. If that tool is cancelled,
                # what is taken out now would come back.
                QtCore.QTimer.singleShot(200, lambda: self.clean())  # keeps self alive
                return
            self.tidy()
            self.take_back()
            remove_unused(self.sketch, self.guides, self.links)
        except (ReferenceError, RuntimeError):
            pass  # the file was closed

    def take_back(self):
        """If nothing was made with the links, undo them. A cancelled tool then
        leaves no undo steps."""
        doc = self.sketch.Document
        if not self.steps or doc.getBookedTransactionID() \
                or doc.UndoNames[:self.steps] != [self.step] * self.steps:
            return
        for _ in range(self.steps):
            doc.undo()
        # They should not come back with Redo either. Any new step clears that.
        doc.openTransaction(self.step)
        self.sketch.ArcFitTolerance = self.sketch.ArcFitTolerance
        doc.abortTransaction()
        doc.recompute()

    def check(self):
        try:
            if self.running and not self.tool_runs():
                self.stop()
        except RuntimeError:  # the view is gone
            self.stop()

    def slotUndoDocument(self, _):
        """Called by FreeCAD, also for files that have nothing to do with this."""
        QtCore.QTimer.singleShot(0, self.after_undo)

    def after_undo(self):
        """The tool still counts on a guide that was undone, and would draw the
        rest without it, some of it twice. So end the tool."""
        try:
            if self.running and not all(core.has_external(self.sketch, *g) for g in self.guides):
                Gui.runCommand("Sketcher_StopOperation")
                self.stop()
        except (ReferenceError, RuntimeError):
            pass  # the file was closed

    # --- mouse and keys

    def eventFilter(self, watched, event):
        kind = event.type()
        if self.busy and watched is self.surface:
            if self.busy == "replay":
                return False
            if kind == QtCore.QEvent.MouseButtonRelease:
                self.released = event.modifiers()
                return True
            return kind in (QtCore.QEvent.MouseMove, *PRESS)
        if kind == QtCore.QEvent.Leave and watched is self.surface:
            self.marks.update(None, None)
        if kind in (QtCore.QEvent.KeyPress, QtCore.QEvent.KeyRelease):
            if event.key() == QtCore.Qt.Key_Escape:
                self.picked.clear()
                QtCore.QTimer.singleShot(0, self.check)
            return False
        if watched is not self.surface:
            return False
        if kind == QtCore.QEvent.MouseMove and not event.buttons():
            if self._in_sketch():
                # The sketch does not take this back when the mouse moves off.
                Gui.Selection.clearPreselection()
            # After the sketch has looked for its own geometry there.
            position = event.position()
            QtCore.QTimer.singleShot(0, lambda: self._hover(position))
        elif kind in PRESS and event.button() == _LEFT:
            self.handled = self._press(event)
            return self.handled
        elif kind == QtCore.QEvent.MouseButtonRelease and event.button() == _LEFT:
            handled, self.handled = self.handled, False
            return handled
        return False

    def _in_sketch(self):
        """The sketch geometry under the mouse, as FreeCAD sees it."""
        found = Gui.Selection.getPreselection()
        name = found.SubElementNames[0] if found and found.SubElementNames else ""
        element = name[len(self.own_path):] if name.startswith(self.own_path) else ""
        return "" if element.startswith("Constraint") else element

    def look(self, position):
        """What a click would take: a corner, a centre or an edge."""
        hit = self.find(position)
        if hit and hit["Component"].startswith("Vertex"):
            return dict(hit, point="corner")
        center = self.marks.center_at(position)
        if hit and center and self._off(hit, position) < self._off(center, position):
            return hit  # on the edge of a circle that is tiny on the screen
        return center or hit

    def with_middle(self, hit, position):
        """The same hit, or the middle of that edge if the mouse is close to it."""
        if not hit or hit.get("point"):
            return hit
        edge = self.asm.getSubObject(hit["SubName"])
        middle = marks.middle_of(edge)
        if middle is None:
            return hit
        there = dict(hit, x=middle.x, y=middle.y, z=middle.z, point="middle")
        ends = [self.on_screen(v.Point) for v in edge.Vertexes]
        reach = min(marks.MIDDLE, QtCore.QLineF(ends[0], ends[-1]).length() / 6)
        return there if self._off(there, position) <= reach else hit

    def on_sketch(self, position):
        """A place in the 3D view as a point in the sketch, or None if seen from the side."""
        ratio = self.surface.devicePixelRatioF()
        pixel = (round(position.x() * ratio),
                 round(self.view.getSize()[1] - 1 - position.y() * ratio))
        to_sketch = self.editing_transform().inverse()
        near, far = (to_sketch.multVec(p) for p in self.view.projectPointToLine(pixel))
        if abs(near.z - far.z) < 1e-9:
            return None
        point = near + (far - near) * (near.z / (near.z - far.z))
        return core.App.Vector(point.x, point.y, 0)

    def allows(self, subname):
        """(whether this can be linked to, why not)"""
        try:
            path, source, _ = self._source(subname)
            self._check(path, source)
        except core.InContextError as error:
            return False, str(error)
        return True, ""

    def _off(self, hit, position):
        return QtCore.QLineF(self.on_screen(spot(hit)), position).length()

    def _find(self, position):
        # With two picks, the next click is for placing the label.
        return self.look(position) if len(self.picked) < 2 else None

    def _aim(self, position):
        """What is hovered, if it is not a matter of the sketch alone."""
        return None if self._in_sketch() else self._find(position)

    def own_middle(self, position):
        """A hit for the middle of the sketch's own line under the mouse, or None."""
        number = core.edge_number(self._in_sketch())
        line = core.sketch_line(self.sketch, number)
        if line is None:
            return None
        to_view = self.editing_transform()
        start, end = (to_view.multVec(p) for p in (line.StartPoint, line.EndPoint))
        middle = (start + end) * 0.5
        hit = {"SubName": self.own_path + self._in_sketch(), "Component": "Edge", "own": number,
               "point": "middle", "x": middle.x, "y": middle.y, "z": middle.z}
        reach = min(marks.MIDDLE,
                    QtCore.QLineF(self.on_screen(start), self.on_screen(end)).length() / 6)
        return hit if self._off(hit, position) <= reach else None

    def on_screen(self, point):
        x, y = self.view.getPointOnViewport(point)
        ratio = self.surface.devicePixelRatioF()
        return QtCore.QPointF(x / ratio, (self.view.getSize()[1] - 1 - y) / ratio)

    def editing_transform(self):
        """From the sketch to the assembly."""
        return Gui.getDocument(self.asm.Document.Name).EditingTransform

    def _hover(self, position):
        self.check()
        if not self.running or self.busy:
            return
        hit = self._aim(position)
        now = (hit["SubName"], hit.get("point")) if hit else None
        if now != self.hovered:
            if self.hovered and not self._in_sketch():
                Gui.Selection.clearPreselection()
            self.hovered = now
            self.allowed, text = self._describe(hit) if hit else (False, self.hint)
            say(text)
        shown = hit if hit and self.allowed else None
        self.marks.update(position, shown)
        if shown and hit.get("own") is None:  # the sketch lights up its own lines
            # The last number says it comes from the tree. The tool would refuse
            # another part's edge under the mouse.
            Gui.Selection.setPreselection(
                self.asm, hit["SubName"], hit["x"], hit["y"], hit["z"], 1)

    def _describe(self, hit):
        """(whether a click would take it, what to say)"""
        if hit.get("own") is not None:
            return True, f"{self.verb} the middle of this line"
        try:
            path, source, element = self._source(hit["SubName"])
            self._check(path, source)
        except core.InContextError as error:
            return False, str(error)
        if hit.get("point") == "line":
            return True, f"Collinear with {core.name_of(source)}, {element}"
        where = SPOTS.get(hit.get("point"), "")
        return True, f"{self.verb} {where}{core.name_of(source)}, {element}"

    def _press(self, event):
        self.check()
        if not self.running:
            return False
        element = self._in_sketch()
        if element:
            self.picked ^= {element}  # a second click takes it back
            return False
        hit = self._find(event.position())
        if hit:
            # Let this event finish before changing the document.
            QtCore.QTimer.singleShot(0, lambda: self.running and self.pick(hit))
            return True
        self.picked.clear()  # empty space: the tool places the label
        return False

    # --- handing a click on

    def click_linked(self, hit, position, modifiers):
        """Link to what was hit, and have FreeCAD see the click there."""
        try:
            if not self.running:
                return
            try:
                position = self._snapped(hit)
            except core.InContextError as error:
                say(str(error))  # the click still counts, without a link
            self.replay(position, modifiers)
        finally:
            self.busy, self.hovered = False, None
        self.clicked(hit)

    def clicked(self, hit):
        """After a click was handed on."""

    def replay(self, position, modifiers):
        self.busy = "replay"
        Gui.Selection.clearPreselection()
        self.send(QtCore.QEvent.MouseMove, position, modifiers)  # the tool sees the guide
        self.send(QtCore.QEvent.MouseButtonPress, position, modifiers)
        if self.released is not None:
            self.send(QtCore.QEvent.MouseButtonRelease, position, self.released)

    def _snapped(self, hit):
        """Link to what was hit. Returns where that is on the screen. In a tilted view
        that is not where the edge is, because the guide lies in the sketch."""
        to_view = self.editing_transform()
        point = to_view.inverse().multVec(spot(hit))
        point.z = 0
        if settings.linking() or not self._source(hit["SubName"])[0]:
            geometry = core.external_geometry(self.sketch, *self.link(hit["SubName"]))
            if hit.get("point") == "center" and hasattr(geometry, "Center"):
                point = geometry.Center
            elif geometry.TypeId == "Part::GeomPoint":
                point = core.App.Vector(geometry.X, geometry.Y, 0)
            elif hit.get("point") == "middle":
                point = (geometry.StartPoint + geometry.EndPoint) * 0.5
            else:
                point = geometry.value(geometry.parameter(point))
        return self.on_screen(to_view.multVec(point))

    def send(self, kind, position, modifiers):
        left, none = QtCore.Qt.LeftButton, QtCore.Qt.NoButton
        moving, up = kind == QtCore.QEvent.MouseMove, kind == QtCore.QEvent.MouseButtonRelease
        QtWidgets.QApplication.sendEvent(self.surface, QtGui.QMouseEvent(
            kind, position, QtCore.QPointF(self.surface.mapToGlobal(position)),
            none if moving else left, none if moving or up else left, modifiers))

    # --- linking

    def _check(self, path, source):
        """Raise if the edited part cannot be linked to this source."""
        if path:
            core.check_loop(core.body_of(self.sketch), source)
            if not settings.linking():
                raise core.InContextError(
                    "No External References is on. Turn it off to link to other parts.")

    def _source(self, subname):
        """(path, object, element). The path is empty for the edited part."""
        if not subname.startswith(self.asm_path):
            found = core.split_pick(self.asm, subname)
            if not found:
                raise core.InContextError("Pick an edge or a point of a part.")
            return found
        owner, _, element = subname.rpartition(".")
        feature = core.resolve(self.asm, owner + ".")
        if core.is_body(feature):
            feature = feature.Tip
        if feature is None or self.sketch in feature.OutListRecursive:
            raise core.InContextError(
                "This edge is made from the sketch you are editing, so the sketch cannot use it.")
        return "", feature, element

    def link(self, subname):
        """Add a guide for an edge or point. Returns the (object, element) it follows."""
        doc = self.sketch.Document
        body = core.body_of(self.sketch)
        path, source, element = self._source(subname)
        self._check(path, source)
        # Some tools, like polylines, open an undo step when they start. Then
        # this belongs to it. A step of its own would close theirs.
        count, booked = doc.UndoCount, doc.getBookedTransactionID()
        step = contextlib.nullcontext() if booked else core.transaction(self.step, doc)
        with step:
            if path:
                known = core.references(body)
                source = core.add_reference(self.asm, body, self.asm_path, source, path)
                element = core.match_element(source, element)
                if source not in known:
                    self.links.append(source)
            added = core.add_external(self.sketch, source, element)
            if core.looks_like_a_point(self.sketch, source, element):
                # An edge seen end-on. The Dimension tool would crash FreeCAD with it.
                if added:
                    core.remove_external(self.sketch, source, element)
                element = core.end_of(source, element)
                added = core.add_external(self.sketch, source, element)
            if added:
                self.guides.append((source, element))
                doc.recompute()
        self.steps += not booked and doc.UndoCount > count
        self.linked = source, element
        return source, element

    def pick(self, hit):
        subname, center = hit["SubName"], hit.get("point") == "center"
        doc = self.sketch.Document
        try:
            path, source, _ = self._source(subname)
            self._check(path, source)
        except core.InContextError as error:
            explain(error)
            return
        # Drops the tool's unfinished preview, which would end up in our undo
        # step. The tool makes a new one with every pick.
        doc.abortTransaction()
        try:
            source, element = self.link(subname)
        except core.InContextError as error:
            self.picked.clear()  # the tool starts over without its preview
            explain(error)
            return
        name = core.external_center(self.sketch, source, element) if center else None
        if name:
            self.picked.add(name)
            self._click_on(name, hit)
            return
        self.picked.add(core.external_name(self.sketch, source, element) or subname)
        Gui.Selection.addSelection(doc.Name, source.Name, element)

    def _click_on(self, name, hit):
        """Click a point of the sketch. Without moving the mouse there, which the tool
        does not survive after its preview was dropped."""
        self.busy = "replay"
        try:
            Gui.Selection.setPreselection(
                self.asm, self.own_path + name, hit["x"], hit["y"], hit["z"])
            position = self.on_screen(spot(hit))
            for kind in (QtCore.QEvent.MouseButtonPress, QtCore.QEvent.MouseButtonRelease):
                self.send(kind, position, QtCore.Qt.NoModifier)
        finally:
            self.busy = False


def spot(hit):
    return core.App.Vector(hit["x"], hit["y"], hit["z"])


def remove_unused(sketch, guides, links):
    """Take out guides that no dimension ended up using, and their links."""
    # Undo can have taken some away already.
    links = [ref for ref in links if core.exists(ref)]
    unused = [g for g in guides if core.exists(g[0]) and core.is_unused_external(sketch, *g)]

    if not unused and not any(map(core.is_idle, links)):
        return
    doc = sketch.Document
    with core.transaction("Remove unused links", doc):
        for source, element in unused:
            core.remove_external(sketch, source, element)
        for ref in filter(core.is_idle, links):
            doc.removeObject(ref.Name)
        doc.recompute()


# --- starting --------------------------------------------------------------

explain = _stop_others = None
_hooked = []  # keeps the actions alive


def say(text):
    Gui.getMainWindow().statusBar().showMessage(text.replace("\n", " "), 8000)


def is_tool_cursor(cursor):
    return cursor.shape() == QtCore.Qt.BitmapCursor and not cursor.pixmap().isNull()


def _begin():
    """Called right after the tool was started, by whatever button or key."""
    global active
    if active and active.tool_runs():
        return
    if active:
        active.stop()
    asm, path, sketch = session.edited_sketch() or (None, "", None)
    if asm is None or core.body_of(sketch) is None or core.is_layout(sketch):
        return  # not opened from an assembly; the tool works as always
    _stop_others()
    from . import selecting
    helper = Helper(asm, path, sketch)
    if is_tool_cursor(helper.cursor):
        active = helper
        active.picked = selecting.just_selected()
        active.start()
        say(HINT)
    else:
        helper.marks.close()


def begin_soon(*_):
    QtCore.QTimer.singleShot(0, _begin)


def stop():
    if active:
        active.stop()


def hook():
    """Notice when FreeCAD's own Dimension button, menu or shortcut is used."""
    command = Gui.Command.get(TOOL)
    actions = list((command.getAction() if command else None) or ())
    # The toolbar button is a group of tools and has an action of its own.
    for bar in Gui.getMainWindow().findChildren(QtWidgets.QToolBar):
        actions += [action for action in bar.actions() if action.objectName() == GROUP]
    for action in actions:
        if action not in _hooked:
            action.triggered.connect(begin_soon)
            _hooked.append(action)


class _GuiObserver:
    def slotInEdit(self, _):
        QtCore.QTimer.singleShot(0, hook)

    def slotResetEdit(self, _):
        if active:
            QtCore.QTimer.singleShot(0, stop)


_observer = _GuiObserver()


def install(explain_with, stop_others):
    global explain, _stop_others
    explain, _stop_others = explain_with, stop_others
    Gui.addDocumentObserver(_observer)
