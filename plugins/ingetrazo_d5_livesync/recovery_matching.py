# SPDX-License-Identifier: GPL-3.0-or-later
"""Match legacy D5 surfaces against the bridge mesh before modifying materials."""
from collections import defaultdict
from hashlib import sha256
from itertools import product
import json
import ntpath
import re
import struct

import numpy as np

STEP = 0.001  # metres
MAX_MESH_BYTES = 1024**3
MAX_TRIANGLES = 5_000_000
DEFAULT = "No Material"


class OriginalSourceMismatch(ValueError):
    pass


class RecoveryMismatch(ValueError):
    def __init__(self, issues, *, matched=None, evidence=None):
        self.issues = issues
        self.matched = matched or {}
        self.evidence = evidence or {}
        details = [f"{name}：{reason}" for name, reason in issues.items()]
        super().__init__("舊材質核對未通過，未向 D5 傳送。\n" + "\n".join(details[:12])
                         + (f"\n另有 {len(details)-12} 項，完整清單可在診斷包查看。" if len(details)>12 else ""))


def mesh_batches(archive, source_name=None, *, names_only=False, uv_names=None):
    """Yield material, world position triangles and D5 UVs, in archive order."""
    member = archive.getinfo('1.d5mesh')
    if not 0 < member.file_size <= MAX_MESH_BYTES:
        raise ValueError('D5 網格超出目前可核對的大小')
    with archive.open(member) as stream:
        def read(length):
            if length > member.file_size-stream.tell():
                raise ValueError('D5 網格欄位大小無效')
            data = stream.read(length)
            if len(data) != length:
                raise ValueError('D5 網格未完整讀取')
            return data

        def uint():
            return struct.unpack('<I', read(4))[0]

        def string():
            length = uint()
            if length > 1024*1024:
                raise ValueError('D5 網格文字欄位過大')
            return read(length*2).decode('utf-16-le').rstrip('\0')

        def vectors(dtype, width):
            size = uint()
            if size % width:
                raise ValueError('D5 網格陣列格式無效')
            return np.frombuffer(read(size*4),dtype).reshape(-1,width)

        def skip_vectors(width):
            size=uint()
            end=stream.tell()+size*4
            if size%width or end>member.file_size or stream.seek(end)!=end:
                raise ValueError('D5 網格陣列格式無效')
            return size

        if uint() != 11:
            raise ValueError('目前只支援 D5 網格格式 11')
        header = json.loads(string())
        if not isinstance(header,dict) or not 0 < header.get('triangleCount',0) <= MAX_TRIANGLES or uint() != 0:
            raise ValueError('D5 網格格式或三角面數量超出支援範圍')
        recorded = header.get('fileName') or header.get('filename')
        if isinstance(recorded,str) and recorded.lower().endswith('.skp') and source_name:
            if ntpath.basename(recorded).casefold() != source_name.casefold():
                raise OriginalSourceMismatch(f'D5 匯出記錄的來源為 {recorded}，請確認選取當初匯入的 SKP')
        instances = defaultdict(list)
        for _ in range(uint()):
            part, material = string(), string()
            matrix = np.frombuffer(read(64),'<f4').reshape(4,4).astype('f8')
            if not np.isfinite(matrix).all() or not np.allclose(matrix[:,3],[0,0,0,1]):
                raise ValueError('D5 網格實例矩陣無效')
            instances[part].append((material or DEFAULT,matrix))
        seen = set()
        count = 0
        for _ in range(uint()):
            part = string()
            if part in seen or part not in instances:
                raise ValueError('D5 網格實例與面區塊不符')
            seen.add(part)
            if names_only:
                skip_vectors(3);skip_vectors(3);skip_vectors(2)
                if uint()!=0:raise ValueError('D5 網格有目前未支援的附加欄位')
                if skip_vectors(3):
                    for name,_ in instances[part]:yield name
                continue
            positions = vectors('<f4',3)
            normals = vectors('<f4',3)
            uv = vectors('<f4',2)
            if uint() != 0:
                raise ValueError('D5 網格有目前未支援的附加欄位')
            index = vectors('<u4',3)
            if index.size and index.max() >= len(positions):
                raise ValueError('D5 網格頂點索引無效')
            if len(positions)!=len(normals) or len(uv) not in (0,len(positions)):
                raise ValueError('D5 網格的座標或貼圖欄位數量不符')
            if not all(np.isfinite(a).all() for a in (positions,uv)):
                raise ValueError('D5 網格含無效座標')
            coords = positions[index]
            placements = instances[part]
            if uv.size and (uv_names is None or any(name in uv_names for name, _ in placements)):
                uv = uv[index]*[1,-1]
            else:
                uv = None
            for name, matrix in placements:
                count += len(index)
                if count > MAX_TRIANGLES:
                    raise ValueError('D5 實例展開後超出可核對的三角面數量')
                yield (name, (coords@matrix[:3,:3]+matrix[3,:3])[:,:,[1,0,2]]/100,
                       uv if uv_names is None or name in uv_names else None)
        if stream.read(1):
            raise ValueError('D5 網格的區塊與文件清單不符')


def triangle_keys(points, offset=0.0):
    if not np.isfinite(points).all() or np.max(np.abs(points),initial=0)>1_000_000:
        raise ValueError('網格座標超出核對範圍')
    grid=np.rint(points/STEP+offset).astype('<i4')
    order=np.lexsort((grid[:,:,2],grid[:,:,1],grid[:,:,0]),axis=1)
    ordered=np.take_along_axis(grid,order[:,:,None],axis=1)
    return np.ascontiguousarray(ordered).reshape(-1,9).view('V36').ravel(), order


def plane_coordinates(points, offset):
    normal=np.cross(points[:,1]-points[:,0],points[:,2]-points[:,0])
    lengths=np.linalg.norm(normal,axis=1)
    if np.any(lengths<1e-12):
        raise ValueError('模型包含無法核對平面的退化三角面')
    normal/=lengths[:,None]
    # Pick the first substantial axis rather than the largest, avoiding
    # arbitrary direction flips on slopes where two components are equal.
    axis=np.argmax(np.abs(normal)>0.01,axis=1)
    normal*=np.sign(normal[np.arange(len(normal)),axis])[:,None]
    distance=np.sum(normal*points[:,0],axis=1)
    planes=np.c_[np.rint(normal/STEP), np.rint(distance/STEP+offset)].astype('<i4')
    corners=np.rint(points/STEP+offset).astype('<i4')
    return planes,corners


def planar_boundary(batches, offset):
    points=np.concatenate(batches)
    _,keep=np.unique(triangle_keys(points,offset)[0],return_index=True)
    planes,corners=plane_coordinates(points[keep],offset)
    edges=np.stack((corners,corners[:,[1,2,0]]),axis=2).reshape(-1,2,3)
    swap=np.lexsort((edges[:,:,2],edges[:,:,1],edges[:,:,0]),axis=1)
    coordinates=np.take_along_axis(edges,swap[:,:,None],axis=1).reshape(-1,6)
    keys=np.c_[np.repeat(planes,3,axis=0),coordinates].view('V40').ravel()
    unique,counts=np.unique(keys,return_counts=True)
    boundary=unique[counts!=2]
    if not len(boundary):
        raise ValueError('模型的平面沒有可核對的邊界')
    return boundary


def planar_corner_keys(points, offset):
    planes,corners=plane_coordinates(points,offset)
    return np.c_[np.repeat(planes,3,axis=0),corners.reshape(-1,3)].view('V28').ravel()


def merge_boundary_segments(boundary):
    """Canonicalize collinear, subdivided boundary edges within each plane."""
    records=boundary.view('<i4').reshape(-1,10).astype('<i8')
    start,end=records[:,4:7],records[:,7:10]
    direction=end-start
    length=np.gcd.reduce(direction,axis=1)
    keep=length>0
    if not keep.any():
        raise ValueError('模型邊界小於可核對的座標精度')
    start,end,direction=start[keep],end[keep],direction[keep]//length[keep,None]
    key=np.c_[records[keep,:4],direction,np.cross(start,direction)].view('V80').ravel()
    axis=np.argmax(direction!=0,axis=1)
    row=np.arange(len(axis))
    first,last=start[row,axis],end[row,axis]
    order=np.lexsort((first,key))
    key=key[order].view('<i8').reshape(-1,10)
    first,last=first[order],last[order]
    # Most edges are distinct lines. Only their boundaries need a Python merge.
    same=np.all(key[1:]==key[:-1],axis=1)
    if not same.any():
        return np.unique(np.c_[key,first,last].view('V96').ravel())
    groups=np.r_[0,np.flatnonzero(~same)+1,len(key)]
    isolated=np.flatnonzero(np.diff(groups)==1)
    remaining=[]
    for sequential in np.flatnonzero(np.diff(groups)>1):
        begin,end=groups[sequential:sequential+2]
        low,high=first[begin],last[begin]
        prefix=key[begin].tolist()
        for index in range(begin+1,end):
            if first[index]<=high:
                high=max(high,last[index])
            else:
                remaining.append([*prefix,low,high]);low,high=first[index],last[index]
        remaining.append([*prefix,low,high])
    single=groups[isolated]
    combined=np.concatenate((np.c_[key[single],first[single],last[single]],np.asarray(remaining,dtype='<i8')))
    return np.unique(combined.view('V96').ravel())


def interpolate_edge_uv(point, corners, uv):
    """Find one UV value on old triangle edges in the same quantized plane."""
    if not len(corners):
        return None
    start=corners.astype('f8')
    direction=start[:,[1,2,0]]-start
    relative=point-start
    length=np.sum(direction*direction,axis=2)
    dot=np.sum(relative*direction,axis=2)
    on_edge=(dot>0)&(dot<length)&np.all(np.cross(relative,direction)==0,axis=2)
    if not on_edge.any():
        return None
    alpha=(dot[on_edge]/length[on_edge])[:,None]
    values=uv[on_edge]+alpha*(uv[:,[1,2,0]][on_edge]-uv[on_edge])
    if np.max(np.abs(values-values[0]))>1e-5:
        raise ValueError('重疊的 D5 邊界有不同 UV')
    return values[0]


def subdivided_uv(missing, batches, offset, cache):
    if 'planes' not in cache:
        cache['planes']=[(*plane_coordinates(points,offset),uv) for points,uv in batches]
        cache['work']=0
    for raw in missing:
        key=raw.tobytes()
        if key in cache:
            continue
        plane,point=np.split(np.frombuffer(key,dtype='<i4'),[4])
        options=[]
        for planes,corners,uv in cache['planes']:
            cache['work']+=len(planes)
            if cache['work']>5_000_000:
                raise ValueError('待內插的面角超出可核對範圍')
            same_plane=np.all(planes==plane,axis=1)
            if same_plane.any():
                current=interpolate_edge_uv(point,corners[same_plane],uv[same_plane])
                if current is not None:options.append(current)
        if not options or np.max(np.abs(np.asarray(options)-options[0]))>1e-5:
            raise ValueError('新增的邊界面角找不到唯一的 D5 UV')
        cache[key]=options[0]
    return np.asarray([cache[raw.tobytes()] for raw in missing])


def mesh_chunks(bpy, document):
    for obj in bpy.context.view_layer.objects:
        if obj.type!='MESH' or obj.get('ingetrazo_doc')!=str(document):
            continue
        mesh=obj.data
        if not mesh.polygons:
            continue
        mesh.calc_loop_triangles()
        triangles=mesh.loop_triangles
        positions=np.empty((len(mesh.vertices),3),'f4')
        mesh.vertices.foreach_get('co',positions.ravel())
        matrix=np.asarray(obj.matrix_world,dtype='f8')
        positions=positions@matrix[:3,:3].T+matrix[:3,3]
        indices=np.empty((len(triangles),3),'i4')
        loops=np.empty_like(indices)
        slots=np.empty(len(triangles),'i4')
        triangles.foreach_get('vertices',indices.ravel())
        triangles.foreach_get('loops',loops.ravel())
        triangles.foreach_get('material_index',slots)
        for index in np.unique(slots):
            mat=mesh.materials[index] if index<len(mesh.materials) else None
            if mat is None:
                name=DEFAULT
            else:
                name=mat.get('bridge_named_target') or mat.name
                if not mat.get('bridge_named_target') and name in ('IngeTrazo default','IngeTrazo por defecto'):
                    name=DEFAULT
            mask=slots==index
            yield name, mesh, mat, positions[indices[mask]], loops[mask]


def record_candidates(source, destination, evidence, method):
    signatures=defaultdict(list)
    for name,keys in source.items():
        signatures[sha256(keys.tobytes()).digest()].append(name)
    for name,keys in destination.items():
        for candidate in signatures.get(sha256(keys.tobytes()).digest(),()):
            if (name==DEFAULT)!=(candidate==DEFAULT):
                continue
            if candidate not in evidence[name] and np.array_equal(keys,source[candidate]):
                evidence[name][candidate]=method


def resolve_candidates(source_names, destination_names, candidates):
    issues={}
    mapping={}
    reverse=defaultdict(list)
    for name in destination_names:
        alias = '材料'+name[1:] if re.fullmatch(r'\*[0-9]+',name) else name
        possible=candidates.get(name,{})
        named=possible.keys() & {name,alias}
        choices=sorted(named or possible.keys())
        if len(choices)!=1:
            issues[name]='面位置找不到完整對應' if not choices else '相同位置有多個 D5 材質候選（'+'、'.join(choices)+'）'
            continue
        old=choices[0]
        mapping[name]=old
        reverse[old].append(name)
    for old,names in reverse.items():
        if len(names)>1:
            for name in names:
                mapping.pop(name)
                issues[name]=f'同一款 D5 材質也對應其他 IngeTrazo 材質（{old}）'
    for name in sorted(set(source_names)-set(mapping.values())):
        issues.setdefault('D5 '+name,'未對應到 IngeTrazo 的使用面')
    return mapping,issues


def verify_named_grids(d5_points, igz_points, unresolved, candidates):
    """Try independent half-cell shifts with full triangle equality by name."""
    offsets=((.5,0.,0.),(0.,.5,0.),(0.,0.,.5),(.5,.5,0.),(.5,0.,.5),(0.,.5,.5))
    for name in unresolved:
        source_names={name}
        if re.fullmatch(r'\*[0-9]+',name):source_names.add('材料'+name[1:])
        source_names=(source_names & d5_points.keys())-candidates.get(name,{}).keys()
        if not source_names or name not in igz_points:
            continue
        current=igz_points[name]
        pending={old:d5_points[old] for old in source_names}
        for offset in offsets:
            signature=np.unique(np.concatenate([triangle_keys(points,offset)[0] for points in current]))
            for old,batches in tuple(pending.items()):
                check=np.unique(np.concatenate([triangle_keys(points,offset)[0] for points in batches]))
                if np.array_equal(signature,check):
                    candidates[name][old]=(0,offset)
                    pending.pop(old)
            if not pending:
                break


def unique_triangle_index(keys):
    order=np.argsort(keys,kind='stable')
    sorted_keys=keys[order]
    if not len(order):return sorted_keys,order
    boundary=sorted_keys[1:]!=sorted_keys[:-1]
    single=np.r_[True,boundary]&np.r_[boundary,True]
    return sorted_keys[single],order[single]


def pair_nearby_triangles(source,destination):
    """Use several grids but prove a unique, close match for every triangle."""
    if not len(source) or len(source)!=len(destination):
        return None
    count=len(source)
    source_for=np.full(count,-1,dtype=np.intp)
    destination_for=source_for.copy()
    source_order=np.empty((count,3),dtype=np.intp)
    destination_order=source_order.copy()
    for offset in product((0.,.5),repeat=3):
        a,va=triangle_keys(source,offset)
        b,vb=triangle_keys(destination,offset)
        sk,si=unique_triangle_index(a)
        dk,di=unique_triangle_index(b)
        if not sk.size or not dk.size:
            continue
        match=np.minimum(np.searchsorted(sk,dk),len(sk)-1)
        found=sk[match]==dk
        i,j=si[match[found]],di[found]
        left=np.take_along_axis(source[i],va[i,:,None],axis=1)
        right=np.take_along_axis(destination[j],vb[j,:,None],axis=1)
        close=np.max(np.linalg.norm(left-right,axis=2),axis=1)<=STEP/4
        i,j=i[close],j[close]
        if np.any((source_for[j]>=0)&(source_for[j]!=i)) or np.any((destination_for[i]>=0)&(destination_for[i]!=j)):
            return None
        new=source_for[j]<0
        i,j=i[new],j[new]
        source_for[j],destination_for[i]=i,j
        source_order[j],destination_order[j]=va[i],vb[j]
    if np.any(source_for<0):
        return None
    return source_for,source_order,destination_order


def distinct_triangles(points):
    """Collapse exact duplicates only, independent of triangle winding."""
    order=np.lexsort((points[:,:,2],points[:,:,1],points[:,:,0]),axis=1)
    sorted_points=np.take_along_axis(points,order[:,:,None],axis=1).astype('<f8',copy=False)
    sorted_points[sorted_points==0]=0.0
    keys=np.ascontiguousarray(sorted_points).reshape(-1,9).view('V72').ravel()
    _,keep,alias=np.unique(keys,return_index=True,return_inverse=True)
    return sorted_points[keep],keep,alias,order


def pair_distinct_triangles(src,dst):
    a,ak,ai,ao=distinct_triangles(src)
    b,_,bi,bo=distinct_triangles(dst)
    counts=(len(a),len(b))
    if counts==(len(src),len(dst)) or counts[0]!=counts[1]:
        return None,counts
    proof=pair_nearby_triangles(a,b)
    if proof is None:
        return None,counts
    source_for,source_order,destination_order=proof
    source_for_raw=ak[source_for[bi]]
    source_corner=np.take_along_axis(ao[source_for_raw],source_order[bi],axis=1)
    destination_corner=np.take_along_axis(bo,destination_order[bi],axis=1)
    repeats=(ak[ai],ao) if len(a)!=len(src) else None
    return (source_for_raw,source_corner,destination_corner,repeats),counts


def verify_nearby_named_faces(d5,igz,issues,candidates,d5_counts,igz_counts):
    results={}
    distinct_counts={}
    for name in issues:
        if name not in igz:
            continue
        preferred='材料'+name[1:] if re.fullmatch(r'\*[0-9]+',name) else name
        others={name,preferred}&d5.keys()
        for old in sorted(others-candidates.get(name,{}).keys()):
            source=np.concatenate(d5[old]);destination=np.concatenate(igz[name])
            raw_equal=d5_counts[old]==igz_counts[name]
            proof=pair_nearby_triangles(source,destination) if raw_equal else None
            if proof is not None:
                candidates[name][old]=(3,None)
                results[name,old]=(*proof,None)
                continue
            proof,counts=pair_distinct_triangles(source,destination)
            distinct_counts.setdefault(name,{})[old]={'d5_distinct_triangles':counts[0],
                                                        'igz_distinct_triangles':counts[1]}
            if proof is not None:
                candidates[name][old]=(4,None)
                results[name,old]=proof
    return results,distinct_counts


def find_matches(source, destination):
    """Require complete geometric equality and unique material assignments."""
    candidates=defaultdict(dict)
    record_candidates(source,destination,candidates,(False,0.0))
    mapping,issues=resolve_candidates(source,destination,candidates)
    if issues:
        raise RecoveryMismatch(issues,matched=mapping)
    return mapping


def combined(rows):
    return {name:np.unique(np.concatenate(parts)) for name,parts in rows.items()}


def nondegenerate(points):
    return np.linalg.norm(np.cross(points[:,1]-points[:,0],points[:,2]-points[:,0]),axis=1)>=1e-12


def match_surfaces(archive,bpy,document,textured,source_name,report=None,*,available=None,skp_names=(),d5_names=()):
    """Return a complete mapping and texture loop writes, before touching Blender."""
    rows=defaultdict(list)
    for name,points,uv in mesh_batches(archive,source_name):
        keep=nondegenerate(points)
        if keep.any():
            rows[name].append((points[keep],uv[keep] if uv is not None else None))
    objects=defaultdict(list)
    for name,mesh,mat,points,loops in mesh_chunks(bpy,document):
        keep=nondegenerate(points)
        if keep.any():
            objects[name].append((mesh,mat,points[keep],loops[keep]))
    if not rows or not objects:
        raise RecoveryMismatch({'模型':'沒有可核對的三角面'})
    d5_counts={name:sum(len(points) for points,_ in items) for name,items in rows.items()}
    model_counts={name:sum(len(points) for _,_,points,_ in items) for name,items in objects.items()}
    try:from .skp_material_names import name_candidates
    except ImportError:from skp_material_names import name_candidates
    name_matches,name_review=name_candidates(objects,skp_names,set(d5_names)&rows.keys()) if skp_names else ({},{})
    direct={name:old for name,old in name_matches.items() if old not in textured}
    reserved={old:name for name,old in name_matches.items()}
    settled=set(direct.values())
    geometry_rows={name:items for name,items in rows.items() if name not in settled}
    geometry_objects={name:items for name,items in objects.items() if name not in direct}
    candidates=defaultdict(dict)

    def resolve_geometry(proofs):
        for name,options in proofs.items():
            for old in tuple(options):
                if name_matches.get(name,old)!=old or reserved.get(old,name)!=name:
                    options.pop(old)
        return resolve_candidates(geometry_rows,geometry_objects,proofs)
    # Keep each material's own proof. A grid or a triangulation change can
    # affect one material while a different method verifies another.
    single_pass_best=0
    geometry_errors={}
    d5_points={name:[points for points,_ in items] for name,items in geometry_rows.items()}
    igz_points={name:[points for _,_,points,_ in items] for name,items in geometry_objects.items()}
    for offset in (0.0,0.5):
        src=combined({name:[triangle_keys(points,offset)[0] for points in items] for name,items in d5_points.items()})
        dst=combined({name:[triangle_keys(points,offset)[0] for points in items] for name,items in igz_points.items()})
        found=defaultdict(dict)
        record_candidates(src,dst,found,(0,offset))
        single_pass_best=max(single_pass_best,len(resolve_geometry(found)[0]))
        for name,options in found.items():
            for old,proof in options.items():candidates[name].setdefault(old,proof)
        mapping,issues=resolve_geometry(candidates)
        if not issues:
            break
    if issues:
        # Before the costlier boundary comparison, check per-axis rounding
        # for unresolved known names. Exact triangle signatures still apply.
        verify_named_grids(d5_points,igz_points,issues,candidates)
        mapping,issues=resolve_geometry(candidates)
    pairs={};distinct_counts={}
    if issues:
        pairs,distinct_counts=verify_nearby_named_faces(d5_points,igz_points,issues,candidates,d5_counts,model_counts)
        mapping,issues=resolve_geometry(candidates)
    if issues:
        for offset in (0.0,0.5):
            sides=[]
            for label,point_sets in (('D5 ',d5_points),('',igz_points)):
                boundaries={}
                for name,points in point_sets.items():
                    try:boundaries[name]=planar_boundary(points,offset)
                    except ValueError as exc:geometry_errors[label+name]=str(exc)
                sides.append(boundaries)
            src,dst=sides
            found=defaultdict(dict)
            record_candidates(src,dst,found,(1,offset))
            single_pass_best=max(single_pass_best,len(resolve_geometry(found)[0]))
            for name,options in found.items():
                for old,proof in options.items():candidates[name].setdefault(old,proof)
            mapping,issues=resolve_geometry(candidates)
            if not issues:
                break
            # Already mapped materials are only needed on the source side so
            # a second claim on an existing material is still reported.
            merged=[]
            for label,side in (('D5 ',src),('',{n:k for n,k in dst.items() if n in issues})):
                signatures={}
                for name,keys in side.items():
                    try:signatures[name]=merge_boundary_segments(keys)
                    except ValueError as exc:geometry_errors[label+name]=str(exc)
                merged.append(signatures)
            record_candidates(*merged,candidates,(2,offset))
            mapping,issues=resolve_geometry(candidates)
            if not issues:
                break
    for name,old in name_matches.items():
        if name not in direct and name not in mapping:
            issues[name]='材質名稱已確認，仍需核對貼圖位置'
            issues.pop('D5 '+old,None)
    mapping={**direct,**mapping}
    methods=('三角面','平面邊界','合併同一直線邊界','逐三角面座標核對','移除重複面後逐三角面核對')
    evidence={'d5_materials':len(rows),'igz_materials':len(objects),
              'd5_triangles':sum(d5_counts.values()),'igz_triangles':sum(model_counts.values()),
              'best_single_method_matched':single_pass_best,'geometry_errors':geometry_errors,
              'name_matches':name_matches,'name_review':name_review,
              'materials':{name:{'igz_triangles':count,
                         'same_name_d5_triangles':d5_counts.get(name),
                         'candidates':sorted(candidates[name]),
                         'igz_mesh_examples':sorted({mesh.name for mesh,_,_,_ in objects[name]})[:8],
                         **({'distinct_geometry':distinct_counts[name]} if name in distinct_counts else {}),
                         **({'d5_triangles':d5_counts[mapping[name]],
                             'method':'IGZ → SKP → D5A 材質名稱' if name in direct else methods[candidates[name][mapping[name]][0]],
                             'grid_shift_mm':None if name in direct else candidates[name][mapping[name]][1]}
                            if name in mapping else {})}
                           for name,count in model_counts.items()},'d5_material_triangles':d5_counts}
    if report is not None:
        report.update(evidence)
    partial=available is not None
    if issues and not partial:
        raise RecoveryMismatch(issues,matched=mapping,evidence=evidence)
    writes=defaultdict(list)
    confirmed={}
    for dest,old in mapping.items():
        if partial and old not in available and old != DEFAULT:
            issues[dest]=f'D5 材質「{old}」缺少可用的還原設定'
            continue
        if old in textured:
            try:
                if candidates[dest][old][0] in (3,4):
                    result=prepare_paired_uv(rows[old],objects[dest],pairs[dest,old]);interpolated=0
                else:
                    result,interpolated=prepare_material_uv(rows[old],objects[dest],*candidates[dest][old])
            except ValueError as exc:
                if not partial:
                    raise RecoveryMismatch({dest:str(exc)},matched=mapping,evidence=evidence) from exc
                issues[dest]=str(exc)
                continue
            for mesh,loops,uv in result:
                writes[mesh.as_pointer()].append((dest,mesh,loops,uv))
            if interpolated:
                evidence['materials'][dest]['interpolated_uv_corners']=interpolated
        confirmed[dest]=old

    rejected=set()
    for entries in writes.values():
        names,_,loops,uv=join_uv_entries(entries)
        repeated=loops[1:]==loops[:-1]
        conflict=repeated & np.any(np.abs(uv[1:]-uv[:-1])>1e-5,axis=1)
        if conflict.any():
            if not partial:
                raise RecoveryMismatch({entries[0][1].name:'同一面角有互相衝突的貼圖位置'},matched=mapping,evidence=evidence)
            rejected.update(names[:-1][conflict])
            rejected.update(names[1:][conflict])
    for name in rejected:
        confirmed.pop(name,None)
        issues[name]='同一網格面角有互相衝突的貼圖位置'
    prepared=[]
    for entries in writes.values():
        retained=[entry for entry in entries if entry[0] not in rejected]
        if retained:
            _,mesh,loops,uv=join_uv_entries(retained)
            prepared.append((mesh,loops,uv))
    if report is not None:
        report['issues']=issues
    return confirmed,prepared


def join_uv_entries(entries):
    names=np.concatenate([np.full(len(loops),name,dtype=object) for name,_,loops,_ in entries])
    loops=np.concatenate([entry[2] for entry in entries])
    uv=np.concatenate([entry[3] for entry in entries])
    order=np.argsort(loops,kind='stable')
    return names[order],entries[0][1],loops[order],uv[order]


def prepare_paired_uv(source,objects,proof):
    if any(uv is None for _,uv in source):
        raise ValueError('有貼圖但匯出網格缺少 UV')
    source_for,source_order,destination_order,repeats=proof
    uv=np.concatenate([values for _,values in source])
    if repeats is not None:
        representative,canonical_order=repeats
        canonical_uv=np.take_along_axis(uv,canonical_order[:,:,None],axis=1)
        if np.any(np.abs(canonical_uv-canonical_uv[representative])>1e-5):
            raise ValueError('D5 的重複三角面使用不同貼圖座標')
    selected=np.take_along_axis(uv[source_for],source_order[:,:,None],axis=1)
    result=[]
    start=0
    for mesh,_,_,loops in objects:
        end=start+len(loops)
        ordered=np.take_along_axis(loops,destination_order[start:end],axis=1)
        result.append((mesh,ordered.ravel(),selected[start:end].reshape(-1,2)))
        start=end
    return result


def prepare_material_uv(source,objects,planar,offset):
    keys=[]
    coordinates=[]
    for points,uv in source:
        if uv is None:
            raise ValueError('有貼圖但匯出網格缺少 UV')
        if planar:
            keys.append(planar_corner_keys(points,offset))
            coordinates.append(uv.reshape(-1,2))
        else:
            key,order=triangle_keys(points,offset)
            keys.append(key)
            coordinates.append(np.take_along_axis(uv,order[:,:,None],axis=1))
    keys=np.concatenate(keys)
    coordinates=np.concatenate(coordinates)
    order=np.argsort(keys,kind='stable')
    keys,coordinates=keys[order],coordinates[order]
    duplicate=keys[1:]==keys[:-1]
    if np.any(np.abs(coordinates[1:][duplicate]-coordinates[:-1][duplicate])>1e-5):
        raise ValueError('相同面角有不同 D5 UV')
    interpolation={}
    result=[]
    for mesh,_,points,loops in objects:
        if planar:
            key=planar_corner_keys(points,offset)
        else:
            key,order=triangle_keys(points,offset)
            loops=np.take_along_axis(loops,order,axis=1)
        indexes=np.minimum(np.searchsorted(keys,key),len(keys)-1)
        exact=keys[indexes]==key
        selected=coordinates[indexes]
        if not exact.all():
            if planar!=2:
                raise ValueError('找不到貼圖三角面的 UV')
            selected[~exact]=subdivided_uv(key[~exact],source,offset,interpolation)
        result.append((mesh,loops.ravel(),selected.reshape(-1,2)))
    return result,max(0,len(interpolation)-2)
