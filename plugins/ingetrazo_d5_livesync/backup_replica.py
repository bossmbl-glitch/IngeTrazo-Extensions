# SPDX-License-Identifier: GPL-3.0-or-later
"""Independent portable ZIP restore copies; failures never invalidate local points."""
import datetime as dt
import json
import os
import re
import shutil
import socket
import uuid
import zipfile
try:
    from . import bridge_backups as b
    from .fs_paths import Path
    from .project_transfer import MANIFEST,_unpack,recovery_files
    from .project_store import shared_marker
except ImportError:
    import bridge_backups as b
    from fs_paths import Path
    from project_transfer import MANIFEST,_unpack,recovery_files
    from project_store import shared_marker
SETTINGS='replica-settings.json'
STATUS='replica-status.json'


def retained(points):
    keep=set();ordinary=timer=0
    for name in sorted(points,key=lambda n:points[n].get('created_at',''),reverse=True):
        row=points[name]
        if row.get('pinned') or row.get('protected_slots'):keep.add(name);continue
        if 'interval' in (row.get('reasons') or []):timer+=1;retain=timer<=6
        else:ordinary+=1;retain=ordinary<=10
        if retain:keep.add(name)
    return keep


def save_settings(project,root):
    project,pid=b.project_info(project);root=Path(root).resolve() if root else None
    if root:
        if not root.is_dir():raise ValueError('請先選擇可存取的另一個備份資料夾')
        target=(root/'D5BridgeBackups'/pid).resolve()
        if target==project or target.is_relative_to(project) or project.is_relative_to(target):raise ValueError('另一處備份不能放在目前橋接資料夾裡')
    lease=b._lease(project)
    try:b.atomic_json(project/SETTINGS,{'root':str(root) if root else ''})
    finally:lease.close()


def copy_pending(project,own_lease=True,lease=None):
    project,pid=b.project_info(project)
    if not (project/SETTINGS).exists():return {'copied':0,'enabled':False}
    root=b.read_json(project/SETTINGS).get('root','')
    if not root:return {'copied':0,'enabled':False}
    if not own_lease and lease is None:raise RuntimeError('背景第二處備份缺少來源寫入鎖，拒絕複製')
    root=Path(root).resolve()
    if not root.is_dir():raise OSError('另一處備份位置離線；目前位置的備份仍保留')
    target=(root/'D5BridgeBackups'/pid).resolve()
    if target==project or target.is_relative_to(project) or project.is_relative_to(target):raise ValueError('另一處備份位置不安全')
    if own_lease:lease=b._lease(project)
    lock=None;temporary=None;check=None;token=uuid.uuid4().hex;owned=False
    try:
        if lease:lease.assert_owned()
        target.mkdir(parents=True,exist_ok=True);lock=target/'replica-write.lock'
        try:lock.mkdir()
        except FileExistsError:
            try:owner=b.read_json(lock/'owner.json')
            except (OSError,ValueError):owner={}
            raise FileExistsError('另一處備份被鎖定：電腦 '+str(owner.get('host') or '未知')+'，程序 '+str(owner.get('pid') or '未知')+'。請確認所有寫入者停止，再由管理者處理 '+str(lock)) from None
        owned=True
        b.atomic_json(lock/'owner.json',{'token':token,'host':socket.gethostname(),'pid':os.getpid(),'project_id':pid,'created_at':dt.datetime.now(dt.timezone.utc).isoformat()})
        indexfile=target/'replica-index.json'
        index=b.read_json(indexfile) if indexfile.exists() else {'project_id':pid,'points':{}}
        if index.get('project_id')!=pid or not isinstance(index.get('points'),dict):raise ValueError('另一處備份索引不符')
        points=index['points'];copied=0;rows=b.list_points(project);combined=dict(points)
        if any(not re.fullmatch(r'point-[A-Za-z0-9_-]+',n) for n in points):raise ValueError('備份索引含未知檔名，停止處理')
        for row in rows:
            if not row['valid']:continue
            b.io_yield()
            name=Path(row['path']).name
            if name in points:
                points[name]['pinned']=bool(points[name].get('pinned') or row.get('pinned'))
                points[name]['protected_slots']=sorted(set(points[name].get('protected_slots') or [])|set(row.get('protected_slots') or []))
            else:combined[name]=row
        eligible=retained(combined)
        material=None
        for row in rows:
            if not row['valid']:continue
            name=Path(row['path']).name
            if not re.fullmatch(r'point-[A-Za-z0-9_-]+',name):raise ValueError('歷史備份含未知名稱，保留原資料，不自動處理')
            if name not in eligible:continue
            archive=target/(name+'.zip')
            if name in points and archive.is_file():
                stamp=archive.stat();record=points[name]
                if record.get('zip_bytes')!=stamp.st_size or record.get('zip_mtime')!=stamp.st_mtime_ns:
                    if b.digest(archive)!=record.get('zip_sha256'):raise ValueError('另一處備份檔案已變更或損壞，保留證據不覆寫')
                    record.update(zip_bytes=stamp.st_size,zip_mtime=stamp.st_mtime_ns);b.atomic_json(indexfile,index)
                continue
            if lease:lease.assert_owned()
            point=Path(row['path']);b.verify_point(project,point)
            files={}
            for relative in ['backup.json']+[r['path'] for r in row['files']]:
                p=b.inside(point,relative);files[(Path(b.ROOT)/name/relative).as_posix()]={'bytes':p.stat().st_size,'sha256':b.digest(p)}
            if material is None:material=recovery_files(project)
            record={'format':2 if material else 1,'kind':'ingetrazo-bridge-transfer','plugin_version':b.VERSION,'project_id':pid,
                    'origin_directory':str(project),'current_point':name,'points':[name],'files':{**files,**material},'d5_included':False,'native_igz_included':False}
            marker=shared_marker(project)
            if marker:record['origin_storage_id']=marker['storage_id']
            check=target/('.verify-'+uuid.uuid4().hex)
            if archive.exists():
                # Adopt only an interrupted publication of this exact immutable pair.
                with zipfile.ZipFile(archive) as z:
                    prior=json.loads(z.read(MANIFEST))
                    prior_files=prior.get('files')
                    if (prior.get('points')!=[name] or not isinstance(prior_files,dict)
                            or {key:value for key,value in prior_files.items() if key.startswith(b.ROOT+'/')}!=files):
                        raise ValueError('目的地有未登記的同名檔案，保留不覆寫')
                _unpack(archive,check/pid)
                archive_sha=b.digest(archive)
            else:
                temporary=archive.with_name(archive.name+'.'+uuid.uuid4().hex+'.pending')
                with zipfile.ZipFile(temporary,'x',zipfile.ZIP_STORED,allowZip64=True) as z:
                    z.writestr(MANIFEST,json.dumps(record,ensure_ascii=False))
                    for relative in record['files']:
                        with b.inside(project,relative).open('rb') as src,z.open(relative,'w',force_zip64=True) as dst:
                            for chunk in iter(lambda:src.read(1024*1024),b''):dst.write(chunk);b.io_yield()
                _unpack(temporary,check/pid)
                with temporary.open('r+b') as stream:os.fsync(stream.fileno())
                archive_sha=b.digest(temporary)
                os.replace(temporary,archive);temporary=None
            shutil.rmtree(check);check=None
            points[name]={k:row.get(k) for k in ('created_at','pinned','protected_slots','reasons')}
            stamp=archive.stat();points[name].update(zip_bytes=stamp.st_size,zip_mtime=stamp.st_mtime_ns,zip_sha256=archive_sha)
            b.atomic_json(indexfile,index);copied+=1
        # Separate retention: six timer points plus ten other ordinary points.
        keep=retained(points)
        for name in list(points):
            if name in keep:continue
            if not re.fullmatch(r'point-[A-Za-z0-9_-]+',name):raise ValueError('備份索引含未知檔名，停止清理')
            (target/(name+'.zip')).unlink(missing_ok=True);del points[name]
        b.atomic_json(indexfile,index)
        skipped=sum(not row['valid'] for row in rows)
        result={'enabled':True,'copied':copied,'total':len(points),'path':str(target),'error':'','skipped_invalid':skipped,
                'warning':f'{skipped} 份損壞歷史點保留原處，未複製' if skipped else '', 'updated_at':dt.datetime.now(dt.timezone.utc).isoformat()}
        b.atomic_json(project/STATUS,result);return result
    finally:
        if temporary:temporary.unlink(missing_ok=True)
        if check:shutil.rmtree(check,ignore_errors=True)
        # Never remove a pre-existing lock that we did not create.
        if owned:
            try:
                if b.read_json(lock/'owner.json').get('token')==token:(lock/'owner.json').unlink();lock.rmdir()
            except (OSError,ValueError):pass
        if own_lease and lease:lease.close()
