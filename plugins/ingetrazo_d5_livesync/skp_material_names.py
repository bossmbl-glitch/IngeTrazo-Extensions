# SPDX-License-Identifier: GPL-3.0-or-later
"""Read the original SketchUp material catalog using the host's OpenSKP."""
from collections import Counter, defaultdict
from hashlib import sha256
import os
from pathlib import Path
import re

CATALOG_FILE = 'legacy-skp-catalog.json'
CATALOG_FORMAT = 1


def source_stamp(path):
    info=path.stat()
    key=os.path.normcase(os.path.abspath(str(path)))
    return [info.st_size,info.st_mtime_ns,sha256(key.encode('utf-8')).hexdigest()]


def read_catalog(path):
    """Run on the host, where OpenSKP is already part of the SKP importer."""
    path=Path(path)
    try:
        from openskp import SkpFile
        stamp=source_stamp(path)
        model=SkpFile.open(path).parse()
        # Keep duplicate entries. The host trims names when importing, while
        # the original spelling is also needed for the D5 archive lookup.
        names=[material.name for material in model.materials
               if isinstance(material.name,str) and material.name.strip()]
        if source_stamp(path)!=stamp:
            raise ValueError('讀取期間原 SKP 已變更')
        if not names:
            raise ValueError('原 SKP 沒有可讀取的具名材質槽')
        return {'status':'read','format':CATALOG_FORMAT,'names':names,'stamp':stamp,'version':str(model.version)}
    except Exception as exc:
        return {'status':'unavailable','error_type':type(exc).__name__,
                'message':str(exc).replace(str(path),path.name)}


def read_catalog_cached(path, cache):
    from .transport import read_json,write_json
    previous=read_json(cache,{})
    try:
        stamp=source_stamp(Path(path))
    except OSError:
        stamp=None
    if (stamp and isinstance(previous,dict) and previous.get('format')==CATALOG_FORMAT
            and previous.get('status')=='read' and previous.get('stamp')==stamp
            and isinstance(previous.get('names'),list)):
        return {**previous,'cache_hit':True}
    current=read_catalog(path)
    if current.get('status')=='read':
        try:
            cache.parent.mkdir(parents=True,exist_ok=True)
            write_json(cache,current)
        except OSError:
            pass
    return current


def name_candidates(igz_names, skp_names, d5_names):
    """Resolve one-to-one names actually present in all three documents."""
    source=defaultdict(list)
    for name in skp_names:
        if isinstance(name,str) and name.strip():
            source[name.strip()].append(name)
    d5=Counter(iter(d5_names))
    mapping={}
    review={}
    other_use=defaultdict(list)
    for name in sorted(igz_names):
        if name=='No Material':
            continue
        renamed=re.fullmatch(r'(.+) \((?:[2-9]|[1-9][0-9]+)\)',name)
        if renamed and len(source.get(renamed[1],()))>1:
            review[name]={'status':'duplicate_skp_name','skp_candidates':source[renamed[1]]}
            continue
        originals=source.get(name,[])
        if len(originals)!=1:
            review[name]={'status':'duplicate_skp_name' if originals else 'skp_name_missing',
                          'skp_candidates':originals}
            continue
        original=originals[0]
        expected={original, name}
        if re.fullmatch(r'\*[0-9]+',name) and '材料'+name[1:] not in source:
            expected.add('材料'+name[1:])
        choices=sorted(expected & d5.keys())
        if len(choices)!=1 or d5[choices[0]]!=1:
            review[name]={'status':'ambiguous_d5_name' if choices else 'd5_name_missing',
                          'skp':original,'d5_candidates':choices}
            continue
        chosen=choices[0]
        mapping[name]=chosen
        other_use[chosen].append(name)
        review[name]={'status':'name_confirmed','skp':original,'d5':chosen}
    for chosen,names in other_use.items():
        if len(names)>1:
            for name in names:
                mapping.pop(name)
                review[name].update(status='shared_d5_candidate',igz_candidates=names)
    return mapping,review
