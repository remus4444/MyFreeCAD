# SPDX-License-Identifier: GPL-3.0-or-later
"""Four parts driven by one sketch in the assembly."""

import os
import shutil
import tempfile
import unittest

import FreeCAD as App

import fourbar
from freecad_incontext import core

CHANGES = (("Ground", 115), ("Crank", 30), ("Coupler", 105), ("Rocker", 82),
           ("Angle", 85), ("Pin", 6))


def convert(asm, body, name):
    """What two clicks on the pin circles do."""
    for pivot in fourbar.BARS[name][0]:
        with core.transaction("Convert", body.Document):
            path, source, element = core.split_pick(
                asm, f"Driving.Edge{5 + 'ABCD'.index(pivot)}")
            ref = core.add_reference(asm, body, name + "Link.", source, path)
            core.add_to_sketch(fourbar.profile(body), ref, element, defining=True)


def rebuild(asm):
    for _ in range(2):
        for doc in App.listDocuments().values():
            doc.recompute()
    return asm.solve()


class OneFile(unittest.TestCase):
    split = False

    def setUp(self):
        self.folder = os.path.realpath(tempfile.mkdtemp(prefix="incontext_"))
        self.asm, self.bodies = fourbar.start(self.folder if self.split else None)
        for name, body in self.bodies.items():
            convert(self.asm, body, name)
            body.Document.recompute()
            fourbar.finish(body)
        self.solved = fourbar.join(self.asm, self.bodies)

    def tearDown(self):
        for name in list(App.listDocuments()):
            App.closeDocument(name)
        shutil.rmtree(self.folder)

    def check(self, now, fit=1e-4):
        size, gap = fourbar.measure(self.asm, self.bodies)
        for name in fourbar.BARS:
            self.assertAlmostEqual(size[name], now[name], 5, name)
            self.assertAlmostEqual(size[name + " hole"], now["Pin"], 5, name)
        self.assertLess(gap, fit)
        for doc in App.listDocuments().values():
            self.assertEqual([o.Name for o in doc.Objects if not o.isValid()], [])

    def test_each_dimension_alone(self):
        self.assertEqual(self.solved, 0)
        for doc in App.listDocuments().values():
            doc.recompute(None, True, True)  # raises on a dependency cycle
        self.check(fourbar.START)
        for name, value in CHANGES:
            with self.subTest(name):
                fourbar.set_dimension(self.asm, name, value)
                self.assertEqual(rebuild(self.asm), 0)
                self.check({**fourbar.START, name: value})
                fourbar.set_dimension(self.asm, name, fourbar.START[name])
                self.assertEqual(rebuild(self.asm), 0)
                self.check(fourbar.START)

    def test_update_position_in_other_poses(self):
        for turn in (80, 120, 200):  # the solver has to find the pose itself
            with self.subTest(turn):
                self.asm.Document.CrankLink.Placement = App.Placement(
                    App.Vector(), App.Rotation(App.Vector(0, 0, 1), turn))
                self.asm.solve()
                self.asm.Document.recompute()
                # Finding the pose itself, FreeCAD stops a little early.
                _, left_by_solver = fourbar.measure(self.asm, self.bodies)
                self.assertLess(left_by_solver, 2e-3)
                for body in self.bodies.values():
                    for ref in core.references(body):
                        core.update_position(ref)
                self.assertEqual(rebuild(self.asm), 0)
                self.check(fourbar.START, max(left_by_solver, 1e-4) + 1e-9)


class SeparateFiles(OneFile):
    split = True
