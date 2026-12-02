"""Build LiveSync 0.9.12 from the release's pinned file manifest."""

import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]


def build(output):
    manifest = json.loads((HERE / 'release.json').read_text(encoding='utf-8'))
    payload = {}
    for name, entry in manifest['files'].items():
        data = (REPO / entry['source']).read_bytes()
        if len(data) != entry['bytes'] or hashlib.sha256(data).hexdigest() != entry['sha256']:
            raise ValueError(f'Release file changed: {entry["source"]}')
        if name.endswith('.py'):
            compile(data, name, 'exec')
        payload[name] = data
    payload['BUILD.json'] = (json.dumps(manifest, ensure_ascii=False, indent=2) + '\n').encode()
    output.mkdir(parents=True, exist_ok=True)
    archive = output / f'IngeTrazo-D5-LiveSync-{manifest["version"]}.zip'
    with ZipFile(archive, 'w', ZIP_DEFLATED, compresslevel=9) as package:
        for name, data in sorted(payload.items()):
            entry = ZipInfo(name, (2026, 12, 2, 0, 0, 0))
            entry.compress_type = ZIP_DEFLATED
            entry.external_attr = 0o100644 << 16
            package.writestr(entry, data, compresslevel=9)
    with ZipFile(archive) as package:
        if package.testzip() is not None or any(package.read(name) != data for name, data in payload.items()):
            raise ValueError('Release ZIP verification failed')
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    archive.with_suffix('.zip.sha256').write_text(f'{digest}  {archive.name}\n', encoding='utf-8')
    return archive


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=Path('dist'))
    print(build(parser.parse_args().output))
