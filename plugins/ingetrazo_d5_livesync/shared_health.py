# SPDX-License-Identifier: GPL-3.0-or-later
"""Receipt verification under the writer lock; no inference about D5 project."""
try:
    from . import bridge_backups as b
    from .project_store import ProjectLease,shared_marker
except ImportError:
    import bridge_backups as b
    from project_store import ProjectLease,shared_marker
HEALTH='shared-health.json'


def check_project(project,expected_id=None,full=False,lease=None,progress=None):
    own=lease is None
    if own:lease=ProjectLease(project).acquire()
    try:
        lease.assert_owned();marker=shared_marker(project,required=True)
        if expected_id and marker['storage_id']!=expected_id:raise ValueError('不是這個模型原先使用的共用資料，已停止')
        if progress:progress({'phase':'檢查目前模型與材質資料'})
        b.recover_deletions(project);b.recover_restore(project);b.recover_checkpoint(project)
        state=b.current_state(project)
        previous=b.inside(project,HEALTH)
        # A known failed history check must be resolved, never silently ignored.
        known=b.read_json(previous) if previous.exists() else {}
        full=full or bool(known.get('errors'))
        errors=[];count=0
        if full:
            rows=b.list_points(project);total=len(rows)
            for index,row in enumerate(rows):
                lease.assert_owned()
                if progress:progress({'phase':'完整檢查歷史備份','files':index,'total_files':total})
                try:b.verify_point(project,row['path'])
                except (OSError,ValueError,KeyError,TypeError):errors.append(row['path'])
                count+=1
            b.atomic_json(previous,{'errors':errors,'checked':count})
            if errors:raise ValueError(f'有 {len(errors)} 份歷史備份未通過檢查；原資料保留，請先處理再接手')
        return {'revision':state.get('revision'),'storage_id':marker['storage_id'],'history_checked':full,'history_count':count,
                'message':'目前資料完整，可接手；請自行確認開啟相符的 D5 專案。'+('歷史備份也已檢查。' if full else '歷史備份尚未在本次完整檢查。')}
    finally:
        if own:lease.close()
