# SPDX-License-Identifier: GPL-3.0-or-later
"""Resume verified face matching inside a project. A cache entry is not a D5 receipt."""
from contextlib import closing
from hashlib import sha256
import json
from math import isfinite
import zlib
try:
    import sqlite3
except ImportError:
    sqlite3 = None

_LIMIT = 128 * 1024 * 1024


class SurfaceResume:
    def __init__(self, path, fingerprint):
        self.database = None
        self.reused = 0
        self.saved = 0
        self.errors = 0
        if sqlite3 is None:
            self.errors = 1
            return
        try:
            with closing(sqlite3.connect(path)) as database:
                with database:
                    database.execute('CREATE TABLE IF NOT EXISTS context (signature TEXT)')
                    database.execute('CREATE TABLE IF NOT EXISTS faces (key TEXT PRIMARY KEY, data BLOB)')
                    if database.execute('SELECT signature FROM context').fetchone() != (fingerprint,):
                        database.execute('DELETE FROM faces')
                        database.execute('DELETE FROM context')
                        database.execute('INSERT INTO context VALUES (?)', (fingerprint,))
            self.database = sqlite3.connect(path)
        except (OSError, sqlite3.Error):
            self.errors += 1

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        if self.database is not None:
            self.database.close()

    def key(self, obj):
        mesh = obj.data
        base = mesh.get('bridge_mesh_key')
        name = obj.get('ingetrazo_key')
        if not self.database or not base or not name:
            return None
        slots = [(m.name, m.get('bridge_named_target')) if m else None for m in mesh.materials]
        identity = [name, base, slots, [list(row) for row in obj.matrix_world],
                    len(mesh.polygons), len(mesh.loops)]
        return sha256(json.dumps(identity, ensure_ascii=False).encode()).hexdigest()

    def load(self, key, polygon_count, loop_count):
        if key is None:
            return None
        try:
            row = self.database.execute('SELECT data FROM faces WHERE key = ?', (key,)).fetchone()
            if row is None:
                return None
            decoder = zlib.decompressobj()
            data = decoder.decompress(row[0], _LIMIT)
            if not decoder.eof:
                raise ValueError('face resume data exceeds size limit')
            face_rows, failures = json.loads(data)
            if len(face_rows) + len(failures) > polygon_count:
                raise ValueError('invalid face resume count')
            final = {}
            for index, source, skp, target, corners in face_rows:
                if type(index) is not int or not 0 <= index < polygon_count or index in final:
                    raise ValueError('invalid resume material index')
                if not all(isinstance(name, str) for name in (source, skp, target)):
                    raise ValueError('invalid resume material name')
                uvs = {}
                for loop, uv in corners:
                    if type(loop) is not int or not 0 <= loop < loop_count or len(uv) != 2 or not all(map(isfinite, uv)):
                        raise ValueError('invalid resume UV')
                    uvs[loop] = uv
                final[index] = source, skp, target, uvs
            failed = {}
            for index, source, reason in failures:
                if (type(index) is not int or not 0 <= index < polygon_count or index in final or index in failed
                        or not isinstance(source, str) or not isinstance(reason, str)):
                    raise ValueError('invalid resume failure')
                failed[index] = (source, reason)
            self.reused += 1
            return final, failed
        except (sqlite3.Error, TypeError, ValueError, zlib.error):
            self.errors += 1
            return None

    def store(self, key, faces, failed):
        if key is None:
            return
        rows = [[index, source, skp, target, [[int(loop), list(map(float, uv))]
                 for loop, uv in corners.items()]]
                for index, (source, skp, target, corners) in faces.items()]
        failures = [[index, *reason] for index, reason in failed.items()]
        try:
            data = json.dumps([rows, failures], ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()
            if len(data) >= _LIMIT:
                return
            compressed = zlib.compress(data, 1)
            with self.database:
                self.database.execute('INSERT OR REPLACE INTO faces VALUES (?,?)', (key, compressed))
            self.saved += 1
        except (OSError, sqlite3.Error, ValueError):
            self.errors += 1
