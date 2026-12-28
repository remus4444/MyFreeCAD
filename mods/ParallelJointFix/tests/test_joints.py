# SPDX-License-Identifier: GPL-3.0-or-later
"""Joint fixes without the GUI."""
import itertools
import random
import unittest

import FreeCAD as App
import JointObject as JO
import mate_check
import parallel_fix
import solve_guard
import UtilsAssembly as U
from scene import R, V, Z, Scene

parallel_fix.install()
solve_guard.install()


KINDS = ("Revolute", "Fixed", "Distance", "Perpendicular", "Angle", "Ball", "Slider")


class Joints(unittest.TestCase):
    def setUp(self):
        self.s = Scene()

    def tearDown(self):
        self.s.close()

    def assertMet(self, but=()):
        violated, unknown = mate_check.review(self.s.asm)
        self.assertEqual([j.Name for j in violated], [j.Name for j in but])
        self.assertEqual(unknown, [])

    def assertOriginStill(self):
        self.assertFalse(solve_guard.origin_moved(self.s.asm))

    def test_any_start_angle(self):
        for axis in ((1, 0, 0), (0, 1, 0), (1, 2, 3)):
            for angle in (0, 30, 89, 90, 91, 150, 180, 270):
                for base, letter in itertools.product(((15, -10, 5), (30, 20, 10)), "PD"):
                    with self.subTest(axis=axis, angle=angle, base=base, mate=letter):
                        self.s.place(axis, angle, base)
                        self.s.mate(letter)
                        self.s.solve()
                        self.assertLess(self.s.tilt(), 1e-3)
                        self.assertOriginStill()
                        if letter == "D":
                            self.assertAlmostEqual(self.s.height(), 40, 3)

    def test_any_order(self):
        for angle in (30, 90, 270):
            for order in itertools.permutations("PDC"):
                with self.subTest(angle=angle, order=order):
                    self.s.place(angle=angle)
                    for letter in order:
                        self.s.mate(letter)
                    self.s.solve()
                    self.assertMet()
                    self.assertAlmostEqual(self.s.height(), 40, 3)
                    base = self.s.part.Placement.Base
                    self.assertLess(abs(base.x) + abs(base.y), 1e-3)

    def test_keeps_the_side_it_faces(self):
        for angle, up in ((80, True), (100, False)):
            self.s.place(angle=angle)
            self.s.mate("P")
            self.s.solve()
            self.assertEqual(self.s.part.Placement.Rotation.multVec(Z).z > 0, up)

    def test_changing_the_type(self):
        for first in ("Perpendicular", "Angle", "Ball", "Fixed", "Cylindrical"):
            for then in ("Parallel", "Distance"):
                with self.subTest(first=first, then=then):
                    self.s.place(angle=90)
                    joint = self.s.add("Perpendicular", self.s.plane, self.s.top)
                    joint.JointType = first
                    joint.JointType = then
                    self.s.solve()
                    self.assertMet()

    def test_repair_frees_a_stuck_joint(self):
        self.s.place()
        self.s.mate("P")
        self.s.part.Placement = App.Placement(V(15, -10, 5), R(V(1, 0, 0), 90))
        self.s.solve()
        if self.s.tilt() < 1:
            self.skipTest("FreeCAD no longer gets stuck")
        self.assertEqual(len(parallel_fix.repair(self.s.asm)), 1)
        self.assertMet()
        self.assertEqual(parallel_fix.repair(self.s.asm), [])

    def test_conflict_is_found_and_changes_nothing(self):
        self.s.place()
        self.s.mate("D")
        self.s.solve()
        before = self.s.part.Placement
        other = self.s.add("Distance", self.s.plane, self.s.top, 55)
        self.s.solve()
        self.assertMet(but=[other])
        self.assertTrue(before.isSame(self.s.part.Placement, 1e-6))

    def test_conflicting_parallel_does_not_turn_a_held_part(self):
        self.s.place(angle=90)
        self.s.add("Cylindrical", self.s.x_axis, self.s.bore)
        self.s.solve()
        before = self.s.part.Placement
        parallel = self.s.mate("P")
        self.s.solve()
        self.assertMet(but=[parallel])
        self.assertTrue(before.isSame(self.s.part.Placement, 1e-6))

    def test_random_conflicts_do_no_damage(self):
        dice = random.Random(4)
        for number in range(60):
            kind = dice.choice(KINDS)
            with self.subTest(number=number, kind=kind):
                self.s.place((dice.random(), dice.random(), 1), dice.uniform(0, 360))
                for letter in "PDC":
                    self.s.mate(letter)
                self.s.solve()
                on_axis = kind in ("Revolute", "Fixed", "Ball", "Slider")
                refs = [self.s.axis, self.s.bore] if on_axis else [self.s.plane, self.s.top]
                if dice.random() < 0.5:
                    refs.reverse()
                culprit = self.s.add(kind, *refs)
                for _ in range(3):
                    turn = R(Z, dice.uniform(-90, 90))
                    culprit.Offset2 = App.Placement(V(0, 0, dice.uniform(-80, 80)), turn)
                    if kind == "Distance":
                        culprit.Distance = dice.uniform(-90, 90)
                    if kind == "Angle":
                        culprit.Angle = dice.uniform(5, 85)
                    self.s.solve()
                self.assertOriginStill()
                bad = [j.Name for j in mate_check.review(self.s.asm)[0]]
                self.assertIn(bad, ([], [culprit.Name]))
                self.s.doc.removeObject(culprit.Name)
                self.s.solve()
                self.assertMet()
                self.assertAlmostEqual(self.s.height(), 40, 3)

    def test_rotated_origin_is_put_back(self):
        self.s.place()
        for letter in "DC":
            self.s.mate(letter)
        self.s.solve()
        tip = App.Placement(V(), R(V(1, 1, 0), 30))
        self.s.origin.Placement = tip
        self.s.part.Placement = tip * self.s.part.Placement
        self.s.solve()
        self.assertOriginStill()
        self.assertMet()
        self.assertAlmostEqual(self.s.height(), 40, 3)

    def test_grounded_part_never_moves(self):
        self.s.place(angle=90)
        ground = self.s.joints.newObject("App::FeaturePython", "GroundedJoint")
        JO.GroundedJoint(ground, self.s.part)
        self.s.doc.recompute()
        before = self.s.part.Placement
        self.s.mate("P")
        self.s.solve()
        self.s.doc.removeObject(ground.Name)
        self.assertTrue(before.isSame(self.s.part.Placement, 1e-9))

    def test_clearing_the_picks_puts_the_part_back(self):
        self.s.place(angle=90)
        before = self.s.part.Placement
        joint = self.s.mate("P")
        self.assertFalse(before.isSame(self.s.part.Placement, 1e-6))
        joint.Proxy.setJointConnectors(joint, [])
        self.assertTrue(before.isSame(self.s.part.Placement, 1e-6))

    def test_refuses_an_unknown_freecad(self):
        kept = U.getMovingPart
        del U.getMovingPart
        try:
            with self.assertRaises(RuntimeError):
                parallel_fix._check_compatible()
        finally:
            U.getMovingPart = kept


if __name__ == "__main__":
    unittest.main()
