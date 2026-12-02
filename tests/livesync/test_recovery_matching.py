"""Spatial proof must survive triangulation and reject unclear material links."""
import unittest

import numpy as np
import test_recovery_start  # prepares plugin import path
from ingetrazo_d5_livesync.recovery_matching import (
    RecoveryMismatch, find_matches, planar_boundary, triangle_keys,
)


def keys(x):
    points=np.array([[[x,0,0],[x+1,0,0],[x,1,0]]])
    return triangle_keys(points)[0]


class RecoveryMatchingTests(unittest.TestCase):
    def test_75_single_material_per_surface(self):
        d5={f'D5 {i}':keys(2*i) for i in range(75)}
        host={f'模型 {i}':keys(2*i) for i in range(75)}
        self.assertEqual(find_matches(d5,host),{f'模型 {i}':f'D5 {i}' for i in range(75)})

    def test_matching_name_does_not_accept_a_moved_face(self):
        with self.assertRaises(RecoveryMismatch) as error:
            find_matches({'玻璃':keys(0)},{'玻璃':keys(1)})
        self.assertIn('玻璃',error.exception.issues)

    def test_ambiguous_alias_never_guessed(self):
        with self.assertRaises(RecoveryMismatch) as error:
            find_matches({'玻璃甲':keys(0),'玻璃乙':keys(0)},{'玻璃':keys(0)})
        self.assertIn('多個',error.exception.issues['玻璃'])

    def test_recovers_same_plane_with_another_diagonal(self):
        first=np.array([[[0.,0,0],[1,0,0],[1,1,0]],[[0,0,0],[1,1,0],[0,1,0]]])
        second=np.array([[[0.,0,0],[1,0,0],[0,1,0]],[[1,0,0],[1,1,0],[0,1,0]]])
        a=planar_boundary([first],0.0)
        b=planar_boundary([second],0.0)
        self.assertTrue(np.array_equal(a,b))
        self.assertEqual(find_matches({'A':a},{'A':b}),{'A':'A'})
        second[-1,-1,2]=.1
        with self.assertRaises(RecoveryMismatch):
            find_matches({'A':a},{'A':planar_boundary([second],0.0)})
