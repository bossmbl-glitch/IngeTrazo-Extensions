# SPDX-License-Identifier: GPL-3.0-or-later
"""D5A field names observed in source exports and sent through the Blender SDK."""

from dataclasses import dataclass
from math import isfinite
from pathlib import PurePosixPath
import re

# The archive uses renderer asset paths, while the SDK accepts an enum.
# These families are identified by the shipped exports and corroborating
# material fields. The literal D5A suffixes are not SDK enum values.
BASE = "/Game/MatLib2/Base/Base"
TEMPLATES = {
    f"{BASE}/Base_2/m.m": ("MT_OPACITY", {"Refraction", "GlassThickness"}),
    f"{BASE}/Base_6/m.m": ("MT_BUMP", {"Height Ratio"}),
    f"{BASE}/Base_9/m.m": ("MT_CUSTOM", set()),
    f"{BASE}/Base_11/m.m": ("MT_CAR_PAINT", {"Clear Coat", "Clear Coat Roughness"}),
    f"{BASE}/Base_12/m.m": ("MT_CLOTH", {"Fall Off"}),
    f"{BASE}/Base_13/m.m": ("MT_UV", set()),
}

MAP_CHANNELS = {
    "Diffuse Map": ("_D", "DiffuseMap_GammaMode"),
    "Normal Map One": ("_N", "NormalMap_GammaMode"),
    "Roughness Map": ("_R", "RoughnessMap_GammaMode"),
    "SpecularMap": ("_S", "SpecularMap_GammaMode"),
    "MetallicMap": ("_M", "MetallicMap_GammaMode"),
    "AOMap": ("_A", "AOMap_GammaMode"),
    "OpacityMap": ("_T", "OpacityMap_GammaMode"),
    "Height Map": ("_H", "HeightMap_GammaMode"),
}
DIRECT_MAP_FIELDS = {
    "SpecularMap": "高光", "MetallicMap": "金屬度", "AOMap": "環境遮蔽",
    "OpacityMap": "不透明度", "Height Map": "高度",
}
UV_FIELDS = {"Utiling", "Vtiling", "Xmove", "Ymove", "UVAngle", "UV_Repair",
             "Local_UV", "IsInverted", "Blend"}
COMMON_FIELDS = {
    "Normal Map (opacity)", "Specular", "Roughness Map (opacity)", "Metallic", "AoIntensity",
    "DiffuseColorStrength", "Saturation_Tex", "Brightness_Tex", "Contrast_Tex", "HueShift_Tex",
    "EnableCaustics", "NewAOBlend", "LimitColorEnable",
    "MaintainUV", "Use_HexTiling", "InVisable", "ChamferEnbale", "ChamferRadius",
    "EmissiveSwitcher", "Light", "EmissiveTempEnable", "EmissiveTemperature", "CastShadow",
}
TEMPLATE_FIELDS = {
    "MT_OPACITY": {"Opacity ", "Refraction", "GlassThickness", "ThinGlassEnable",
                   "EnableCaustics", "CaculateDiffuse"},
    "MT_BUMP": {"Height Ratio", "Opacity Intensity"},
    "MT_CAR_PAINT": {"Clear Coat", "Clear Coat Roughness"},
    "MT_CLOTH": {"Lattice", "Opacity Intensity", "Fall Off"},
    "MT_UV": {"Opacity Intensity"},
}
DEFAULT_TEXTURES = {"m2/white_texture.jpg", "m2/normal.jpg"}
BASE_TEXTURES = {"Diffuse Map", "Normal Map One", "Roughness Map"}
RGB_FIELDS = {"Diffuse (Color)", "Emissive Color"}
METADATA_FIELDS = {"PersistentID"}
INACTIVE_DEFAULTS = {"UDIMBreak": 0}
MAP_GAMMA_FIELDS = {gamma for _, gamma in MAP_CHANNELS.values()} | {
    "EmissiveMap_GammaMode", "SubsurfaceMap_GammaMode", "ThicknessMap_GammaMode"
}
UV_SUFFIXES = ("", "_D", "_N", "_R", "_M", "_S", "_A", "_T", "_H", "_EM")
INACTIVE_MAP_CONTROLS = MAP_GAMMA_FIELDS | {key + suffix for key in UV_FIELDS for suffix in UV_SUFFIXES}
_NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?"
_SCALAR = re.compile(rf"X=({_NUMBER})(?:\s+Y=({_NUMBER})\s+Z=({_NUMBER}))?")
_RGBA = re.compile(rf"\(\s*R=({_NUMBER}),\s*G=({_NUMBER}),\s*B=({_NUMBER})(?:,\s*A=({_NUMBER}))?\s*\)")


@dataclass
class MaterialChannels:
    template: str | None
    properties: dict
    pending: list
    invalid: list


def scalar(text):
    if not isinstance(text, str) or not (match := _SCALAR.fullmatch(text.strip())):
        return None
    value = float(match[1])
    return value if isfinite(value) else None


def color_hex(text):
    """SDK color string, converting D5A linear RGB into sRGB hex."""
    if not isinstance(text, str) or not (match := _RGBA.fullmatch(text.strip())):
        return None
    rgb = [float(match[i]) for i in (1, 2, 3)]
    if any(not 0 <= value <= 1 for value in rgb):
        return None
    rgb = [12.92 * v if v <= .0031308 else 1.055 * v ** (1 / 2.4) - .055 for v in rgb]
    return "#" + "".join(f"{round(255 * v):02X}" for v in rgb)


def png_has_alpha(path):
    # Validated by Blender before sending. This detects an alpha channel
    # in the same PNG format the official converter uses for MT_UV.
    if path is None or path.suffix.lower() != ".png":
        return False
    with path.open("rb") as stream:
        ihdr = stream.read(26)
    return (len(ihdr) == 26 and ihdr.startswith(b"\x89PNG\r\n\x1a\n")
            and ihdr[12:16] == b"IHDR" and ihdr[25] in (4, 6))


def plan_channels(params, textures, archive_template=None):
    """Build a strict SDK payload and name fields that require a mapping."""
    properties = {}
    invalid = []
    pending = []
    template = None
    known = TEMPLATES.get(archive_template)
    if known and known[1] <= params.keys() and (
            known[0] != "MT_UV" or png_has_alpha(textures.get("Diffuse Map"))):
        template = known[0]
    elif archive_template:
        pending.append(f"材質範本 {archive_template}")

    suffixes = {MAP_CHANNELS[key][0] for key in textures if key in MAP_CHANNELS}
    if template in ("MT_CLOTH", "MT_UV"):
        suffixes.add("_T")
    controls = COMMON_FIELDS | TEMPLATE_FIELDS.get(template, set())
    if "OpacityMap" in textures or "Diffuse Map" in textures:
        controls.add("Opacity Intensity")
    if textures or template == "MT_CLOTH":
        controls.update(key + tail for key in UV_FIELDS for tail in ("", *suffixes))
    controls.update(MAP_CHANNELS[key][1] for key in textures if key in MAP_CHANNELS)
    if template == "MT_CLOTH":
        controls.add("OpacityMap_GammaMode")
    if "Height Map" in textures:
        controls.add("Height Ratio")
    for field, original in params.items():
        if field in RGB_FIELDS:
            value = color_hex(original)
            if value is None:
                invalid.append(field)
            else:
                properties[field] = value
                match = _RGBA.fullmatch(original.strip())
                if match[4] is not None and float(match[4]) != 1:
                    pending.append(field + " Alpha")
        elif field in controls:
            value = scalar(original)
            if value is None:
                invalid.append(field)
            else:
                properties[field] = value
        elif field in DIRECT_MAP_FIELDS and field in textures:
            properties[field] = str(textures[field].resolve())
        elif field in BASE_TEXTURES or field in METADATA_FIELDS:
            continue
        elif original in ("", *DEFAULT_TEXTURES):
            continue
        elif field in MAP_CHANNELS:
            invalid.append(field)
        elif field in INACTIVE_MAP_CONTROLS and scalar(original) is not None:
            continue
        elif field in INACTIVE_DEFAULTS and scalar(original) == INACTIVE_DEFAULTS[field]:
            continue
        elif field == "ScatteringColor" and color_hex(original) == "#FFFFFF":
            continue
        elif isinstance(original, str) and (
            "map" in field.lower() and PurePosixPath(original).suffix.lower()
            in {".png", ".jpg", ".jpeg", ".bmp", ".tga", ".tif", ".tiff", ".exr", ".dds", ".mp4"}
        ):
            pending.append(field)
        elif scalar(original) is not None or _RGBA.fullmatch(str(original).strip()):
            # Preserve visibility into archive fields even when the SDK
            # contract is unknown. Do not silently submit arbitrary keys.
            pending.append(field)
    return MaterialChannels(template, properties, sorted(pending), sorted(invalid))


def all_maps_use_triplanar(params, textures, template):
    """A D5A UV seam is irrelevant only when every active map projects."""
    if template not in {"MT_CUSTOM", "MT_CLOTH", "MT_CAR_PAINT"} or not textures:
        return False
    if not set(textures) <= MAP_CHANNELS.keys():
        return False
    for name in textures:
        suffix = MAP_CHANNELS[name][0]
        local = scalar(params.get("Local_UV" + suffix, "X=0"))
        if local not in (0, 1):
            return False
        field = "UV_Repair" + (suffix if local else "")
        if scalar(params.get(field)) != 1:
            return False
    return True


def periodic_opacity_uv(params, textures, template):
    """Periods in mesh UV space for a cloth with just one repeating mask."""
    if template != "MT_CLOTH" or set(textures) != {"OpacityMap"}:
        return None
    if any(scalar(params.get(field, "X=0")) != 0
           for field in ("MaintainUV", "Use_HexTiling")):
        return None
    local = scalar(params.get("Local_UV_T", "X=0"))
    if local not in (0, 1):
        return None
    suffix = "_T" if local else ""
    if any(scalar(params.get(field + suffix, "X=0")) != 0
           for field in ("UVAngle", "UV_Repair")):
        return None
    scales = [scalar(params.get(field + suffix, "X=1")) for field in ("Utiling", "Vtiling")]
    if any(scale is None or scale <= 0 for scale in scales):
        return None
    return tuple(1 / scale for scale in scales)
