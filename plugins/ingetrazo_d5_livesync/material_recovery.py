# SPDX-License-Identifier: GPL-3.0-or-later
"""Project-scoped recovery from a compatible D5 appearance export."""

from array import array
from contextlib import ExitStack, contextmanager, nullcontext
from hashlib import file_digest, sha256
import json
from math import isfinite
import ntpath
import os
from pathlib import PurePosixPath
try:
    from .fs_paths import Path
except ImportError:
    from fs_paths import Path
try:
    from .material_channels import DIRECT_MAP_FIELDS, RGB_FIELDS, all_maps_use_triplanar, periodic_opacity_uv, plan_channels
except ImportError:
    from material_channels import DIRECT_MAP_FIELDS, RGB_FIELDS, all_maps_use_triplanar, periodic_opacity_uv, plan_channels
import re
import shutil
import struct
from tempfile import NamedTemporaryFile, TemporaryDirectory
from zipfile import BadZipFile, ZipFile


SOURCE_IDS = {"Heather_PantShadow": 29242, "Heather_Stripe2": 29245}
LEGACY_ARCHIVE_SHA256 = "e267d06cf7b4d13b46b03ca15c76a02acda7b4a2552b52a269100ce52538844f"
# Position and normal at each material corner in the verified source model.
MESH_CORNERS_SHA256 = "f9aada61c9adc57ffc0e2f08d70bf1c11108577f0da8cbc55b95c1441b10412a"
SKP_HEADER = b"\xff\xfe\xff\x0e" + "SketchUp Model".encode("utf-16-le")
MIB = 1024 * 1024
INFO_MAX_SIZE = 64 * MIB
TEXTURE_MAX_SIZE = 128 * MIB
PROFILE_NAME = "d5-material-recovery"
CONFIRMED_NATIVE = "bridge_recovery_native_v1"
CONFIRMED_MAPS = "bridge_recovery_native_maps"
PROFILE_MARKER = "bridge_d5_material_recovery"
MATERIAL_MAP = "bridge_d5_recovery_material_map"
MATCHER_REVISION = 7
CASE_PROJECT_ID = "800f3f4a600046a191b81ee5bc853fdb"
PUBLIC_PROJECT_ID = "13bd00fc261a4d1d81ecd98b96334182"
PUBLIC_ARCHIVE_SHA256 = "649b787ffdb4318366c9c6994879ef791a3345d4a594191b6354e7978ee38a73"
PUBLIC_UNMAPPED_MATERIALS = {"No Material", "燈具配件1_?萎辣gfd"}
MAP_FIELDS = (("Diffuse Map", "底色"), ("Normal Map One", "法線"), ("Roughness Map", "粗糙度"))
EXTRA_MAP_FIELDS = (("OpacityMap", "透明度"), ("AOMap", "環境遮蔽"),
                    ("Height Map", "高度"), ("SpecularMap", "高光"))
MAP_CONTROLS = {
    "OpacityMap": ("Opacity Intensity", "OpacityMap_GammaMode"),
    "AOMap": ("AoIntensity", "AOMap_GammaMode"),
    "Height Map": ("Height Ratio", "HeightMap_GammaMode"),
    "SpecularMap": ("SpecularMap_GammaMode",),
}
UV_DEFAULTS = {"Utiling": 1., "Vtiling": 1., "Xmove": 0., "Ymove": 0.,
               "UVAngle": 0., "UV_Repair": 0., "Local_UV": 0.}
UV_CHANNELS = {"Diffuse Map": "_D", "Normal Map One": "_N", "Roughness Map": "_R",
               "SpecularMap": "_S", "AOMap": "_A", "Height Map": "_H", "OpacityMap": "_T"}



class UnsupportedAppearance(ValueError):
    def __init__(self, issues, catalog_materials=None):
        self.issues = issues
        self.catalog_materials = catalog_materials
        self.details = '\n'.join(f'{name}：{", ".join(fields)}' for name,fields in issues.items())
        super().__init__(f'這份 D5 匯出檔有 {len(issues)} 款材質包含目前無法完整還原的設定。')


@contextmanager
def temporary_method(target, name, replacement):
    """Temporarily wrap an SDK module function or converter instance method."""
    namespace = vars(target)
    had_own_value = name in namespace
    original = namespace.get(name)
    setattr(target, name, replacement)
    try:
        yield
    finally:
        if had_own_value:
            setattr(target, name, original)
        else:
            delattr(target, name)


@contextmanager
def native_template(sdk, material_id, template):
    if not template:
        yield
        return
    material_type = getattr(sdk.D5MaterialType, template)
    original = sdk.D5SetMaterialType

    def set_type(session, ident, proposed):
        return original(session, ident, material_type if ident == material_id else proposed)

    with temporary_method(sdk, 'D5SetMaterialType', set_type):
        yield


def save_native_material(bpy, material, digest, channels, textures, node_images):
    images = {}
    files = {}
    for field, path in textures.items():
        image = node_images.get(field)
        if image is None:
            image = bpy.data.images.load(str(path), check_existing=True)
        if not image.packed_file:
            image.pack()
        images[field] = image
        files[field] = Path(image.filepath).name
    properties = {field: value for field, value in channels.properties.items() if field not in images}
    material[CONFIRMED_MAPS] = images
    material[CONFIRMED_NATIVE] = json.dumps(
        [digest, channels.template, properties, files], ensure_ascii=False, separators=(',', ':'))


def confirmed_native_material(material, directory):
    stored = material.get(CONFIRMED_NATIVE)
    if not stored:
        return None
    digest, template, properties, files = json.loads(stored)
    if not re.fullmatch(r'[0-9a-f]{64}', digest):
        raise ValueError('橋接檔的 D5 材質記錄無效')
    images = material.get(CONFIRMED_MAPS, {})
    cache = directory / 'textures' / digest
    for field, filename in files.items():
        if not re.fullmatch(r'generic-\d+-\d+\.[a-z0-9]{1,10}', filename):
            raise ValueError(f'橋接檔的 D5 貼圖檔名無效（{field}）')
        image = images.get(field)
        target = cache / filename
        if not target.is_file():
            if image is None or not image.packed_file:
                raise ValueError(f'橋接檔缺少已確認的 D5 貼圖（{material.name}／{field}）')
            cache.mkdir(parents=True, exist_ok=True)
            pending = NamedTemporaryFile(dir=cache, delete=False)
            staging = Path(pending.name)
            try:
                with pending:
                    pending.write(image.packed_file.data)
                os.replace(staging, target)
            finally:
                staging.unlink(missing_ok=True)
        if image is not None and image.filepath != str(target):
            image.filepath = str(target)
        if field in DIRECT_MAP_FIELDS:
            properties[field] = str(target)
    return template, properties


def recovery_required(project_id):
    """A copied group can appear in a different project with its original UID."""
    return project_id in (CASE_PROJECT_ID, PUBLIC_PROJECT_ID)


def recovery_configured(project):
    return (Path(project) / PROFILE_NAME / "profile.json").is_file()


def cached_material_match(scene, archive_hash, *, first_check, skp_stamp=None):
    try:
        saved=json.loads(scene.get(MATERIAL_MAP,'{}'))
    except (TypeError,ValueError):
        return None,'invalid_cache'
    if not isinstance(saved,dict) or saved.get('archive')!=archive_hash or scene.get(PROFILE_MARKER)!=archive_hash:
        return None,'new_archive'
    if saved.get('matcher')!=MATCHER_REVISION:
        return None,'matcher_updated'
    if saved.get('skp_stamp')!=skp_stamp:
        return None,'skp_updated'
    if not isinstance(saved.get('mapping'),dict) or not isinstance(saved.get('unresolved',{}),dict):
        return None,'invalid_cache'
    if first_check and saved.get('unresolved'):
        return None,'retry_incomplete'
    if first_check and not scene.get('bridge_has_receipt'):
        return None,'unconfirmed'
    return saved,'cached'


def public_scene_confirmed(scene, project_id, scope_name=None):
    baseline = scene.get('bridge_scope_baseline', '')
    return (scene.get('bridge_project_id') == project_id
            and scene.get(PROFILE_MARKER) == PUBLIC_ARCHIVE_SHA256
            and scene.get('bridge_has_receipt') is True
            and isinstance(baseline, str) and re.fullmatch(r'scope-[0-9a-f]{64}\.igz', baseline) is not None
            and (scope_name is None or scope_name == baseline))


def read_profile(directory):
    data = json.loads((Path(directory) / "profile.json").read_text(encoding="utf-8"))
    if (not isinstance(data, dict) or set(data) - {"source", "archive_sha256", "matching"}
            or ("matching" in data and (data["matching"]!="surfaces-v1" or "archive_sha256" not in data))):
        raise ValueError("舊材質設定格式無效")
    source = data.get("source")
    digest = data.get("archive_sha256", LEGACY_ARCHIVE_SHA256)
    if (not isinstance(source, str) or not (PurePosixPath(source).is_absolute() or (ntpath.splitdrive(source)[0] and ntpath.isabs(source)))
            or not source.lower().endswith('.skp') or any(ord(char)<32 for char in source)
            or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)):
        raise ValueError("舊材質設定路徑或雜湊無效")
    filename = f"appearance-{digest}.d5a" if "archive_sha256" in data else "appearance.d5a"
    return source, digest, filename


def chunks(values, size):
    return zip(*[iter(values)] * size)


def surface_uvs(data):
    offset = 0

    def read(fmt, count):
        nonlocal offset
        values = struct.unpack_from(f"<{count}{fmt}", data, offset)
        offset += struct.calcsize(f"<{count}{fmt}")
        return values

    def size():
        return read("I", 1)[0]

    def string():
        return bytes(read("B", size() * 2)).decode("utf-16-le").rstrip("\0")

    if size() != 11 or json.loads(string())["triangleCount"] != 24 or size() != 0 or size() != 2:
        raise ValueError("D5 匯出檔的網格格式與本案資料不符。")
    names = {}
    for _ in range(2):
        part, name = string(), string()
        names[part] = name
        read("f", 16)
    if set(names.values()) != SOURCE_IDS.keys() or size() != 2:
        raise ValueError("D5 匯出檔的網格與本案材質名稱不符。")

    result = {}
    for _ in range(2):
        name = names[string()]
        positions = list(chunks(read("f", size()), 3))
        normals = list(chunks(read("f", size()), 3))
        uvs = list(chunks(read("f", size()), 2))
        if size() != 0 or read("I", size()) != tuple(range(36)):
            raise ValueError("Unexpected D5 mesh index stream.")
        if len(positions) != len(normals) or len(normals) != len(uvs) or len(uvs) != 36:
            raise ValueError("Incomplete D5 mesh coordinates.")
        corners = {}
        for (x, y, z), (nx, ny, nz), (u, v) in zip(positions, normals, uvs):
            key = corner_key((y / 100, x / 100, z / 100), (ny, nx, nz))
            val = (u, -v)
            if not all(isfinite(value) for value in (*key, *val)):
                raise ValueError("D5 匯出檔含有無效的網格或貼圖座標。")
            if corners.setdefault(key, val) != val:
                raise ValueError(f"Conflicting D5 texture coordinates for {name}.")
        if len(corners) != 24:
            raise ValueError(f"Unexpected face-corner count for {name}.")
        result[name] = corners
    if offset != len(data) or result.keys() != SOURCE_IDS.keys():
        raise ValueError("The D5 mesh contains unexpected data.")
    return result


def corner_key(position, normal):
    return tuple(round(channel, 4) for channel in (*position, *normal))


def components(value):
    return {key: float(number) for key, number in re.findall(r"([A-Z])=(-?\d+(?:\.\d+)?)", value)}


def archive_member(archive, name, max_size):
    try:
        member = archive.getinfo(name)
    except KeyError as exc:
        raise ValueError(f"D5 匯出檔缺少必要資料（{name}）。") from exc
    if not member.file_size:
        raise ValueError(f"D5 匯出檔中的 {name} 是空的，請重新匯出原模型。")
    if member.file_size > max_size:
        raise ValueError(
            f"D5 匯出檔中的 {name} 解壓後為 {member.file_size:,} 位元組，"
            f"上限為 {max_size:,} 位元組。請只匯出原本要替換的模型。"
        )
    return member


def read_material_catalog(archive, *, archive_templates=None):
    """Read D5 material definitions and validate their references without opening a mesh."""
    info = archive_member(archive, "info.json", INFO_MAX_SIZE)
    outer = json.loads(archive.read(info))
    detail = json.loads(outer["detailInfo"])
    active_styles = [item for item in detail["styleDatas"] if item["bActive"]]
    if len(active_styles) != 1:
        raise ValueError("D5 匯出檔需要包含一組啟用的材質樣式。")
    catalog = {}
    material_ids = {}
    references = set()
    for element in active_styles[0]["elements"]:
        material = element["materialData"]
        material_id = material.get("id")
        if not isinstance(material_id, str) or not material_id:
            raise ValueError("D5 匯出檔有材質缺少識別碼。")
        name = material.get("keyForFurniture")
        if name is None:
            references.add(material_id)
            continue
        if not isinstance(name, str) or not name or name in catalog or material_id in material_ids:
            raise ValueError(f"D5 匯出檔的材質名稱或識別碼重複或無效（{name}）。")
        material_ids[material_id] = name
        if archive_templates is not None:
            archive_templates[name] = material.get("uePath")
        catalog[name] = {item["name"]: item["value"] for item in json.loads(material["matInfo"])}
    if references.difference(material_ids):
        raise ValueError("D5 匯出檔含有找不到定義的共用材質。")
    return catalog


def parse_appearance(archive, directory):
    catalog = read_material_catalog(archive)
    if catalog.keys() != SOURCE_IDS.keys():
        raise ValueError(
            f"這份 D5 匯出檔有 {len(catalog)} 款材質，與本案已核對的材質對應不符。"
            "請選擇這個舊案原先使用的 D5 匯出檔。"
        )
    mesh = archive_member(archive, "1.d5mesh", 64 * 1024)
    uv = surface_uvs(archive.read(mesh))
    corners = {
        name: sorted(tuple(int(round(channel * 10000)) for channel in key) for key in points)
        for name, points in uv.items()
    }
    if sha256(json.dumps(corners, sort_keys=True).encode("ascii")).hexdigest() != MESH_CORNERS_SHA256:
        raise ValueError("D5 匯出檔的網格位置、方向或材質面分配與本案原模型不符。")

    materials = {}
    for name, params in catalog.items():
        if components(params.get("PersistentID", "")).get("X") != SOURCE_IDS[name]:
            raise ValueError(f"D5 匯出檔的材質識別與本案原模型不符（{name}）。")
        for field, channels in (("Metallic", "X"), ("Specular", "X"), ("Roughness Map (opacity)", "X"),
                                ("Normal Map (opacity)", "X"), ("Diffuse (Color)", "RGB")):
            values = components(params.get(field, ""))
            if not all(channel in values and isfinite(values[channel]) for channel in channels):
                raise ValueError(f"材質「{name}」的 {field} 資料缺少或無效。")
        materials[name] = (params, read_textures(archive, directory, name, name, params))
    return materials, uv


def read_textures(archive, directory, name, file_prefix, params, *, unavailable=None, allow_bitmap=False, extended_channels=False):
    textures = {}
    fields = MAP_FIELDS + EXTRA_MAP_FIELDS if allow_bitmap else MAP_FIELDS
    if extended_channels:
        fields += (("MetallicMap", DIRECT_MAP_FIELDS["MetallicMap"]),)
    for index, (key, label) in enumerate(fields):
        path_text = params.get(key)
        if unavailable is not None and (
            not path_text or path_text in ("m2/white_texture.jpg", "m2/normal.jpg")
            and f"textures/{path_text}" not in archive.NameToInfo
        ):
            continue
        if not path_text:
            raise ValueError(f"材質「{name}」缺少{label}貼圖。")
        path = PurePosixPath(path_text)
        if path.is_absolute() or ".." in path.parts or "\\" in path_text:
            raise ValueError(f"材質「{name}」的{label}貼圖路徑無效。")
        suffix = path.suffix.lower()
        if not re.fullmatch(r"\.[a-z0-9]{1,10}", suffix):
            raise ValueError(f"材質「{name}」的{label}貼圖副檔名無效。")
        member = archive_member(archive, f"textures/{path.as_posix()}", TEXTURE_MAX_SIZE)
        target = directory / (f"{file_prefix}-{index}" + suffix)
        with archive.open(member) as source:
            header = source.read(18)
            signatures = (b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"BM") if allow_bitmap else (b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")
            valid_image = header.startswith(signatures)
            if extended_channels and suffix in ('.tif', '.tiff'):
                valid_image |= header.startswith((b'II*\0', b'MM\0*'))
            if extended_channels and suffix == '.tga' and len(header) == 18:
                # TGA has no magic number. Blender still decodes before send.
                width, height = struct.unpack_from('<HH', header, 12)
                valid_image |= header[2] in (1, 2, 3, 9, 10, 11) and width > 0 and height > 0
            if unavailable is not None and not valid_image:
                unavailable.add((name, key))
                continue
            with target.open("wb") as output:
                output.write(header)
                shutil.copyfileobj(source, output)
        textures[key] = target
    return textures


def parse_public_appearance(archive, directory, unavailable=None):
    if unavailable is None:
        unavailable = set()
    materials = {}
    for index, (name, params) in enumerate(read_material_catalog(archive).items()):
        # SketchUp's numbered names are displayed by this D5 export as 材料<n>.
        numbered = re.fullmatch(r"材料([0-9]+)", name)
        source_name = f"*{numbered[1]}" if numbered else name
        color = components(params.get("Diffuse (Color)", ""))
        if any(channel not in color or not isfinite(color[channel]) for channel in "RGB"):
            raise ValueError(f"材質「{name}」的底色資料無效。")
        if source_name in materials:
            raise ValueError(f"公區材質「{name}」有重複的來源名稱。")
        textures = read_textures(archive, directory, name, f"public-{index}", params, unavailable=unavailable)
        materials[source_name] = (params, textures)
    return materials, {}


def read_appearance(archive_path, directory, *, public=False, generic=False, unavailable=None,
                    appearance_issues=None, channel_plans=None):
    try:
        with ZipFile(archive_path) as archive:
            if generic:
                templates = {} if channel_plans is not None else None
                catalog = read_material_catalog(archive, archive_templates=templates)
                if not catalog or '1.d5mesh' not in archive.NameToInfo:
                    raise ValueError('D5 匯出檔缺少材質或可核對的網格')
                materials = {}
                unsupported = {}
                for index, (name, params) in enumerate(catalog.items()):
                    color = components(params.get('Diffuse (Color)', ''))
                    if not all(channel in color and isfinite(color[channel]) for channel in 'RGB'):
                        unsupported[name]=['缺少可還原的底色資料']
                        continue
                    if channel_plans is None:
                        fields = unhandled_material_fields(params, native=True)
                        if fields:
                            unsupported[name] = fields
                    try:
                        textures = read_textures(archive, directory, name, f'generic-{index}', params,
                                                 unavailable=unavailable, allow_bitmap=True,
                                                 extended_channels=channel_plans is not None)
                    except ValueError as exc:
                        unsupported.setdefault(name,[]).append(str(exc))
                        textures={}
                    if channel_plans is not None:
                        channels = plan_channels(params, textures, templates[name])
                        channel_plans[name] = channels
                        if channels.invalid:
                            unsupported.setdefault(name, []).extend(channels.invalid)
                        if templates[name] and channels.template is None:
                            unsupported.setdefault(name, []).append(f"無可核對的 D5 材質範本（{templates[name]}）")
                    materials[name] = (params, textures)
                for name,slot in sorted(unavailable or ()):
                    unsupported.setdefault(name,[]).append(f'{slot} 無法讀取')
                if unsupported and appearance_issues is None:
                    try:from .recovery_matching import mesh_batches
                    except ImportError:from recovery_matching import mesh_batches
                    used=set(mesh_batches(archive,names_only=True))
                    active={name:fields for name,fields in unsupported.items() if name in used}
                    if active:raise UnsupportedAppearance(active,len(catalog))
                if appearance_issues is not None:appearance_issues.update(unsupported)
                for name in unsupported:materials.pop(name,None)
                return materials, {}
            if public:
                return parse_public_appearance(archive, directory, unavailable)
            return parse_appearance(archive, directory)
    except (BadZipFile, NotImplementedError, RuntimeError) as exc:
        raise ValueError("無法解開 D5 匯出檔。請從 D5 重新匯出含有已調材質的原模型。") from exc
    except (json.JSONDecodeError, UnicodeError, KeyError, TypeError, struct.error) as exc:
        raise ValueError("無法讀取 D5 匯出檔的模型或材質資料，請確認匯出格式與檔案內容。") from exc


def file_sha256(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def check_file(path, digest, message):
    try:
        matches = file_sha256(path) == digest
    except OSError as exc:
        raise ValueError(f"{message}（{path.name}）") from exc
    if not matches:
        raise ValueError(message)


def check_source_path(path):
    """Check the file that D5 will use to identify the existing import."""
    if path.suffix.lower() != ".skp":
        raise ValueError(f"原始模型路徑需要指向 .skp 檔（{path.name}）。")
    try:
        with path.open("rb") as stream:
            header = stream.read(len(SKP_HEADER))
    except FileNotFoundError as exc:
        raise ValueError(f"找不到 SketchUp 檔，請確認 D5 原匯入路徑：\n{path}") from exc
    except OSError as exc:
        raise ValueError(f"無法讀取 SketchUp 檔：\n{path}\n{exc.strerror}") from exc
    if header != SKP_HEADER:
        raise ValueError(f"選取的檔案沒有可辨識的 SketchUp 檔頭（{path.name}）。")


def install_recovery(project, archive, source, *, generic=False, extended_channels=False):
    """Publish the archive and original model path as one project setting."""
    archive, source = Path(archive), Path(source).absolute()
    check_source_path(source)
    directory = Path(project) / PROFILE_NAME
    directory.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=directory) as staging:
        staging = Path(staging)
        pending = staging / "appearance.d5a"
        archive_digest = sha256()
        try:
            with archive.open('rb') as source_stream, pending.open('wb') as saved_stream:
                while chunk := source_stream.read(MIB):
                    archive_digest.update(chunk)
                    saved_stream.write(chunk)
        except OSError as exc:
            raise ValueError(f"無法複製 D5 匯出檔（{archive.name}）：{exc.strerror}") from exc
        digest = archive_digest.hexdigest()
        public = digest == PUBLIC_ARCHIVE_SHA256
        if not generic and (Path(project).name == PUBLIC_PROJECT_ID) != public:
            raise ValueError("請搭配已核對的公區 IngeTrazo 專案和公區 D5 匯出原檔。")
        issues={} if generic else None
        materials, uv = read_appearance(pending, staging, public=public, generic=generic,
                                        unavailable=set() if generic else None,appearance_issues=issues,
                                        channel_plans={} if generic and extended_channels else None)
        for corners in uv.values():
            projections(corners)
        profile = staging / "profile.json"
        settings = {"source": str(source), "archive_sha256": digest}
        if generic:
            settings["matching"] = "surfaces-v1"
        profile.write_text(json.dumps(settings, ensure_ascii=False), encoding="utf-8")
        os.replace(pending, directory / f"appearance-{digest}.d5a")
        os.replace(profile, directory / "profile.json")
        return {'catalog_materials':len(materials)+len(issues or {}),'issues':issues or {}}


def verify_rebind_source(project, source):
    project, source = Path(project), Path(source).absolute()
    check_source_path(source)
    directory = project / PROFILE_NAME
    _, digest, filename = read_profile(directory)
    check_file(directory / filename, digest, "已保存的 D5 匯出檔遺失或已變更，請重新選檔")
    return source


def rebind_source(project, source):
    source = verify_rebind_source(project, source)
    directory = Path(project) / PROFILE_NAME
    try:
        from .bridge_backups import atomic_json
    except ImportError:
        from bridge_backups import atomic_json
    profile = json.loads((directory / "profile.json").read_text(encoding="utf-8"))
    profile["source"] = str(source)
    atomic_json(directory / "profile.json", profile)


def projections(corners):
    """Fit a world-unit planar UV transform for each exported face direction."""
    result = {}
    for normal in {key[3:] for key in corners}:
        axes = [i for i in range(3) if normal[i] == 0]
        points = {tuple(key[i] for i in axes): uv for key, uv in corners.items() if key[3:] == normal}
        x, y = min(points)
        end_x, end_y = max(points)
        if x == end_x or y == end_y or len(points) != 4:
            raise ValueError("D5 匯出檔的面貼圖座標無法建立平面對應")
        origin = points[x, y]
        du = tuple((uv - base) / (end_x - x) for uv, base in zip(points[end_x, y], origin))
        dv = tuple((uv - base) / (end_y - y) for uv, base in zip(points[x, end_y], origin))
        result[normal] = (axes, x, y, origin, du, dv)
    return result


class MaterialRecovery:
    allow_public_test = False

    def __init__(self, directory, source_override=None, *, extended_channels=False):
        try:
            source, self.archive_sha256, filename = read_profile(directory)
            self.source = Path(source_override or source)
            self.generic = json.loads((directory / 'profile.json').read_text(encoding='utf-8')).get('matching') == 'surfaces-v1'
        except (OSError, ValueError, TypeError, KeyError) as exc:
            raise ValueError("舊案材質設定無法讀取，請重新選擇 D5 匯出檔（.d5a）與原始 SketchUp 檔（.skp）") from exc
        check_source_path(self.source)
        archive = directory / filename
        self.archive = archive
        check_file(archive, self.archive_sha256, "已保存的 D5 匯出檔遺失或已變更，請重新選檔")
        self.public = not self.generic and self.archive_sha256 == PUBLIC_ARCHIVE_SHA256
        if self.public and directory.parent.name != PUBLIC_PROJECT_ID:
            raise ValueError("公區材質設定與目前的 IngeTrazo 專案不符。")
        cache = directory / "textures" / self.archive_sha256
        cache.mkdir(parents=True, exist_ok=True)
        self.cache_key = str(cache.resolve())
        if self.public:
            self.cache_key += "|glass-and-metal-v2"
        if self.generic:
            self.cache_key += f'|matcher-{MATCHER_REVISION}'
            try:
                from .skp_material_names import source_stamp
            except ImportError:
                from skp_material_names import source_stamp
            self.surface_key = json.dumps([MATCHER_REVISION, self.archive_sha256, source_stamp(self.source)],
                                          separators=(',', ':'))
        self.channel_plans = {} if self.generic and extended_channels else None
        if self.channel_plans is not None:
            self.cache_key += '|material-channels-5|whole-opening-faces-1|confirmed-native-1'
            self.surface_key = json.dumps([MATCHER_REVISION, self.archive_sha256, source_stamp(self.source),
                                           'material-channels-5|whole-opening-faces-1|confirmed-native-1'],
                                          separators=(',', ':'))
        self.public_material_exports = {}
        self.unavailable_textures = set()
        self.appearance_issues = {}
        self.materials, self.uv = read_appearance(archive, cache, public=self.public,
                                                 generic=self.generic,
                                                 unavailable=self.unavailable_textures,
                                                 appearance_issues=self.appearance_issues if self.generic else None,
                                                 channel_plans=self.channel_plans)
        self.projections = {name: projections(corners) for name, corners in self.uv.items()}

    @classmethod
    def load(cls, project, scene, *, required=False, source_override=None, extended_channels=False):
        directory = project / PROFILE_NAME
        if recovery_configured(project):
            if extended_channels:
                return cls(directory, source_override=source_override, extended_channels=True)
            return cls(directory, source_override=source_override)
        if required or scene.get(PROFILE_MARKER):
            raise RuntimeError("本案尚未載入 D5 舊材質設定，請選擇 D5 匯出檔（.d5a）與原始 SketchUp 檔（.skp），再啟動同步")
        return None

    def apply(self, bpy, document):
        if self.generic:
            return self.apply_matching(bpy, document)
        seen_meshes = set()
        recovered = set()
        for obj in bpy.context.view_layer.objects:
            if obj.type != "MESH" or obj.get("ingetrazo_doc") != str(document):
                continue
            mesh = obj.data
            if mesh.as_pointer() in seen_meshes:
                continue
            seen_meshes.add(mesh.as_pointer())
            names = {
                index: (material.get("bridge_named_target") or material.name, material)
                for index, material in enumerate(mesh.materials) if material is not None
            }
            targets = {index: name for index, (name, _) in names.items() if name in self.materials}
            if not targets:
                continue
            for index, name in targets.items():
                material = names[index][1]
                params, textures = self.materials[name]
                if self.public:
                    self.public_material_exports[material.name] = params
                diffuse = textures.get("Diffuse Map")
                tinted = diffuse.with_name(f"{diffuse.stem}-tinted.jpg") if diffuse else None
                if (material.get(PROFILE_MARKER) != self.cache_key
                        or (tinted is not None and material_tint(params) != (1.0, 1.0, 1.0) and not tinted.is_file())):
                    apply_material(bpy, material, params, textures, public=self.public)
                    material[PROFILE_MARKER] = self.cache_key
                recovered.add(name)
            if self.public or mesh.get(PROFILE_MARKER) == self.archive_sha256:
                continue
            layer = mesh.uv_layers.active
            existing_uv = layer is not None
            if not existing_uv:
                layer = mesh.uv_layers.new(name="D5 recovery")
            for polygon in mesh.polygons:
                name = targets.get(polygon.material_index)
                if name is None:
                    continue
                for index in polygon.loop_indices:
                    vertex = mesh.vertices[mesh.loops[index].vertex_index]
                    key = corner_key(vertex.co, polygon.normal)
                    point = self.uv[name].get(key)
                    if point is None and not existing_uv:
                        point = self.project_uv(name, vertex.co, polygon.normal)
                    if point is not None:
                        layer.data[index].uv = point
            mesh[PROFILE_MARKER] = self.archive_sha256

        scene = bpy.context.scene
        if self.public and not scene.get(PROFILE_MARKER):
            missing = self.materials.keys() - PUBLIC_UNMAPPED_MATERIALS - recovered
            if missing:
                raise RuntimeError(f"公區本輪缺少 {len(missing)} 款已配對材質，請核對專案和圖層。")
        if not self.public and not scene.get(PROFILE_MARKER) and recovered != SOURCE_IDS.keys():
            raise RuntimeError("首次還原需找到本案兩款材質；請確認已開啟對應的 IngeTrazo 專案且未排除相應圖層")
        scene[PROFILE_MARKER] = self.archive_sha256
        return sorted(recovered)

    def apply_matching(self, bpy, document):
        try:
            from .recovery_faces import MARKER, REPORT, SCENE_KEY, combine_reports, install_faces, prepare_faces, summarize, surface_material
            from .recovery_matching import RecoveryMismatch, OriginalSourceMismatch
            from .skp_material_names import source_stamp
        except ImportError:
            from recovery_faces import MARKER, REPORT, SCENE_KEY, combine_reports, install_faces, prepare_faces, summarize, surface_material
            from recovery_matching import RecoveryMismatch, OriginalSourceMismatch
            from skp_material_names import source_stamp

        scene = bpy.context.scene
        catalog = getattr(self, 'skp_catalog', {}) or {}
        self.match_evidence = {
            'matcher_revision': MATCHER_REVISION,
            'skp_catalog': {k: v for k, v in catalog.items() if k not in ('names', 'surface_names', 'surface_file')},
        }
        self.match_evidence['skp_catalog']['named_slots'] = len(catalog.get('names', ()))
        objects = [obj for obj in bpy.context.view_layer.objects
                   if obj.type == 'MESH' and obj.get('ingetrazo_doc') == str(document) and obj.data.polygons]
        if not objects:
            raise RecoveryMismatch({'IGZ': '目前沒有可同步的模型面'}, evidence=self.match_evidence)
        if (catalog.get('status') != 'read' or not catalog.get('surface_file')
                or catalog.get('stamp') != source_stamp(self.source)):
            raise RecoveryMismatch({'原 SKP': catalog.get('message', '無法讀取目前原 SKP 的面索引')},
                                   evidence=self.match_evidence)

        if not getattr(self, 'images_checked', False):
            for name, (_, textures) in list(self.materials.items()):
                invalid = []
                for field, path in textures.items():
                    image = None
                    try:
                        image = bpy.data.images.load(str(path), check_existing=False)
                        if not all(image.size):
                            invalid.append(field)
                    except (OSError, RuntimeError, ValueError):
                        invalid.append(field)
                    finally:
                        if image is not None:
                            bpy.data.images.remove(image)
                if invalid:
                    self.appearance_issues[name] = [field + ' 無法由 Blender 解碼' for field in invalid]
                    self.materials.pop(name)
            self.images_checked = True

        key = self.surface_key
        pending, reports = [], []
        for obj in objects:
            if obj.data.get(MARKER) == key:
                reports.append(json.loads(obj.data[REPORT]))
            else:
                pending.append(obj)

        unused = json.loads(scene.get('bridge_recovery_unused_slots', '[]'))
        plans = []
        if pending:
            try:
                with ZipFile(self.archive) as archive:
                    definitions = read_material_catalog(archive)
                projected = {name for name, (params, textures) in self.materials.items()
                             if (plan := (self.channel_plans or {}).get(name))
                             and all_maps_use_triplanar(params, textures, plan.template)}
                periods = {}
                for name, (params, textures) in self.materials.items():
                    channel = (self.channel_plans or {}).get(name)
                    if channel:
                        uv_periods = periodic_opacity_uv(params, textures, channel.template)
                        if uv_periods:
                            periods[name] = uv_periods
                options = ({'projection_independent': projected, 'uv_periods': periods}
                           if projected or periods else {})
                resume_settings = getattr(self, 'surface_resume', None)
                resume_context = nullcontext()
                if resume_settings:
                    try:
                        from .surface_resume import SurfaceResume
                    except ImportError:
                        from surface_resume import SurfaceResume
                    path, source_identity = resume_settings
                    proof = ['surface-resume-v1', source_identity, key,
                             file_sha256(catalog['surface_file']), sorted(self.materials),
                             sorted(projected), periods]
                    fingerprint = sha256(json.dumps(proof, sort_keys=True).encode()).hexdigest()
                    resume_context = SurfaceResume(path, fingerprint)
                with resume_context as resume:
                    if resume is not None:
                        options['resume'] = resume
                        options['timing'] = timing = {}
                    plans, unused = prepare_faces(
                        pending, self.archive, self.source.name, catalog['surface_file'], catalog['stamp'],
                        self.materials, definitions, progress=getattr(self, 'surface_progress', None),
                        **options)
                    if resume is not None:
                        self.match_evidence.update(matching_timing=timing,
                                                   resumed_meshes=resume.reused,
                                                   checkpointed_meshes=resume.saved,
                                                   resume_io_errors=resume.errors)
            except OriginalSourceMismatch as exc:
                raise RecoveryMismatch({'原 SKP': str(exc)}, evidence=self.match_evidence) from exc
            except (OSError, ValueError, KeyError, TypeError, struct.error, BadZipFile) as exc:
                raise RecoveryMismatch({'面核對': str(exc)}, evidence=self.match_evidence) from exc
            plans = [(plan, plan.finish()) for plan in plans]
            pending_reports = [summarize(plan, faces) for plan, faces in plans]
        else:
            pending_reports = []

        self.matched_materials, self.migration_issues, coverage = combine_reports(reports + pending_reports)
        self.match_evidence.update(coverage, applied_faces=sum(row[3] for report in reports for row in report['matches']),
                                   unused_d5_slots=unused,
                                   cache='checked_faces' if pending else 'confirmed_faces')
        for target in self.appearance_issues:
            if any(f'「{target}」' in issue for issue in self.migration_issues.values()):
                self.migration_issues['D5 ' + target] = '、'.join(self.appearance_issues[target])
        if not coverage['matched_faces'] and not coverage['unmatched_faces']:
            raise RecoveryMismatch({'IGZ': '目前沒有可核對的非退化模型面'}, evidence=self.match_evidence)

        self.surface_objects = objects
        self.public_material_exports = {}
        self.expected_diffuse = set()
        self.exported_recovery_names = {}
        self.native_properties = {}
        self.native_templates = {}
        slot_materials = {}
        targets = {item['d5'] for item in coverage['assignments']}
        build_issues = {}
        for target in sorted(targets & self.materials.keys()):
            params, textures = self.materials[target]
            material = surface_material(bpy, document, self.archive_sha256, target)
            if material.get(PROFILE_MARKER) != self.cache_key:
                try:
                    node_images = apply_material(bpy, material, params, textures, public=True, require_images=True,
                                                 bake_tint=self.channel_plans is None)
                    channels = (self.channel_plans or {}).get(target)
                    if channels and channels.template:
                        save_native_material(bpy, material, self.archive_sha256, channels, textures, node_images)
                except (OSError, RuntimeError, ValueError) as exc:
                    build_issues[material.name] = str(exc)
                else:
                    material[PROFILE_MARKER] = self.cache_key
            slot_materials[target] = material
            self.public_material_exports[material.name] = params
            self.exported_recovery_names[material.name] = target
            channels = (self.channel_plans or {}).get(target)
            self.native_properties[material.name] = (
                channels.properties if channels else native_material_properties(params, textures))
            if channels and channels.template:
                self.native_templates[material.name] = channels.template
            if 'Diffuse Map' in textures:
                self.expected_diffuse.add(material.name)

        for (plan, faces), report in zip(plans, pending_reports):
            install_faces(plan, faces, slot_materials, key, report)
        if build_issues:
            self.use_source_on_export_rejection(bpy, build_issues)
        self.match_evidence['applied_faces'] = self.match_evidence['matched_faces']
        self.match_evidence['native_material_fields'] = {
            self.exported_recovery_names[name]: sorted(properties)
            for name, properties in self.native_properties.items() if properties
        }
        if self.channel_plans is not None:
            self.match_evidence['retain_source_uv_for_projected_maps'] = sorted(
                name for name in targets
                if name in self.materials and name in self.channel_plans
                and all_maps_use_triplanar(*self.materials[name], self.channel_plans[name].template))
            self.match_evidence['native_material_templates'] = {
                self.exported_recovery_names[name]: kind for name, kind in self.native_templates.items()
            }
            self.match_evidence['material_channels_pending'] = {
                name: entry.pending for name, entry in self.channel_plans.items() if entry.pending
            }
        scene[SCENE_KEY] = key
        scene['bridge_recovery_unused_slots'] = json.dumps(unused, ensure_ascii=False)
        scene[PROFILE_MARKER] = self.archive_sha256
        return sorted(self.matched_materials)

    def project_uv(self, name, position, normal):
        directions = self.projections[name]
        direction = max(directions, key=lambda axis: sum(a * b for a, b in zip(axis, normal)))
        (first, second), x, y, origin, du, dv = directions[direction]
        return tuple(
            base + u * (position[first] - x) + v * (position[second] - y)
            for base, u, v in zip(origin, du, dv)
        )

    def check_ready_to_send(self):
        if self.public and not self.allow_public_test:
            raise RuntimeError("本輪未確認公區 D5 專案副本，已停止向 D5 傳送。")

    @contextmanager
    def d5_send(self, adapter, initial):
        self.check_ready_to_send()
        sdk, converter = adapter.sdk, adapter.converter
        original_material = converter.material
        self.export_rejections = {}

        def register(mat_id, mat_name, props, *args, **kwargs):
            generic=getattr(self,'generic',False)
            expected = getattr(self,'expected_diffuse',()) if generic else SOURCE_IDS
            if mat_name in expected and not any(
                key.value == "Diffuse Map" and isinstance(value, str) and value for key, value in props.items()
            ):
                if not generic:
                    raise RuntimeError(f"D5 匯出器未識別 {mat_name} 的還原貼圖，已停止傳送")
                self.export_rejections[mat_name] = 'D5 匯出器未帶出還原貼圖'
                return None
            # Blender uses a stable private datablock name. The converter's
            # name argument becomes the display name on the existing D5 slot.
            display_names = getattr(self, 'exported_recovery_names', {}) if generic else {}
            template = getattr(self, 'native_templates', {}).get(mat_name) if generic else None
            try:
                with native_template(sdk, mat_id, template):
                    result = original_material(mat_id, display_names.get(mat_name, mat_name), props, *args, **kwargs)
            except (OSError, RuntimeError, ValueError, TypeError, AttributeError) as exc:
                if mat_name not in display_names:
                    raise
                self.export_rejections[mat_name] = f'D5 材質無法註冊（{exc}）'
                return None
            if self.public or getattr(self,'generic',False):
                params = getattr(self, "public_material_exports", {}).get(mat_name)
                if params is not None:
                    try:
                        if not template:
                            apply_public_sdk_finish(sdk, converter.active_session, mat_id, params)
                        if generic:
                            apply_native_material_properties(sdk, converter.active_session, mat_id,
                                                             getattr(self, 'native_properties', {}).get(mat_name, {}))
                    except (OSError, RuntimeError, ValueError, AttributeError, TypeError) as exc:
                        if not generic:
                            raise
                        self.export_rejections[mat_name] = f'D5 材質參數套用失敗（{exc}）'
            return result

        with ExitStack() as stack:
            stack.enter_context(temporary_method(converter, "material", register))
            if initial:
                original_start = sdk.StartLinkD5Render
                original_connect = sdk.D5ProcessedSyncConnect

                def connect(session):
                    if sdk.GetD5RenderStatus(False) != sdk.D5RenderInProject:
                        raise RuntimeError("請在 D5 開啟仍保有原材質的專案副本，再啟動舊案材質同步")
                    sdk.SetRelevantModelFilePath(session, str(self.source))
                    return original_connect(session)

                stack.enter_context(temporary_method(sdk, "StartLinkD5Render", lambda _: original_start(str(self.source))))
                stack.enter_context(temporary_method(sdk, "D5ProcessedSyncConnect", connect))
            yield

    def use_source_on_export_rejection(self, bpy, rejected):
        try:
            from .recovery_faces import MARKER, REPORT, combine_reports, restore_source_materials
        except ImportError:
            from recovery_faces import MARKER, REPORT, combine_reports, restore_source_materials

        targets = {self.exported_recovery_names[name]: error for name, error in rejected.items()}
        reports, seen = [], set()
        for obj in self.surface_objects:
            mesh = obj.data
            if mesh.get(MARKER) != self.surface_key or mesh.as_pointer() in seen:
                continue
            seen.add(mesh.as_pointer())
            report = json.loads(mesh[REPORT])
            restore_source_materials(mesh, rejected)
            retained = []
            for row in report['matches']:
                name, _, target, count = row
                if target in targets:
                    report['issues'].append([name, f'D5 材質「{target}」匯出外觀失敗，使用 IGZ 來源材質。{targets[target]}', count])
                else:
                    retained.append(row)
            report['matches'] = retained
            mesh[REPORT] = json.dumps(report, ensure_ascii=False)
            reports.append(report)
        for name in rejected:
            self.expected_diffuse.discard(name)
            self.public_material_exports.pop(name, None)
            getattr(self, 'native_properties', {}).pop(name, None)
            getattr(self, 'native_templates', {}).pop(name, None)
            self.exported_recovery_names.pop(name)
            material = bpy.data.materials.get(name)
            if material is not None and material.users == 0:
                bpy.data.materials.remove(material)
        self.matched_materials, self.migration_issues, coverage = combine_reports(reports)
        self.migration_issues.update({'D5 ' + name: '、'.join(fields) for name, fields in self.appearance_issues.items()
                                      if any(f'「{name}」' in issue for issue in self.migration_issues.values())})
        self.migration_issues.update({'D5 ' + name: message for name, message in targets.items()})
        self.match_evidence.update(coverage, applied_faces=coverage['matched_faces'])
        for target in targets:
            self.match_evidence.get('native_material_fields', {}).pop(target, None)
            self.match_evidence.get('native_material_templates', {}).pop(target, None)
        self.export_rejections = {}


def material_tint(params):
    color = components(params["Diffuse (Color)"])
    return tuple(color[channel] for channel in "RGB")


def material_scalar(params, field):
    value = components(params.get(field, "")).get("X")
    return value if value is not None and isfinite(value) else None


def native_material_properties(params, textures):
    """Use native scalar and file parameters with the archived mesh UVs."""
    properties = {name: str(path.resolve()) for name, path in textures.items() if name in MAP_CONTROLS}
    controls = {field for name in properties for field in MAP_CONTROLS[name]}
    if textures:
        suffixes = {UV_CHANNELS[name] for name in textures if name in UV_CHANNELS}
        controls.update(key + suffix for key, default in UV_DEFAULTS.items()
                        for suffix in ('', *sorted(suffixes))
                        if (value := material_scalar(params, key + suffix)) is not None
                        and abs(value - default) > 1e-6)
        if "Diffuse Map" in textures and params.get("Opacity Intensity"):
            controls.add("Opacity Intensity")
    for key in sorted(controls):
        value = material_scalar(params, key)
        if value is not None:
            properties[key] = value
    return properties


def apply_native_material_properties(sdk, session, material_id, properties):
    for name, value in properties.items():
        if isinstance(value, str):
            if name not in RGB_FIELDS and not Path(value).is_file():
                raise ValueError(f'找不到要送給 D5 的貼圖（{name}）')
            sdk.D5SetMaterialStringProperty(session, material_id, name, value)
        else:
            sdk.D5SetMaterialFloatProperty(session, material_id, name, value)


def unhandled_material_fields(params, *, native=False):
    supported_maps = {key for key, _ in (MAP_FIELDS + EXTRA_MAP_FIELDS if native else MAP_FIELDS)}
    extras = [name for name,value in params.items() if name not in supported_maps
              and isinstance(value,str) and value and ('/' in value or '\\' in value
                  or PurePosixPath(value).suffix.lower() in ('.jpg', '.jpeg', '.png', '.bmp', '.tga', '.tif', '.tiff'))
              and 'map' in name.lower() and value not in ('m2/white_texture.jpg','m2/normal.jpg')]
    paths = {name for name in supported_maps if params.get(name) not in (None, '', 'm2/white_texture.jpg', 'm2/normal.jpg')}
    if native:
        # A malformed numeric value must not silently become a default.
        numeric = {field for name in paths for field in MAP_CONTROLS.get(name, ())}
        if paths:
            numeric.update(field + suffix for field in UV_DEFAULTS
                           for suffix in ('', *(UV_CHANNELS[name] for name in paths)))
        if "Diffuse Map" in paths:
            numeric.add("Opacity Intensity")
        extras.extend(field for field in sorted(numeric)
                      if field in params and material_scalar(params, field) is None)
    else:
        suffixes = [''] + [UV_CHANNELS[name] for name in sorted(paths)] if paths else []
        for name, default in UV_DEFAULTS.items():
            for suffix in suffixes:
                value = material_scalar(params, name+suffix)
                if value is not None and abs(value-default)>1e-6:
                    extras.append(name+suffix)
    flags = ('EmissiveSwitcher','ChamferEnbale','ThinGlassEnable','Clear Coat')
    if not native or not {"OpacityMap", "Diffuse Map"} & paths:
        flags += ('Opacity Intensity',)
    extras.extend(field for field in flags if (material_scalar(params,field) or 0)!=0)
    return extras


def apply_public_sdk_finish(sdk, session, mat_id, params):
    refraction = material_scalar(params, "Refraction")
    opacity = material_scalar(params, "Opacity ")
    # A PNG can make the official exporter select its UV template. Set
    # glass after registration so the archived optical parameters win.
    if refraction is not None and opacity is not None:
        sdk.D5SetMaterialType(session, mat_id, sdk.D5MaterialType.MT_OPACITY)
        sdk.D5SetMaterialFloatProperty(session, mat_id, "Refraction", refraction)
        sdk.D5SetMaterialFloatProperty(session, mat_id, "Opacity ", opacity)
    metallic = material_scalar(params, "Metallic")
    if metallic is not None and metallic > 0:
        for field in ("Metallic", "Specular", "Roughness Map (opacity)"):
            value = material_scalar(params, field)
            if value is not None:
                sdk.D5SetMaterialFloatProperty(session, mat_id, field, value)


def apply_material(bpy, material, params, textures, *, public=False, require_images=False, bake_tint=True):
    material.use_nodes = True
    tree = material.node_tree
    shader = next((node for node in tree.nodes if node.type == "BSDF_PRINCIPLED"), None) if public else None
    if shader is None:
        tree.nodes.clear()
        shader = tree.nodes.new("ShaderNodeBsdfPrincipled")
        output = tree.nodes.new("ShaderNodeOutputMaterial")
        tree.links.new(shader.outputs["BSDF"], output.inputs["Surface"])
    for field, socket in (
        ("Metallic", "Metallic"),
        ("Specular", "Specular IOR Level"),
        ("Roughness Map (opacity)", "Roughness"),
    ):
        value = material_scalar(params, field)
        if value is not None:
            shader.inputs[socket].default_value = value
        if public:
            for link in list(shader.inputs[socket].links):
                tree.links.remove(link)

    images = {}

    def image_node(field, colorspace):
        node = tree.nodes.new("ShaderNodeTexImage")
        node.image = bpy.data.images.load(str(textures[field]), check_existing=False)
        if require_images and not all(node.image.size):
            raise ValueError(f'材質「{material.name}」的 {field} 無法由 Blender 解碼，未向 D5 傳送。')
        node.image.colorspace_settings.name = colorspace
        images[field] = node.image
        return node

    tint = material_tint(params)
    if public:
        for socket in ("Base Color", "Normal"):
            for link in list(shader.inputs[socket].links):
                tree.links.remove(link)
        shader.inputs["Base Color"].default_value = (*tint, 1.0)
        refraction = material_scalar(params, "Refraction")
        if refraction is not None and material_scalar(params, "Opacity ") is not None:
            shader.inputs["Transmission Weight"].default_value = 1.0
            shader.inputs["IOR"].default_value = refraction
            shader.inputs["Metallic"].default_value = 0.0
            material.use_backface_culling = False
    base = image_node("Diffuse Map", "sRGB") if "Diffuse Map" in textures else None
    if base is not None and bake_tint and tint != (1.0, 1.0, 1.0):
        # Blender image pixels are scene-linear. Bake the tint into the image
        # so the official exporter sees a plain supported texture connection.
        pixels = array("f", [0.0]) * len(base.image.pixels)
        base.image.pixels.foreach_get(pixels)
        for channel, multiplier in enumerate(tint):
            pixels[channel::4] = array("f", (value * multiplier for value in pixels[channel::4]))
        base.image.pixels.foreach_set(pixels)
        diffuse = textures["Diffuse Map"]
        png = diffuse.suffix.lower() == ".png"
        suffix = ".png" if png else ".jpg"
        base.image.filepath_raw = str(diffuse.with_name(f"{diffuse.stem}-tinted{suffix}"))
        base.image.file_format = "PNG" if png else "JPEG"
        base.image.save()
    if base is not None:
        tree.links.new(base.outputs["Color"], shader.inputs["Base Color"])
    if "Roughness Map" in textures:
        roughness = image_node("Roughness Map", "Non-Color")
        tree.links.new(roughness.outputs["Color"], shader.inputs["Roughness"])
    if "Normal Map One" in textures:
        normal = image_node("Normal Map One", "Non-Color")
        normal_map = tree.nodes.new("ShaderNodeNormalMap")
        normal_map.inputs["Strength"].default_value = components(params.get("Normal Map (opacity)", "")).get("X", 1.0)
        tree.links.new(normal.outputs["Color"], normal_map.inputs["Color"])
        tree.links.new(normal_map.outputs["Normal"], shader.inputs["Normal"])
    return images
