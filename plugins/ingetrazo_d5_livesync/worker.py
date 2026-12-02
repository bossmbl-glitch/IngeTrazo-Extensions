# SPDX-License-Identifier: GPL-3.0-or-later
"""Run only in a dedicated Blender --background --factory-startup process."""
import sys
import os
import time
import shutil
import traceback
import json
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(line_buffering=True, write_through=True)

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vendor"))
from transport import read_json, write_json, windows_file_busy
from schedule import RetryGate
from layer_scope import compose, reconnect_key, reconnect_scope
from perf_diagnostics import PerfRecorder, REAPPLY_REPORTS
from motion_delta import DeltaRejected,PatchCache


def parent_alive(pid):
    if not pid:
        return True
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        api = ctypes.WinDLL("kernel32", use_last_error=True)
        api.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        api.OpenProcess.restype = wintypes.HANDLE
        api.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        api.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = api.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        code = wintypes.DWORD()
        try:
            return bool(api.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259
        finally:
            api.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def write_status_file(path,data,recorder):
    try:
        write_json(path,data)
        return True
    except OSError as exc:
        # A heartbeat publishes no new receipt. Keep the last valid status and
        # try again on the next idle heartbeat instead of terminating Blender.
        # All command/ack/checkpoint writes still fail after bounded retries.
        if data.get('phase')!='idle' or not windows_file_busy(exc):raise
        recorder.event('status_write_deferred',phase='idle',
                       acknowledged_revision=data.get('acknowledged_revision'),
                       winerror=getattr(exc,'winerror',None),error=str(exc))
        print('BRIDGE_STATUS_WRITE_DEFERRED '+str(exc),flush=True)
        return False


def main(directory):
    import bpy
    from incremental import IncrementalImporter
    from d5_adapter import D5Adapter
    directory = Path(directory).resolve()
    owner = read_json(directory / "owner.json", {})
    config = read_json(directory / "config.json", {})
    if owner.get("plugin") != "ingetrazo_d5_livesync":
        raise RuntimeError("拒絕開啟不屬於此橋接器的工作目錄")
    importer = None
    lease = None
    project = Path(config.get("project_directory", directory)).resolve()
    if not config.get('shared_storage'):project.mkdir(parents=True, exist_ok=True)
    bridge_file = project / "bridge.blend"
    model_file = project / "model.igz"
    ack = 0
    adapter = None
    phase = "starting"
    baseline = None
    saved = None
    material_optimization_backup = None
    last_metrics = {}
    backups=None;prepared=None;recovery_needed=False;confirmed_send=None
    recorder=PerfRecorder(directory)
    def status(state, message, **extra):
        nonlocal phase
        previous_phase=phase
        phase = state
        if extra.get('bridge_backup_warning'):message+='；本輪還原點備份未完成，後續更新會先重試備份'
        data = {"phase": state, "message": message, "updated_at": time.time(),
                "worker_pid": os.getpid(), "acknowledged_revision": ack,
                "scope_baseline_ready": baseline is not None, **extra}
        if not write_status_file(directory / "status.json", data,recorder):return data
        if state!='idle' or previous_phase!=state:
            recorder.event('phase',phase=state,message=message,revision=extra.get('revision',extra.get('processing_revision')),acknowledged_revision=ack)
        # status.json retains metrics; avoid printing them again every 3 sec.
        printable=data if state!='idle' else {k:data[k] for k in ('phase','message','updated_at','worker_pid','acknowledged_revision','scope_baseline_ready')}
        print("BRIDGE_STATUS " + json.dumps(printable, ensure_ascii=False), flush=True)
        return data
    try:
        status("starting", "背景 Blender 正在載入官方 D5 LiveSync")
        from project_store import ProjectLease, LeaseLost, checkpoint, material_ids,shared_marker
        if config.get('shared_storage'):
            marker=shared_marker(project,required=True)
            if marker['storage_id']!=config['shared_storage'].get('storage_id'):raise ValueError('共用橋接識別不同，已停止')
        lease = ProjectLease(project).acquire()
        lease.assert_owned()
        if config.get('shared_storage'):
            from shared_health import check_project
            status('starting','正在檢查共用模型與材質資料')
            check_project(project,config['shared_storage']['storage_id'],lease=lease)
        from bridge_backups import (bootstrap_state,create_point,digest,prepare_checkpoint,
                                    recover_checkpoint,recover_restore,recover_deletions,finish_checkpoint,file_stamp,VERSION)
        recover_deletions(project)
        recover_restore(project)
        recover_checkpoint(project)
        addon = None
        restored = bridge_file.exists()
        if restored:
            # Register SDK RNA properties before loading the saved IDs.
            import addon_utils
            addon = addon_utils.enable("d5_export", default_set=True, persistent=False)
            if addon is None:
                raise RuntimeError("找不到官方 D5 LiveSync for Blender")
            bpy.ops.wm.open_mainfile(filepath=str(bridge_file), load_ui=False)
            expected = config.get("project_id")
            if expected and bpy.context.scene.get("bridge_project_id") != expected:
                raise RuntimeError("橋接檔的專案識別不一致，已停止以保護原關聯")
        from material_recovery import (MaterialRecovery, PROFILE_MARKER, public_scene_confirmed,
                                       recovery_configured)
        from recovery_matching import RecoveryMismatch
        from recovery_diagnostics import MATCH_FILE,match_report
        legacy_evidence={}
        allow_fallback = False
        reapply_timing = {}
        def report_recovery(stage,revision,**details):
            report=match_report(stage,config.get('project_id'),revision,**details)
            report['source_material_fallback_authorized']=allow_fallback
            report['timing'] = dict(reapply_timing)
            recorder.snapshot(MATCH_FILE,report)
            if explicit_reapply and stage in ('confirmed','confirmed_with_warnings','blocked','send_failed'):
                kind = 'confirmed' if stage.startswith('confirmed') else 'failed'
                try:
                    write_json(project / REAPPLY_REPORTS[kind],
                               {**report, 'session_id': directory.name, 'bridge_version': VERSION})
                except OSError as exc:
                    recorder.event('reapply_report_write_failed',revision=revision,error=str(exc))
        explicit_reapply = config.get("explicit_material_reapply") is True
        recorder.event("d5_material_recovery_setup", explicit=explicit_reapply,
                       configured=recovery_configured(project) if explicit_reapply else False)
        source_override = config.get("material_recovery_source_override") if config.get("shared_storage") else None
        load_started = time.perf_counter()
        try:
            recovery_materials = (MaterialRecovery.load(project, bpy.context.scene, required=True,
                                                       source_override=source_override, extended_channels=True)
                                  if explicit_reapply else None)
        except (OSError,ValueError,RuntimeError) as exc:
            report_recovery('blocked',None,message=str(exc),issues=getattr(exc,'issues',{}))
            raise
        if explicit_reapply:
            reapply_timing['read_d5a_seconds'] = time.perf_counter()-load_started
            recorder.event('d5a_materials_loaded',seconds=reapply_timing['read_d5a_seconds'])
        if recovery_materials is not None:
            from skp_material_names import CATALOG_FILE
            recovery_materials.skp_catalog=read_json(directory/CATALOG_FILE,{})
            allow_fallback = bool(getattr(recovery_materials, 'generic', False))
            recovery_materials.allow_public_test = (config.get("public_recovery_test") is True
                or (restored and public_scene_confirmed(bpy.context.scene, config.get("project_id"))))
            recovery_materials.check_ready_to_send()
            if recovery_materials.public:
                recorder.event("d5_public_material_test", unreadable_textures=len(recovery_materials.unavailable_textures))
            if config.get("compact_legacy_materials"):
                raise RuntimeError("舊案材質還原需保留已配對材質，請先關閉整理舊版重複材質")
        adapter = D5Adapter(config["d5_path"], addon=addon)
        adapter.material_recovery = recovery_materials
        if not explicit_reapply and bpy.context.scene.get(PROFILE_MARKER):
            # The model association is independent of the appearance archive.
            from material_recovery import PROFILE_NAME, read_profile
            source = bpy.context.scene.get('bridge_recovery_source_link')
            if recovery_configured(project):
                try:
                    configured_source, archive_hash, _ = read_profile(project / PROFILE_NAME)
                    if archive_hash == bpy.context.scene.get(PROFILE_MARKER):
                        source = configured_source
                except (OSError, ValueError):
                    recorder.event('legacy_source_link_unavailable')
            adapter.confirmed_recovery_source = str(source_override or source or '')
            adapter.confirmed_recovery_directory = project / PROFILE_NAME
        adapter.recorder=recorder
        adapter.detailed_log=bool(config.get('detailed_log',False))
        adapter.incremental_enabled = bool(config.get("incremental_d5", False))
        if not restored:
            # Only clear this worker's factory scene for a genuinely new project.
            for obj in list(bpy.data.objects):
                bpy.data.objects.remove(obj, do_unlink=True)
        bpy.context.scene["bridge_project_id"] = config.get("project_id", "legacy")
        baseline_name = bpy.context.scene.get('bridge_scope_baseline', '')
        if baseline_name:
            import re
            if not re.fullmatch(r'scope-[0-9a-f]{64}\.igz', baseline_name):
                raise RuntimeError('圖層基準識別不合法，已停止以保護原同步內容')
            baseline = project / 'scope-cache' / baseline_name
            if not baseline.is_file():
                raise RuntimeError('上次確認的圖層基準遺失；請還原 projects 完整備份，勿直接使用暫時不更新')
            if not bpy.context.scene.get('bridge_has_receipt'):
                raise RuntimeError('橋接檔沒有成功確認紀錄，請先保留檔案並選擇有效還原點')
            from layer_scope import Bundle,META
            prior=Bundle(baseline)
            try:prior_policy=prior.data.get(META,{}).get('policy',{})
            finally:prior.close()
            saved=bootstrap_state(project,baseline,{'plugin_version':'legacy','recorded_by':VERSION,
                'blender_version':bpy.app.version_string,'sdk_version':list(adapter.version),
                'revision':None,'layer_policy':prior_policy})
            if Path(saved['scope_file']).name!=baseline_name:raise RuntimeError('橋接檔與確認快照指標不符，請先還原有效配對')
            from project_transfer import rebind_model_owners
            rebound=rebind_model_owners(bpy.data,saved,model_file)
            if rebound:recorder.event('transfer_ownership_rebound',properties=rebound)
        importer = IncrementalImporter()
        importer.surface_recovery_key = (recovery_materials.surface_key if getattr(recovery_materials, 'generic', False)
                                         else bpy.context.scene.get('bridge_recovery_surface_version'))
        importer.keep_confirmed_recovery = not explicit_reapply
        from backup_service import BackupService
        backups=BackupService(project,lease=lease)
        from named_materials import MaterialConflict
        from schedule import RecoveryGate
        recovery=RecoveryGate();last_sdk_probe=0.
        last_heartbeat = 0
        initial = True
        retry = RetryGate()
        busy_started=None
        duplicate_cache={}
        patch_cache=PatchCache()
        while parent_alive(owner.get("parent_pid")):
            lease.assert_owned()
            control = read_json(directory / "control.json", {})
            if control.get("stop"):
                break
            backups.retry_jobs();backups.tick()
            last_metrics['backup_in_progress']=backups.pending or not backups.queue.empty()
            last_metrics['bridge_backup_warning']=backups.error
            if time.monotonic()-last_sdk_probe>=1.:
                try:
                    write_json(directory/'sdk-status.json',{'state':str(adapter.state()),'updated_at':time.time()})
                except Exception as exc:recorder.event('sdk_state_probe_failed',error=str(exc))
                last_sdk_probe=time.monotonic()
            latest = read_json(directory / "latest.json", {})
            revision = int(latest.get("revision", 0))
            if revision <= ack:
                if time.monotonic() - last_heartbeat > 3:
                    status("idle", "等待 IngeTrazo 下一次修改", **last_metrics)
                    last_heartbeat = time.monotonic()
                time.sleep(0.2)
                continue
            if control.get("paused") and revision > int(control.get("allowed_revision", 0)):
                time.sleep(0.2)
                continue
            new_retry_cycle=(retry.revision!=revision or retry.request_id!=control.get('retry_request',0))
            if not retry.ready(revision, time.monotonic(), control.get("retry_request", 0)):
                time.sleep(0.2)
                continue
            if new_retry_cycle:recovery.reset()
            try:
                with backups.guard:checkpoint_recovered=recover_checkpoint(project)
                if checkpoint_recovered:
                    from bridge_backups import current_state
                    baseline=project/current_state(project)['scope_file']
                    recorder.event('checkpoint_recovered',revision=revision)
                if recovery_needed:
                    ready=adapter.state()==adapter.sdk.D5RenderInProject and not adapter.busy()
                    if not recovery.check(ready,time.monotonic()):
                        if recovery.expired(time.monotonic()):
                            retry.failures=4
                            status('retry_wait','D5 連線狀態未恢復，已停止自動重試；請確認專案後按更新',processing_revision=revision)
                        elif time.monotonic()-last_heartbeat>3:
                            status('waiting_d5','同步失敗後等待 D5 專案穩定就緒；不重建模型',processing_revision=revision)
                            last_heartbeat=time.monotonic()
                        time.sleep(.2);continue
                    adapter.recover_connection();recovery_needed=False;recovery.reset()
                if adapter.busy():
                    if busy_started is None:busy_started=time.perf_counter()
                    if time.monotonic() - last_heartbeat > 3:
                        status("waiting_d5", "D5 正在渲染／更新；完成後自動重試")
                        last_heartbeat = time.monotonic()
                    time.sleep(0.5)
                    continue
                busy_wait_seconds=time.perf_counter()-busy_started if busy_started is not None else 0.
                busy_started=None
                if prepared is not None and prepared[0]==revision:
                    motion,local,visible,update_kind,scope,stats,started,composed_at,imported_at,duplicate_scan_seconds,initial_bridge_save_seconds,duplicate_report,source_key,reused_scope=prepared[1]
                    recorder.event('prepared_revision_reused',revision=revision,attempt=retry.failures+1)
                else:
                    motion=latest.get('kind')=='transforms'
                    local=latest.get('kind')=='partial'
                    visible=latest.get('kind')=='visibility'
                    update_kind='visibility' if visible else 'transforms' if motion else 'partial' if local else 'full'
                    filename = f"visibility-{revision:08d}.json" if visible else f"transforms-{revision:08d}.json" if motion else f"partial-{revision:08d}.igz" if local else f"snapshot-{revision:08d}.igz"
                    if latest.get("file") != filename:
                        raise RuntimeError("快照檔名或版本不一致")
                    started = time.perf_counter()
                    status("composing", f"正在合併第 {revision} 版圖層與材質", processing_revision=revision)
                    # Stable document path preserves importer object keys on reload;
                    # the source revision remains immutable until acknowledged.
                    pending = project / "model.igz.pending"
                    source_key = None
                    reused_scope = False
                    material_report = {}
                    if visible:
                        if initial or not baseline:raise DeltaRejected('尚無顯示更新基準')
                        from visibility_delta import prepare
                        visibility_scene,visibility_stats=prepare(baseline,read_json(directory/filename,{}),ack,pending,patch_cache)
                        scope={**last_metrics.get('layer_scope',{}),**visibility_stats}
                    elif motion:
                        if not config.get('fast_transforms') or initial or not baseline:raise DeltaRejected('尚無本連線的快速更新基準')
                        from motion_delta import prepare_patch,apply_placements
                        payload=read_json(directory/filename,{})
                        updates,motion_stats=prepare_patch(baseline,payload,ack,pending,cache=patch_cache)
                        scope={**last_metrics.get('layer_scope',{}),'d5_lights':motion_stats['d5_lights'],'d5_light_ids':motion_stats['d5_light_ids']}
                    elif local:
                        if not config.get('partial_updates') or initial or not baseline:raise DeltaRejected('尚無局部更新基準')
                        if config.get('compact_legacy_materials'):raise DeltaRejected('材質整理模式需完整同步')
                        from local_update import prepare_local
                        local_keys,local_stats=prepare_local(baseline,directory/filename,ack,pending,patch_cache)
                        scope={**last_metrics.get('layer_scope',{}),**local_stats}
                    else:
                        source = directory / filename
                        compact = bool(config.get('compact_legacy_materials', False))
                        decision = latest.get('sync_decision', {})
                        scope = None
                        if not compact:
                            source_key = reconnect_key(
                                source, latest, VERSION, bpy.app.version_string, adapter.version,
                                str(recovery_materials.source) if explicit_reapply else
                                getattr(adapter, 'confirmed_recovery_source', ''))
                            if initial and restored and not explicit_reapply and decision.get('reason') == 'first_full_sync':
                                scope = reconnect_scope(saved, source_key, baseline)
                        if scope is not None:
                            reused_scope = True
                            shutil.copyfile(baseline, pending)
                            recorder.event('confirmed_scope_reused', revision=revision)
                            latest['sync_decision'] = {**decision, 'reason': 'confirmed_scope_reused'}
                        else:
                            scope = compose(source, baseline, latest.get('layer_policy', {}), pending,
                                            lights=latest.get('d5_lights', []),
                                            light_layer_map=latest.get('d5_light_layers', {}),
                                            known_light_ids=latest.get('d5_light_ids', []),
                                            compact_legacy=compact, stable_names=True,
                                            material_report=material_report,stream_output=explicit_reapply)
                    recorder.event('scope_composed', revision=revision, seconds=time.perf_counter()-started)
                    if baseline is not None and bridge_file.exists():
                        backup_started = time.perf_counter()
                        reasons=[]
                        if not motion and not local and not visible:
                            if recovery_materials is not None and not bpy.context.scene.get(PROFILE_MARKER):
                                reasons.append("d5_material_recovery")
                            if (importer.surface_recovery_key
                                    and importer.surface_recovery_key != bpy.context.scene.get('bridge_recovery_surface_version')):
                                reasons.append("d5_surface_recovery")
                            for field,reason in [('visibility_migrated','visibility_upgrade'),('named_material_migrated','named_identity_upgrade'),('material_identity_migrated','identity_migration'),('material_policy_changed','layer_policy_change')]:
                                if scope.get(field):reasons.append(reason)
                        protected=backups.preserve(reasons)
                        if protected:recorder.event('bridge_pair_preserved',revision=revision,path=protected,reasons=reasons,
                                                    seconds=time.perf_counter()-backup_started)
                    if not motion and not visible:
                        recorder.snapshot('material-conflicts.json',{})
                        if 'materials' not in material_report:
                            from layer_scope import Bundle
                            report_bundle=Bundle(pending)
                            try:
                                material_report['materials'] = report_bundle.data.get('_bridge_layer_scope',{}).get('named_materials_v1',{})
                            finally:
                                report_bundle.close()
                        recorder.snapshot('named-materials-latest.json',{'revision':revision,'confirmed':False,
                                          **material_report,'source_changes':scope.get('named_material_changes',[])})
                    composed_at = time.perf_counter()
                    status('updating_visibility' if visible else 'transforming' if motion else 'updating_local' if local else 'importing',
                           f'正在套用第 {revision} 版圖層顯示' if visible else f'Blender 正在套用第 {revision} 版位置更新' if motion else f'Blender 正在局部更新第 {revision} 版群組／材質' if local else '已核對本案來源，沿用上次確認的橋接模型' if reused_scope else f"Blender 正在匯入第 {revision} 版模型",processing_revision=revision)
                    # This worker owns its imported collections. Reset visibility so
                    # a previously hidden IngeTrazo tag can become visible again.
                    if visible:
                        from visibility import apply_visibility
                        stats={**last_metrics.get('stats',{}),'meshes_built':0,'blocks_decoded':0,'blocks_reused':0,
                               'visibility_objects':apply_visibility(bpy.data,visibility_scene,str(model_file)),'importer_skipped':True,'parse_seconds':0.,'build_seconds':0.}
                        os.replace(pending,model_file)
                    elif motion:
                        apply_placements(bpy,updates,model_file)
                        os.replace(pending,model_file)
                        stats={**last_metrics.get('stats',{}),'meshes_built':0,'blocks_decoded':0,'blocks_reused':0,
                               'parse_seconds':0.,'build_seconds':0.,'importer_skipped':True,'placement_groups_updated':len(updates)}
                    elif local:
                        from local_importer import load_local
                        os.replace(pending,model_file)
                        stats=load_local(importer,bpy.context,str(model_file),local_keys,patch_cache.document)
                    elif reused_scope:
                        os.replace(pending, model_file)
                        stats = {**saved['reconnect_snapshot'].get('model_counts', {}),
                                 'importer_skipped': True, 'confirmed_scope_reused': True,
                                 'meshes_built': 0, 'blocks_decoded': 0,
                                 'parse_seconds': 0., 'build_seconds': 0.}
                    else:
                        os.replace(pending,model_file)
                        for collection in bpy.data.collections:
                            if collection.get("ingetrazo_doc") == str(model_file):
                                collection.hide_viewport = False
                                collection.hide_render = False
                        stats = importer.load(bpy.context, str(model_file))
                    bpy.context.view_layer.update()
                    if recovery_materials is not None and not motion and not visible:
                        if getattr(recovery_materials,'generic',False):
                            legacy_evidence={}
                            report_recovery('checking',revision)
                            if config.get('skp_catalog_pending') and not recovery_materials.skp_catalog:
                                wait_started = time.monotonic()
                                status('importing','IGZ 已準備好，正在等原 SKP 面索引完成',
                                       processing_revision=revision,recovery_stage='materials')
                                while not recovery_materials.skp_catalog:
                                    lease.assert_owned()
                                    if read_json(directory/'control.json',{}).get('stop') or not parent_alive(owner.get('parent_pid')):
                                        raise RuntimeError('已停止舊案材質移轉')
                                    if time.monotonic() - wait_started > 1800:
                                        raise RuntimeError('原 SKP 面索引未產生，請查看原檔讀取診斷')
                                    time.sleep(.25)
                                    recovery_materials.skp_catalog = read_json(directory/CATALOG_FILE,{})
                                reapply_timing['remaining_skp_wait_seconds'] = time.monotonic()-wait_started
                            if source_key:
                                recovery_materials.surface_resume = (project/'material-face-resume.sqlite3',source_key)
                            recovery_started = time.perf_counter()
                            status('importing', '正在建立原 SKP 與 D5A 的面索引',
                                   processing_revision=revision, recovery_stage='materials')
                            def surface_progress(checked, total):
                                lease.assert_owned()
                                status('importing', f'正在核對同位置的材質，已檢查 {checked:,}／{total:,} 個三角面',
                                       processing_revision=revision, recovery_triangles_checked=checked,
                                       recovery_triangles_total=total, recovery_stage='materials')
                            recovery_materials.surface_progress = surface_progress
                        stats["recovered_d5_materials"] = recovery_materials.apply(bpy, model_file)
                        if getattr(recovery_materials,'generic',False):
                            reapply_timing['surface_match_seconds'] = time.perf_counter()-recovery_started
                            recorder.event('surface_recovery_prepared', revision=revision, seconds=reapply_timing['surface_match_seconds'])
                            legacy_evidence={'matched':recovery_materials.matched_materials,
                                             'evidence':getattr(recovery_materials,'match_evidence',{}),
                                             'issues':recovery_materials.migration_issues}
                            report_recovery('matched_with_warnings' if legacy_evidence['issues'] else 'matched',revision,**legacy_evidence)
                        else:
                            legacy_evidence={'matched':{name:name for name in stats['recovered_d5_materials']}}
                        recorder.event("d5_material_recovery_applied", revision=revision, materials=stats["recovered_d5_materials"])
                        bpy.context.view_layer.update()
                    imported_at = time.perf_counter()
                    duplicate_started=time.perf_counter()
                    if motion or visible:
                        from motion_delta import refresh_report
                        duplicate_report=refresh_report(read_json(directory/'duplicate-models-latest.json',{}),bpy,revision)
                    elif config.get('duplicate_scan',True):
                        status('analyzing','正在辨識重複模型',processing_revision=revision)
                        try:
                            from duplicate_models import scan_duplicates
                            duplicate_report=scan_duplicates(bpy,cache=duplicate_cache)
                        except Exception as exc:
                            duplicate_report={'summary':{'complete':False},'errors':[str(exc)],'applied':False,'sdk_instancing_verified':False}
                    else:
                        duplicate_report={'enabled':False,'summary':{'disabled':True},'applied':False,'sdk_instancing_verified':False}
                    duplicate_report['revision']=revision
                    recorder.snapshot('duplicate-models-latest.json',duplicate_report)
                    duplicate_scan_seconds=time.perf_counter()-duplicate_started
                    recorder.event('duplicate_scan',revision=revision,summary=duplicate_report.get('summary'),errors=duplicate_report.get('errors',[]))
                    initial_save_started=time.perf_counter()
                    if initial and not restored:
                        bpy.ops.wm.save_as_mainfile(filepath=str(bridge_file), check_existing=False,
                                                   compress=False)
                    initial_bridge_save_seconds=time.perf_counter()-initial_save_started
                    prepared=(revision,(motion,local,visible,update_kind,scope,stats,started,composed_at,imported_at,duplicate_scan_seconds,initial_bridge_save_seconds,duplicate_report,source_key,reused_scope))
                if initial:
                    message = ("正在連接 D5。若 D5 詢問要替換哪個模型，請選之前從 SketchUp 匯入的既有模型。"
                               if recovery_materials is not None
                               else "官方 Sync 正在處理模型／材質並連接 D5；首次請選原專案與材質繼承")
                    status("connecting", message, processing_revision=revision)
                else:
                    status("sending", f"官方 D5 Sync 正在傳送第 {revision} 版", processing_revision=revision)
                adapter.perf_context={'revision':revision,'attempt':retry.failures+1,'update_kind':update_kind,
                                      'sync_decision':latest.get('sync_decision',{}),
                                      'source_payload_bytes':latest.get('bytes')}
                send_started=time.perf_counter()
                if confirmed_send is not None and confirmed_send[0]==revision:
                    _,receipt,sent_at,send_started=confirmed_send
                    recorder.event('sdk_receipt_reused',revision=revision,reason='checkpoint_retry_only')
                else:
                    lease.assert_owned()
                    receipt = adapter.send(initial=initial, lights=scope['d5_lights'],light_ids=scope['d5_light_ids'],force_full=latest.get('sync_decision',{}).get('reason')=='requested_full_update')
                    sent_at = time.perf_counter()
                    confirmed_send=(revision,receipt,sent_at,send_started)
                if getattr(recovery_materials, 'generic', False) and not motion and not visible:
                    legacy_evidence = {'matched': recovery_materials.matched_materials,
                                       'evidence': recovery_materials.match_evidence,
                                       'issues': recovery_materials.migration_issues}
                    stats['recovered_d5_materials'] = sorted(recovery_materials.matched_materials)
                status('checkpointing','正在保存本輪同步識別',processing_revision=revision)
                if explicit_reapply:
                    bpy.context.scene['bridge_recovery_source_link'] = str(recovery_materials.source)
                bpy.context.scene['bridge_has_receipt'] = True
                # SDK-generated IDs exist only after send. Persist them now, not
                # just in the pre-send file used by the old bridge.
                # The .blend pointer and immutable complete IGZ are one
                # recoverable checkpoint. Unconfirmed snapshots never become
                # the next hold baseline, including after process restart.
                scope_directory = project / 'scope-cache'
                scope_directory.mkdir(exist_ok=True)
                if reused_scope:
                    confirmed_name = baseline.name
                else:
                    confirmed_hash = patch_cache.sha256 if motion and patch_cache.sha256 else digest(model_file)
                    confirmed_name = 'scope-' + confirmed_hash + '.igz'
                confirmed_path = scope_directory / confirmed_name
                if not confirmed_path.exists():
                    confirmed_temp = scope_directory / (confirmed_name + '.pending')
                    shutil.copyfile(model_file, confirmed_temp)
                    os.replace(confirmed_temp, confirmed_path)
                bpy.context.scene['bridge_scope_baseline'] = confirmed_name
                bpy.context.scene['bridge_confirmed_revision']=revision
                checkpoint_metadata={'plugin_version':VERSION,'blender_version':bpy.app.version_string,
                    'sdk_version':list(adapter.version),'revision':revision,'session_id':directory.name,
                    'layer_policy':scope.get('layer_policy',{})}
                if source_key:
                    checkpoint_metadata['reconnect_snapshot'] = {
                        'key': source_key,
                        'model_counts': {k: stats[k] for k in ('objects','faces','components') if k in stats},
                        'scope': {k: v for k, v in scope.items()
                                  if k not in ('compose_detail','named_material_changes',
                                               'visibility_migrated','named_material_migrated',
                                               'material_identity_migrated','material_policy_changed')},
                    }
                if (recovery_materials is not None and recovery_materials.public
                        and public_scene_confirmed(bpy.context.scene, config.get('project_id'), confirmed_name)):
                    checkpoint_metadata['public_recovery_sha256'] = recovery_materials.archive_sha256
                checkpoint_prepared={}
                def prepare_saved(pending_blend):
                    checkpoint_prepared['state']=prepare_checkpoint(project,confirmed_path,checkpoint_metadata,pending_blend)
                    checkpoint_prepared['stamp']=file_stamp(pending_blend)
                with backups.guard:
                    lease.assert_owned()
                    checkpoint(bpy,bridge_file,before_install=prepare_saved)
                    finish_checkpoint(project,checkpoint_prepared['state'],checkpoint_prepared['stamp'])
                if recovery_materials is not None and not motion and not visible:
                    reapply_timing['d5_send_seconds'] = sent_at-send_started
                    report_recovery('confirmed_with_warnings' if legacy_evidence.get('issues') else 'confirmed',revision,**legacy_evidence)
                previous_baseline = baseline
                baseline = confirmed_path
                backups.tick()
                backup_warning=backups.error;confirmed_restore_point=None
                if not motion and not local and not visible and (config.get('fast_transforms') or config.get('partial_updates')):
                    try:patch_cache.prime(baseline,confirmed_name[6:-4])
                    except Exception as exc:
                        patch_cache=PatchCache()
                        recorder.event('motion_cache_unavailable',revision=revision,error=str(exc))
                # Keep current and previous confirmed copies. Orphans from a
                # failed send/checkpoint are never used as a baseline.
                for obsolete in scope_directory.glob('scope-*.igz'):
                    if obsolete not in (baseline, previous_baseline):
                        try:obsolete.unlink()
                        except OSError:pass
                checkpoint_seconds = time.perf_counter() - sent_at
                initial = False
                metrics = {"revision": revision, "import_seconds": imported_at - started,
                           "scope_compose_seconds": composed_at - started,
                           "blender_import_seconds": imported_at - composed_at,
                           "send_seconds": sent_at - send_started,
                           "duplicate_scan_seconds":duplicate_scan_seconds,
                           "initial_bridge_save_seconds":initial_bridge_save_seconds,
                           "checkpoint_seconds": checkpoint_seconds,
                           "material_optimization_backup": material_optimization_backup,
                           "bridge_confirmed_restore_point":confirmed_restore_point,
                           "bridge_backup_warning":backup_warning,
                           "backup_in_progress":backups.pending or not backups.queue.empty(),
                           "restored_bridge": restored,
                           "bridge_file": str(bridge_file),
                           "export_seconds": latest.get("export_seconds"),
                           "snapshot_filter_seconds": latest.get("snapshot_filter_seconds"),
                           "snapshot_serialize_seconds": latest.get("snapshot_serialize_seconds"),
                           "snapshot_validate_seconds": latest.get("snapshot_validate_seconds"),
                           "snapshot_to_send_seconds": time.time() - latest["published_at"],
                           "update_kind":update_kind,"sync_decision":latest.get('sync_decision',{}),
                           "source_fast_path":bool(motion or local or visible),"fast_transform_protocol":1 if (config.get('fast_transforms') or config.get('partial_updates')) else 0,
                           "visibility_protocol":1,
                           "partial_update_protocol":1 if config.get('partial_updates') else 0,
                           "model_sha256":confirmed_name[6:-4],
                           "fast_fallback_reason":latest.get('fast_fallback_reason',''),
                           "d5_busy_wait_seconds":busy_wait_seconds,
                           "stats": stats, "layer_scope": {k:v for k,v in scope.items()
                           if k not in ('d5_lights','d5_light_ids')}, **receipt}
                with (directory / "timings.jsonl").open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(metrics, ensure_ascii=False) + "\n")
                performance=receipt.get('performance',{})
                if performance:
                    performance['revision_confirmed']=True
                    performance['worker_timing']={key:metrics.get(key) for key in ('export_seconds','scope_compose_seconds','blender_import_seconds','duplicate_scan_seconds','initial_bridge_save_seconds','send_seconds','checkpoint_seconds','snapshot_to_send_seconds','d5_busy_wait_seconds')}
                    performance['compose_detail'] = scope.get('compose_detail', {})
                    performance['confirmed_scope_reused'] = reused_scope
                    performance['duplicate_models']=duplicate_report.get('summary',{})
                    performance['diagnostics_errors']=list(recorder.errors)
                    recorder.snapshot('performance-latest.json',performance)
                recorder.event('revision_confirmed',revision=revision,attempt=retry.failures+1,
                               export_seconds=metrics.get('export_seconds'),send_seconds=metrics['send_seconds'],
                               snapshot_to_send_seconds=metrics['snapshot_to_send_seconds'])
                last_metrics = metrics
                ack = revision;prepared=None;confirmed_send=None
                message=(f"第 {revision} 版與既有顯示相同，已確認追蹤基準" if receipt.get("sync_mode")=="lights_or_unchanged" else f"第 {revision} 版已由官方 Sync 成功傳送到 D5")
                if legacy_evidence.get('issues'):
                    metrics['legacy_material_warning_count']=len(legacy_evidence['issues'])
                    message+='，未還原的面已使用 IGZ 來源材質。'
                if explicit_reapply:
                    status("reapply_complete", "D5A 材質重新套用完成。"+message, **metrics)
                    return
                status("sent",message,**metrics)
                last_heartbeat = time.monotonic()
            except LeaseLost:
                raise
            except RecoveryMismatch as exc:
                report_recovery('blocked',revision,matched=exc.matched,issues=exc.issues,evidence=exc.evidence)
                raise
            except MaterialConflict as exc:
                if explicit_reapply:
                    raise
                retry.failures=4;prepared=None
                recorder.snapshot('material-conflicts.json',{'name':exc.material_name,'reason':exc.reason,'suggestion':exc.material_name+'－新版'})
                status('material_conflict',str(exc),processing_revision=revision)
            except DeltaRejected as exc:
                if explicit_reapply:
                    raise
                retry.failures=4
                recorder.event('fast_update_rejected',revision=revision,error=str(exc))
                status('need_full','快速更新條件不符，正在改用完整同步：'+str(exc),processing_revision=revision)
            except Exception as exc:
                traceback.print_exc()
                if recovery_materials is not None:
                    sent_or_confirming=phase in ('sending','connecting','checkpointing')
                    report_recovery('send_failed' if sent_or_confirming else 'blocked',revision,
                                    message=str(exc),**legacy_evidence)
                failed_performance=dict(getattr(adapter,'last_performance',{}))
                if failed_performance.get('revision')!=revision or failed_performance.get('attempt')!=retry.failures+1:
                    failed_performance={'revision':revision,'attempt':retry.failures+1,'success':False}
                failed_performance.update(revision_confirmed=False,worker_error=str(exc),failed_phase=phase)
                recorder.snapshot('performance-latest.json',failed_performance)
                recorder.event('revision_failed',revision=revision,attempt=retry.failures+1,phase=phase,error=str(exc))
                if explicit_reapply and (confirmed_send is None or retry.failures >= 3):
                    raise RuntimeError('D5A 重新套用未完成。請由「重新套用 D5A 材質」重新執行。'+str(exc)) from exc
                if phase in ('sending','connecting'):
                    recovery_needed=True;recovery.reset()
                retry.failed(time.monotonic())
                status("retry_wait" if retry.failures >= 4 else "retrying",
                       ("本版傳送失敗，按「更新」重試：" if retry.failures >= 4
                        else "本版傳送失敗，稍後自動重試：") + str(exc),
                       processing_revision=revision, retry_failures=retry.failures)
            time.sleep(0.2)
        status("stopped", "背景同步已停止；D5 場景保留")
    except Exception as exc:
        traceback.print_exc()
        status("error", str(exc), failed_phase=phase)
        raise
    finally:
        if backups:backups.close()
        if adapter:
            adapter.close()
        if lease:
            lease.close()


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1:]
    if len(args) != 1:
        raise SystemExit("Expected one bridge session directory")
    try:
        main(args[0])
    except Exception as error:
        # Include failures before main's imports/status loop is initialized.
        directory=Path(args[0])
        current=read_json(directory/'status.json',{})
        if current.get('phase')!='error':
            write_json(directory/'status.json',{'phase':'error','message':'背景 Blender 啟動失敗：'+str(error),'acknowledged_revision':0,'updated_at':time.time()})
        raise
