# SPDX-License-Identifier: GPL-3.0-or-later
"""Explicit, verified project publication. No fallback or SDK identity rewrite."""
import copy
import datetime as dt
import os
try:from .fs_paths import Path
except ImportError:from fs_paths import Path
import shutil
import uuid
import time
try:from .fs_paths import check_runtime_root,file_error,utf16_length
except ImportError:from fs_paths import check_runtime_root,file_error,utf16_length
try:
    from . import bridge_backups as b
    from .project_store import ProjectLease,SHARED_MARKER,SHARED_LOCK,shared_marker,project_directory
    from .project_transfer import model_path
except ImportError:
    import bridge_backups as b
    from project_store import ProjectLease,SHARED_MARKER,SHARED_LOCK,shared_marker,project_directory
    from project_transfer import model_path

CONFIG='bridge_storage'
LOCAL_LINK='shared-location.json'


def scene_storage(scene,settings=None):
    try:from .light_data import KEY
    except ImportError:from light_data import KEY
    raw=(getattr(scene,'plugin_data',{}) or {}).get(KEY,{}) or {}
    cfg=raw.get(CONFIG)
    if cfg is None:return None
    if not isinstance(cfg,dict):raise ValueError('共用橋接設定損壞')
    cfg=copy.deepcopy(cfg)
    if settings is not None and cfg.get('storage_id'):
        override=settings.value('shared_root/'+cfg['storage_id'],'')
        if override:cfg['root']=str(override)
    return cfg


def resolve_project(scene,settings=None,create_local=True):
    try:from .light_data import KEY
    except ImportError:from light_data import KEY
    raw=(getattr(scene,'plugin_data',{}) or {}).get(KEY,{}) or {};pid=raw.get('bridge_project_id','')
    parent=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'IngeTrazoD5Bridge'
    cfg=scene_storage(scene,settings)
    if cfg is None and ((parent/'projects'/str(pid)/LOCAL_LINK).exists() or
                        (settings is not None and settings.value('project_shared/'+str(pid),''))):
        raise ValueError('此專案已指定共用配對；請開啟已儲存的 IGZ 或重新綁定共用位置，不使用舊本機資料')
    if cfg is None and not create_local:
        import re
        if not isinstance(pid,str) or not re.fullmatch('[0-9a-f]{32}',pid):raise ValueError('目前文件尚無橋接專案識別')
        return (parent/'projects'/pid).resolve()
    return project_directory(parent,pid,cfg)


def bind_existing(root,pid,expected_id=None,verify_history=False,progress=None):
    import re
    if not isinstance(pid,str) or not re.fullmatch('[0-9a-f]{32}',pid):raise ValueError('專案識別無效')
    root=Path(root).resolve()
    if not root.is_dir():raise ValueError('共用上層資料夾不存在或已離線')
    project=root/pid;check_runtime_root(project);marker=shared_marker(project,required=True)
    if expected_id and marker['storage_id']!=expected_id:raise ValueError('這不是文件原先指定的共用配對，拒絕切換識別')
    with_lease=ProjectLease(project).acquire()
    try:
        try:from .shared_health import check_project
        except ImportError:from shared_health import check_project
        check_project(project,expected_id,full=verify_history,lease=with_lease,progress=progress)
        return {'format':1,'project_id':pid,'root':str(root),'storage_id':marker['storage_id']}
    finally:with_lease.close()


def _raise_walk(error):raise error


def _source_files(source):
    for directory,dirs,files in os.walk(source,followlinks=False,onerror=_raise_walk):
        relative=Path(directory).relative_to(source)
        for name in dirs:
            if (Path(directory)/name).is_symlink():raise ValueError('來源含符號連結，拒絕猜測外部資料')
        for name in files:
            src=Path(directory)/name
            if relative==Path('.') and name=='worker.lock':continue
            if src.is_symlink():raise ValueError('來源含符號連結，拒絕猜測外部資料')
            yield src,relative/name


def _probe_destination(stage,source):
    paths=[relative for _,relative in _source_files(source)]
    # Include the forthcoming migration backup even if history was empty.
    paths.append(Path('bridge-backups')/'point-20000101T000000-00000000'/'scope-cache'/('scope-'+'0'*64+'.igz'))
    relative=max(paths,key=lambda p:utf16_length(str(stage/p)))
    probe=stage/relative;probe.parent.mkdir(parents=True,exist_ok=True)
    with probe.open('xb') as stream:stream.write(b'bridge-path-probe');stream.flush();os.fsync(stream.fileno())
    if probe.read_bytes()!=b'bridge-path-probe':raise OSError('共用路徑讀寫驗證失敗')
    probe.unlink()
    parent=probe.parent
    while parent!=stage:parent.rmdir();parent=parent.parent


def publish(source,root,progress=None):
    source,pid=b.project_info(source);root=Path(root).resolve()
    if not (source/b.STATE).is_file():raise ValueError('請先完整同步成功一次，確認橋接配對已保存，再設定共用位置')
    if not root.is_dir():raise ValueError('請先建立並選擇可存取的共用上層資料夾')
    target=root/pid
    check_runtime_root(target)
    if target.exists():raise ValueError('目的地已有專案資料；請使用「使用既有共用位置」，不會覆寫')
    if root==source or root.is_relative_to(source):raise ValueError('共用位置不能放在來源橋接資料夾內')
    if shared_marker(source):raise ValueError('目前已使用共用位置；不可再複製成另一套共用識別')
    if (source/LOCAL_LINK).exists():raise ValueError('原本機資料已交接到共用位置，請使用既有共用配對')
    lease=ProjectLease(source).acquire();container=None;phase='檢查來源配對'
    try:
        b.recover_deletions(source);b.recover_restore(source);b.recover_checkpoint(source)
        try:from .backup_service import finalize_jobs
        except ImportError:from backup_service import finalize_jobs
        finalize_jobs(source);b.current_state(source)
        if any(not row['valid'] for row in b.list_points(source,verify=True)):raise ValueError('原橋接資料有損壞備份，尚未搬移')
        phase='檢查目的地路徑與讀寫'
        container=root/('.s-'+uuid.uuid4().hex[:16]);container.mkdir();stage=container/pid;stage.mkdir()
        _probe_destination(stage,source)
        phase='建立遷移前保留點'
        b.create_point(source,['shared_location_migration'],pinned=True,force_new=True)
        # Reject links, preserve all ordinary evidence/history/settings, copy bytes
        # with SHA verification. Local source remains a complete rollback copy.
        phase='複製橋接檔案'
        files=[(src,relative,src.stat().st_size) for src,relative in _source_files(source)];total=sum(size for _,_,size in files);done=0;last=[0.]
        for index,(src,relative,size) in enumerate(files):
            def changed(copied):
                if progress and time.monotonic()-last[0]>=.1:
                    last[0]=time.monotonic();progress({'phase':phase,'files':index,'total_files':len(files),'bytes':done+copied,'total_bytes':total,'file':str(relative)})
            if progress:b.copy_verified(src,stage/relative,progress=changed)
            else:b.copy_verified(src,stage/relative)
            done+=size
            if progress:progress({'phase':phase,'files':index+1,'total_files':len(files),'bytes':done,'total_bytes':total})
        phase='驗證完整配對'
        if progress:progress({'phase':phase})
        marker={'format':1,'project_id':pid,'storage_id':uuid.uuid4().hex,
                'created_at':dt.datetime.now(dt.timezone.utc).isoformat(),'model_owners':[model_path(str(source)),model_path(str(target))]}
        b.atomic_json(stage/SHARED_MARKER,marker)
        def converted(state):
            if state.get('project_id')!=pid:raise ValueError('配對專案不符')
            state=copy.deepcopy(state);state['project_directory']=str(target);state['shared_storage_id']=marker['storage_id']
            state['transfer_model_owners']=sorted(set(state.get('transfer_model_owners',[])+marker['model_owners']))
            return state
        b.atomic_json(stage/b.STATE,converted(b.read_json(source/b.STATE)))
        for row in b.list_points(source,verify=True):
            point=stage/b.ROOT/Path(row['path']).name;manifest=b.read_json(point/'backup.json')
            state=converted(manifest['state']);manifest['state']=state;b.atomic_json(point/b.STATE,state)
            for record in manifest['files']:
                if record['path']==b.STATE:record.update(sha256=b.digest(point/b.STATE),bytes=(point/b.STATE).stat().st_size)
            b.atomic_json(point/'backup.json',manifest);b.verify_point(stage,point)
        b.current_state(stage)
        if target.exists():raise ValueError('目的地在複製期間已建立，保留雙方資料，未切換')
        # mkdir claim cannot overwrite another publisher's target. On Windows,
        # rename of a directory also rejects an existing destination.
        claim=root/(pid+'.publish-lock');claim.mkdir()
        phase='公布共用位置'
        try:
            if target.exists():raise ValueError('目的地已有資料，未切換')
            os.rename(stage,target)
        finally:claim.rmdir()
        config={'format':1,'project_id':pid,'root':str(root),'storage_id':marker['storage_id']}
        b.atomic_json(source/LOCAL_LINK,config)
        return config
    except OSError as exc:
        raise OSError(file_error(exc,phase)) from exc
    finally:
        if container:shutil.rmtree(container,ignore_errors=True)
        lease.close()
