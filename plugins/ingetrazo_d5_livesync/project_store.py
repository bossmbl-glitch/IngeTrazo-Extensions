# SPDX-License-Identifier: GPL-3.0-or-later
"""Persistent project identity, independent from disposable transport sessions."""
import json
import os
import re
import socket
import uuid
import datetime as dt
try:from .fs_paths import Path
except ImportError:from fs_paths import Path
try:from .fs_paths import check_runtime_root
except ImportError:from fs_paths import check_runtime_root

SHARED_MARKER='shared-project.json'
SHARED_LOCK='shared-write.lock'


class LeaseLost(RuntimeError):pass


def lock_info(directory):
    lock=Path(directory)/SHARED_LOCK
    if not lock.exists():return {'locked':False}
    try:
        data=json.loads((lock/'owner.json').read_text(encoding='utf-8'))
        return {'locked':True,**{k:data.get(k) for k in ('host','pid','created_at')}}
    except (OSError,ValueError):return {'locked':True,'host':'無法讀取占用資訊'}


def lock_message(directory):
    info=lock_info(directory)
    if not info['locked']:return '同一個專案正在另一個同步程序使用，請先停止那一個同步'
    return ('共用資料被鎖定：電腦 '+str(info.get('host') or '未知')+'，程序 '+str(info.get('pid') or '未知')+
        '。可能正在使用，也可能是中斷後留下的鎖。請確認所有電腦停止後再處理，不會自動搶鎖。')


def shared_marker(directory,required=False):
    path=Path(directory)/SHARED_MARKER
    try:data=json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        if required:raise ValueError('共用橋接資料不存在或已離線；不會建立新的識別') from None
        return None
    if (not isinstance(data,dict) or data.get('format')!=1 or data.get('project_id')!=Path(directory).name
            or not re.fullmatch('[0-9a-f]{32}',data.get('storage_id',''))
            or not isinstance(data.get('model_owners'),list)
            or any(not isinstance(p,str) or not p for p in data['model_owners'])):
        raise ValueError('共用橋接資料識別損壞，已停止')
    return data


def project_directory(parent, project_id,storage=None):
    if not isinstance(project_id, str) or not re.fullmatch(r'[0-9a-f]{32}', project_id):
        raise ValueError('同步專案識別無效，請重新建立關聯')
    if storage is not None:
        if (not isinstance(storage,dict) or storage.get('format')!=1 or storage.get('project_id')!=project_id
                or not isinstance(storage.get('root'),str) or not Path(storage['root']).is_absolute()
                or not re.fullmatch('[0-9a-f]{32}',storage.get('storage_id',''))):
            raise ValueError('專案的共用橋接設定無效，請重新指定位置')
        directory=Path(storage['root'])/project_id
        check_runtime_root(directory)
        marker=shared_marker(directory,required=True)
        if marker['storage_id']!=storage['storage_id']:raise ValueError('共用位置不是原本的橋接資料，已停止以保護材質')
        return directory.resolve()
    directory=Path(parent)/'projects'/project_id
    directory.mkdir(parents=True,exist_ok=True)
    return directory


class ProjectLease:
    """OS lock releases after a crash. Never allow two workers to save one blend."""
    def __init__(self,directory):
        self.path=Path(directory)/'worker.lock';self.stream=None;self.shared=None;self.token=None
    def acquire(self):
        self.shared=shared_marker(self.path.parent)
        self.stream=self.path.open('a+b');self.stream.seek(0)
        if self.path.stat().st_size==0:self.stream.write(b'0');self.stream.flush()
        self.stream.seek(0)
        try:
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(self.stream.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(self.stream.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:
            self.stream.close();self.stream=None
            raise RuntimeError(lock_message(self.path.parent)) from None
        if self.shared:
            lock=self.path.parent/SHARED_LOCK
            try:lock.mkdir()
            except FileExistsError:
                self.stream.close();self.stream=None
                raise RuntimeError('其他電腦／中斷鎖：'+lock_message(self.path.parent)) from None
            self.token=uuid.uuid4().hex
            try:
                (lock/'owner.json').write_text(json.dumps({'token':self.token,'host':socket.gethostname(),
                    'pid':os.getpid(),'storage_id':self.shared['storage_id'],'created_at':dt.datetime.now(dt.timezone.utc).isoformat()},ensure_ascii=False),encoding='utf-8')
            except BaseException:
                self.close();raise
        return self
    def assert_owned(self):
        if not self.shared:return
        try:
            marker=shared_marker(self.path.parent,required=True)
            owner=json.loads((self.path.parent/SHARED_LOCK/'owner.json').read_text(encoding='utf-8'))
            if (marker['storage_id']!=self.shared['storage_id'] or owner.get('token')!=self.token
                    or owner.get('storage_id')!=self.shared['storage_id']):raise ValueError('lock changed')
        except (OSError,ValueError,TypeError) as exc:
            raise LeaseLost('共用位置已離線或寫入鎖已失效，同步停止；不會改用本機新識別') from exc
    def close(self):
        if self.stream:
            if self.shared and self.token:
                lock=self.path.parent/SHARED_LOCK
                try:
                    owner=json.loads((lock/'owner.json').read_text(encoding='utf-8'))
                    if owner.get('token')==self.token:(lock/'owner.json').unlink();lock.rmdir()
                except (OSError,ValueError,TypeError):pass
            self.stream.close();self.stream=None


def checkpoint(bpy, path,before_install=None):
    """Atomic snapshot AFTER Sync assigns IDs; keep the D5 source path unchanged."""
    path=Path(path);pending=path.with_name('bridge.checkpoint.blend')
    pending.unlink(missing_ok=True)
    result = bpy.ops.wm.save_as_mainfile(filepath=str(pending),copy=True,check_existing=False,
                                        compress=False,relative_remap=False)
    if result != {'FINISHED'} or not pending.is_file():
        raise RuntimeError('同步已傳送，但橋接識別資料未能保存；原橋接檔保留')
    if before_install is not None:before_install(pending)
    os.replace(pending,path)
    # Blender backup files, if any, belong solely to this private checkpoint.
    pending.with_suffix('.blend1').unlink(missing_ok=True)


def material_ids(bpy):
    """Our own membership keys survive .blend reload; SDK IDs stay in .d5."""
    import uuid
    ids=set()
    for material in bpy.data.materials:
        if not material.get('ingetrazo_doc'):continue
        key=material.get('bridge_material_id')
        if not key:
            key=uuid.uuid4().hex;material['bridge_material_id']=key
        ids.add(key)
    return ids


def read_material_ids(scene):
    try:return set(json.loads(scene.get('bridge_sent_material_ids','[]')))
    except (TypeError,ValueError):return set()
