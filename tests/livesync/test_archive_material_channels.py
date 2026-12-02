from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from zipfile import ZipFile
import json

import test_recovery_start
from ingetrazo_d5_livesync.material_channels import BASE, all_maps_use_triplanar, periodic_opacity_uv, plan_channels
from ingetrazo_d5_livesync.material_recovery import MaterialRecovery, read_appearance


class ArchiveChannelsTests(TestCase):
    def test_detects_cloth_and_sends_template_before_converter_fields(self):
        with TemporaryDirectory() as temp:
            path = Path(temp)
            source = path / "cloth.d5a"
            params = {
                "Diffuse (Color)": "(R=1,G=1,B=1,A=1)",
                "OpacityMap": "maps/opacity.jpg",
                "MetallicMap": "maps/metal.jpg",
                "Lattice": "X=1 Y=0 Z=0",
                "Fall Off": "X=2",
                "Opacity Intensity": "X=1",
                "Local_UV_T": "X=0",
                "Blend_T": "X=.64",
                "Brightness_Tex": "X=-0.24",
                "Emissive Color": "(R=1,G=1,B=1,A=1)",
                "EmissiveSwitcher": "X=0",
            }
            definitions = [
                {"materialData": {"id": str(i), "keyForFurniture": name,
                                  "uePath": f"{BASE}/{template}/m.m",
                                  "matInfo": json.dumps([{"name": k, "value": v}
                                                         for k, v in params.items()])}}
                for i, (name, template) in enumerate([("cloth", "Base_12"), ("unknown", "Base_13")])
            ]
            detail = {"styleDatas": [{"bActive": True, "elements": definitions}]}
            with ZipFile(source, "w") as archive:
                archive.writestr("1.d5mesh", b"fixture")
                archive.writestr("info.json", json.dumps({"detailInfo": json.dumps(detail)}))
                for name in ("OpacityMap", "MetallicMap"):
                    archive.writestr("textures/" + params[name], b"\xff\xd8\xfftest")
            plans, issues = {}, {}
            materials, _ = read_appearance(source, path, generic=True, unavailable=set(),
                                           appearance_issues=issues, channel_plans=plans)
            self.assertEqual(set(materials), {"cloth"})
            self.assertIn("unknown", issues)
            cloth = plans["cloth"]
            self.assertEqual(cloth.template, "MT_CLOTH")
            self.assertEqual(cloth.properties["Local_UV_T"], 0)
            self.assertFalse(cloth.pending)

            calls = []
            sdk = SimpleNamespace(
                D5MaterialType=SimpleNamespace(MT_CUSTOM=1, MT_CLOTH=5),
                D5SetMaterialType=lambda *args: calls.append(("type", *args)),
                D5SetMaterialStringProperty=lambda *args: calls.append(("string", *args)),
                D5SetMaterialFloatProperty=lambda *args: calls.append(("float", *args)),
            )

            def original_material(material_id, display_name, props):
                sdk.D5SetMaterialType("session", material_id, sdk.D5MaterialType.MT_CUSTOM)
                sdk.D5SetMaterialStringProperty("session", material_id, "name", display_name)

            adapter = SimpleNamespace(sdk=sdk, converter=SimpleNamespace(
                active_session="session", material=original_material))
            recovery = MaterialRecovery.__new__(MaterialRecovery)
            recovery.generic, recovery.public = True, False
            recovery.public_material_exports = {"internal": params}
            recovery.exported_recovery_names = {"internal": "cloth"}
            recovery.native_templates = {"internal": cloth.template}
            recovery.native_properties = {"internal": cloth.properties}
            with recovery.d5_send(adapter, initial=False):
                adapter.converter.material("id", "internal", {})
                adapter.converter.material("other-id", "unrelated", {})
            self.assertEqual(recovery.export_rejections, {})
            self.assertEqual(calls[0:2], [("type", "session", "id", 5),
                                          ("string", "session", "id", "name", "cloth")])
            self.assertIn(("type", "session", "other-id", 1), calls)
            self.assertIn(("float", "session", "id", "Fall Off", 2), calls)
            self.assertIn(("string", "session", "id", "MetallicMap",
                           cloth.properties["MetallicMap"]), calls)
            self.assertIn(("string", "session", "id", "Emissive Color", "#FFFFFF"), calls)

    def test_plans_transparent_coats_and_explicit_emission(self):
        glass = plan_channels({"GlassThickness": "X=0.5", "Refraction": "X=1.52",
                               "ThinGlassEnable": "X=1", "Opacity ": "X=0.3"},
                              {}, f"{BASE}/Base_2/m.m")
        self.assertEqual(glass.template, "MT_OPACITY")
        self.assertEqual(glass.properties["GlassThickness"], .5)
        self.assertEqual(glass.properties["ThinGlassEnable"], 1)
        paint = plan_channels({"Clear Coat": "X=1", "Clear Coat Roughness": "X=0.2",
                               "EmissiveSwitcher": "X=1", "EmissiveTemperature": "X=5200",
                               "Light": "X=6.98", "ChamferRadius": "bad",
                               "Future Map": "textures/foo.dds"}, {}, f"{BASE}/Base_11/m.m")
        self.assertEqual(paint.template, "MT_CAR_PAINT")
        self.assertEqual(paint.properties["EmissiveTemperature"], 5200)
        self.assertEqual(paint.properties["Light"], 6.98)
        self.assertEqual(paint.properties["Clear Coat Roughness"], .2)
        self.assertEqual(paint.invalid, ["ChamferRadius"])
        self.assertEqual(paint.pending, ["Future Map"])


    def test_projection_applies_to_every_active_channel(self):
        controls = {"UV_Repair": "X=1", "Local_UV_T": "X=1", "UV_Repair_T": "X=1"}
        maps = {"Diffuse Map": True, "OpacityMap": True}
        self.assertTrue(all_maps_use_triplanar(controls, maps, "MT_CLOTH"))
        controls["UV_Repair_T"] = "X=0"
        self.assertFalse(all_maps_use_triplanar(controls, maps, "MT_CLOTH"))
        controls["Local_UV_T"] = "X=0"
        self.assertTrue(all_maps_use_triplanar(controls, maps, "MT_CLOTH"))
        self.assertFalse(all_maps_use_triplanar(controls, maps, "MT_OPACITY"))

    def test_only_a_uniform_full_tile_shift_is_equivalent(self):
        import numpy as np
        from ingetrazo_d5_livesync.surface_coverage import SurfaceIndex

        controls = {"Local_UV_T": "X=1", "Utiling_T": "X=5", "Vtiling_T": "X=5"}
        periods = periodic_opacity_uv(controls, {"OpacityMap": True}, "MT_CLOTH")
        self.assertEqual(periods, (.2, .2))
        self.assertIsNone(periodic_opacity_uv(controls, {"OpacityMap": True, "Diffuse Map": True},
                                             "MT_CLOTH"))
        tri = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]])
        uv = tri[:, :2]
        index = SurfaceIndex(np.array([tri, tri]), np.array([1, 1]),
                             np.array([uv, uv + [.2, -.4]]))
        index.uv_periods = {1: periods}
        candidates = next(index.candidate_batches(tri[None]))
        self.assertIsNone(index.resolve(tri, candidates, textured={1})[2])
        self.assertFalse(index.same_uv(1, uv, uv + [[0, 0], [.2, 0], [.2, 0]]))
        self.assertFalse(index.same_uv(1, uv, uv + [.1, .2]))
