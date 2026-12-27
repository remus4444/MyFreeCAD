# SPDX-License-Identifier: GPL-3.0-or-later
"""Toolbar commands."""

import os

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

from . import core, create, dimension, picker, session, settings, snapping, upto
from .dimension import say

ICONS = os.path.join(os.path.dirname(__file__), "resources", "icons")
COMMANDS = [
    "InContext_Edit",
    "InContext_NewPart",
    "InContext_Layout",
    "InContext_Convert",
    "InContext_Dimension",
    "InContext_NoReferences",
    "InContext_UpdatePosition",
    "InContext_References",
    "InContext_Exit",
]


def icon(name):
    return os.path.join(ICONS, name + ".svg")


def explain(error):
    """Show a problem the user can do something about."""
    QtWidgets.QMessageBox.warning(Gui.getMainWindow(), "In-Context", str(error))


def recompute(*bodies):
    """Recompute the files of these bodies, then the assembly showing them."""
    names = [b.Document.Name for b in bodies]
    if session.current:
        names.append(session.current.asm_doc)
    for name in dict.fromkeys(names):
        App.getDocument(name).recompute()


class Command:
    text = tip = pixmap = ""

    def GetResources(self):
        return {"MenuText": self.text, "ToolTip": self.tip, "Pixmap": icon(self.pixmap)}

    def IsActive(self):
        return bool(App.listDocuments())

    def is_on(self):
        """Whether its button stays pressed. None for an ordinary button."""

    def Activated(self, *_):
        try:
            self.run()
        except core.InContextError as error:
            explain(error)


class Edit(Command):
    text = "Edit in Context"
    tip = (
        "Edit the selected part inside the assembly. Other parts fade but can still be picked. "
        "Press again to go back to the assembly."
    )
    pixmap = "edit"

    def is_on(self):
        return session.current is not None

    def run(self):
        found = session.selected_part()
        now = session.current
        if now and (not found or found[:2] == (now.asm, now.path)):
            Exit().run()
            return
        asm, path, sketch = session.edited_sketch() or (None, "", None)
        body = core.body_of(sketch) if asm else None
        # A sketch that is already open in this part can stay open.
        in_sketch = body is not None and (not found or found[:2] == (asm, path))
        if not in_sketch:
            if not found:
                raise core.InContextError("Select a Part Design part inside an assembly first.")
            asm, path, body = found
        Convert.stop()
        session.enter(asm, path, body, in_sketch)
        say(f"Editing {body.Label} in {asm.Label}")


class NewPart(Command):
    text = "New Part"
    tip = (
        "Make a new part inside the assembly. Pick a flat face or a plane for its first sketch, "
        "or click empty space for the assembly's origin."
    )
    pixmap = "newpart"

    def IsActive(self):
        return bool(App.listDocuments()) and session.edited_sketch() is None

    def is_on(self):
        return create.SpotPicker.active is not None

    def run(self):
        create.start_new_part()


class Layout(Command):
    text = "Layout Sketch"
    tip = (
        "Draw a sketch in the assembly itself that drives its parts. Convert its lines in each "
        "part; changing a dimension here then changes them all."
    )
    pixmap = "layout"
    IsActive = NewPart.IsActive

    def run(self):
        create.layout()


class Convert(Command):
    text = "Convert Entities"
    tip = (
        "With a sketch open, click edges, faces or points of other parts to add them to the "
        "sketch, linked. Hold Shift to add a guide that is not part of the profile. "
        "Esc to finish."
    )
    pixmap = "convert"
    hint = "Click geometry on other parts. Shift: guide only. Esc: finish."
    active = None

    def IsActive(self):
        return session.edited_sketch() is not None

    def is_on(self):
        return Convert.active is not None

    @classmethod
    def stop(cls):
        if cls.active:
            cls.active.stop()

    def run(self):
        if Convert.active:
            Convert.stop()
            return
        asm, path, sketch = session.edited_sketch()
        body = core.body_of(sketch)
        if create.is_layout(sketch):
            raise core.InContextError(
                "This sketch is in the assembly, for the parts to follow. It cannot follow a part "
                "itself. Convert its lines in the sketch of a part."
            )
        if asm is None or body is None:
            raise core.InContextError(
                "Open this sketch from the assembly: select the part there and press "
                "Edit in Context."
            )
        now = session.current
        if not now or (now.asm, now.path) != (asm, path):
            session.enter(asm, path, body, in_sketch=True)
        if Gui.Command.get("Sketcher_StopOperation"):
            Gui.runCommand("Sketcher_StopOperation")
        dimension.stop()
        snapping.stop()

        def pick(subname, guide):
            self.pick(asm, path, body, sketch, subname, guide)

        Convert.active = picker.Picker(asm, path, pick, self.stopped, self.hover)
        Convert.active.start()
        say(self.hint)

    @staticmethod
    def hover(asm, subname):
        """Say what a click would link. Lines of two parts can overlap."""
        try:
            found = core.split_pick(asm, subname) if subname else None
            if found and session.current:
                core.check_loop(session.current.body, found[1])
        except core.InContextError as error:
            say(str(error))
            return
        verb = "Link to" if settings.linking() else "Copy from"
        say(f"{verb} {core.name_of(found[1])}, {found[2]}" if found else Convert.hint)

    @staticmethod
    def stopped():
        Convert.active = None
        say("")

    @staticmethod
    def pick(asm, path, body, sketch, subname, guide):
        try:
            found = core.split_pick(asm, subname)
            if not found:
                return
            source_path, source, element = found
            if not settings.linking():
                added = core.copy_to_sketch(
                    sketch, asm, body, path, source, source_path, element, construction=guide)
                recompute(body)
                say(f"Copied from {core.name_of(source)}, not linked" if added
                    else "Already in this sketch")
                return
            with core.transaction("Convert Entities", body.Document):
                ref = core.add_reference(asm, body, path, source, source_path)
                added = core.add_to_sketch(sketch, ref, element, defining=not guide)
                recompute(body)
            say(f"Linked to {core.name_of(source)}" if added else "Already in this sketch")
        except core.InContextError as error:
            explain(error)


class Dimension(Command):
    text = "Smart Dimension"
    tip = (
        "FreeCAD's Dimension tool, for the whole assembly. Click your sketch, then an edge or "
        "point of any part, then empty space to place the dimension. Esc to finish."
    )
    pixmap = "dimension"

    def IsActive(self):
        return session.edited_sketch() is not None

    def run(self):
        Convert.stop()
        Gui.runCommand(dimension.TOOL)
        dimension.begin_soon()


class NoReferences(Command):
    text = "No External References"
    tip = (
        "While this is on, geometry of other parts is copied and snapped to, but not linked. "
        "It will not follow the other part."
    )
    pixmap = "norefs"

    def IsActive(self):
        return True

    def is_on(self):
        return not settings.linking()

    def run(self):
        settings.set_linking(not settings.linking())
        say("New geometry is linked to other parts" if settings.linking()
            else "New geometry is not linked to other parts")


class UpdatePosition(Command):
    text = "Update Position"
    tip = "Move the active part's references to where the other parts are now."
    pixmap = "update"

    def IsActive(self):
        return bool(bodies_in_scope())

    def run(self):
        update([ref for body in bodies_in_scope() for ref in core.references(body)])


def bodies_in_scope():
    """The part being edited, else the selected part, else every part with references."""
    if session.current:
        bodies = [session.current.body]
    else:
        found = session.selected_part()
        bodies = [found[2]] if found else [
            o for d in App.listDocuments().values() for o in d.findObjects("PartDesign::Body")
        ]
    return [b for b in bodies if core.references(b)]


def update(refs):
    """Update several references. Frozen and broken ones are left alone."""
    moved, problems, bodies = 0, [], []
    by_doc = {}
    for ref in refs:
        if core.state(ref) in (core.FROZEN, core.BROKEN):
            continue
        by_doc.setdefault(ref.Document, []).append(ref)
    for doc, group in by_doc.items():
        with core.transaction("Update Position", doc):
            for ref in group:
                try:
                    moved += core.update_position(ref)
                    core.reconnect(ref)
                    bodies.append(core.body_of(ref))
                except core.InContextError as error:
                    problems.append(str(error))
            doc.recompute()
    recompute(*bodies)
    if problems:
        raise core.InContextError("\n".join(dict.fromkeys(problems)))
    say(f"{moved} position{'' if moved == 1 else 's'} updated" if moved else "Already up to date")


class References(Command):
    text = "References"
    tip = "Show what the active part depends on."
    pixmap = "references"

    def run(self):
        from . import panel

        panel.toggle()


class Exit(Command):
    text = "Exit Context"
    tip = "Stop editing in context and restore the view."
    pixmap = "exit"

    def IsActive(self):
        return session.current is not None

    def run(self):
        Convert.stop()
        session.leave()
        say("")


class _SketchWatcher:
    """Stops picking when the sketch is closed some other way."""

    def slotResetEdit(self, _):
        if Convert.active:
            QtCore.QTimer.singleShot(0, Convert.stop)


_watcher = _SketchWatcher()


COMMAND_OBJECTS = {}


def install():
    classes = (Edit, NewPart, Layout, Convert, Dimension, NoReferences, UpdatePosition,
               References, Exit)
    for name, command in zip(COMMANDS, classes):
        COMMAND_OBJECTS[name] = command()
        Gui.addCommand(name, COMMAND_OBJECTS[name])
    Gui.addDocumentObserver(_watcher)
    create.install()
    dimension.install(lambda error: explain(error), lambda: (Convert.stop(), snapping.stop()))
    upto.install(lambda error: explain(error))
    snapping.install(lambda: (Convert.stop(), dimension.stop()))
