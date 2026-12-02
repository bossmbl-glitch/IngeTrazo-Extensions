# SPDX-License-Identifier: GPL-3.0-or-later
"""Non-blocking IngeTrazo control panel for the background Blender worker."""
from __future__ import annotations
import os
import time
import json
from pathlib import Path
from PySide6.QtCore import QTimer, QSettings, QUrl, Signal, Qt, QStandardPaths
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel, QGroupBox,
    QPushButton, QLineEdit, QFileDialog, QDoubleSpinBox, QApplication, QCheckBox, QMessageBox, QDialog)
from .transport import SnapshotSession, read_json, write_json
from .launcher import launch
from .schedule import SyncSchedule
from .discovery import blender_candidates,d5_candidates,choose,clean_path


def default_blender():
    found=blender_candidates()
    return str(found[0]) if found else ''


class SyncPanel(QWidget):
    state_changed = Signal()

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.process = None
        self.skp_catalog_task = None
        self.session = None
        self.bound_scene = self.bound_mesh = None
        self.dirty_at = None
        self.last_export = float("-inf")
        self.running = False
        self.exporting = False
        self.last_metrics_revision = 0
        self.log_file = None
        self.checking=False
        self.cancelled=False
        self.last_error=''
        self.source_recorder=None
        self.motion_certificate=None;self.force_full_next=False
        self.reapplying_materials = False
        self.renderer_watch=None;self.stop_reason='';self.preview_was_active=False
        self.settings = QSettings("IngeTrazo", "D5LiveSyncBridge")
        self.schedule = SyncSchedule(self.settings.value("paused", False, type=bool))
        self.retry_request = 0
        self.allowed_revision = 0
        self.layer_dialog = None
        self.duplicate_dialog=None
        self.backup_dialog=None
        self.storage_dialog=None
        layout = QVBoxLayout(self)
        intro = QLabel("在 IngeTrazo 編輯，由背景 Blender 與官方 D5 Sync 自動更新 D5。首次連接可能需要在 D5 選擇專案。首次啟動本版後，請儲存一次 IGZ 以記住固定關聯。")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.blender = QLineEdit(choose(self.settings.value('blender',''),blender_candidates(),'blender'))
        self.d5 = QLineEdit(choose(self.settings.value('d5',''),d5_candidates(),'d5'))
        form = QFormLayout()
        form.addRow("Blender 執行檔", self.blender)
        browse = QPushButton("選擇 Blender…")
        self.blender_browse=browse
        browse.clicked.connect(self.choose_blender)
        form.addRow("", browse)
        form.addRow("D5 安裝資料夾", self.d5)
        self.d5_browse=QPushButton('選擇 D5 資料夾…');self.d5_browse.clicked.connect(self.choose_d5);form.addRow('',self.d5_browse)
        self.detect_button=QPushButton('重新偵測安裝位置');self.detect_button.clicked.connect(self.detect);form.addRow('',self.detect_button)
        self.delay = QDoubleSpinBox()
        self.delay.setRange(0.5, 30)
        self.delay.setValue(1.0)
        self.delay.setSuffix(" 秒")
        form.addRow("停止編輯後等待", self.delay)
        self.compatibility = QCheckBox("完整傳送（移動未更新時啟用，再停止並重啟同步）")
        self.compatibility.setToolTip("保留網格快取加速，但每輪向 D5 完整傳送，以便比較相容性。")
        self.compatibility.setChecked(True)
        form.addRow("相容模式", self.compatibility)
        self.fast_motion=QCheckBox('快速移動／旋轉更新')
        self.fast_motion.setChecked(self.settings.value('fast_motion',True,type=bool))
        self.fast_motion.toggled.connect(lambda value:self.settings.setValue('fast_motion',value))
        self.fast_motion.setToolTip('先完整同步成功一次；原生元件的純移動／旋轉傳送小型更新，其他操作自動完整同步。')
        form.addRow('更新速度',self.fast_motion)
        self.partial_updates=QCheckBox('局部形狀／材質更新')
        self.partial_updates.setChecked(self.settings.value('partial_updates',True,type=bool))
        self.partial_updates.toggled.connect(lambda value:self.settings.setValue('partial_updates',value))
        self.partial_updates.setToolTip('先完成完整同步；符合條件時只處理受影響的最外層群組，其他操作完整同步。停止後調整再重新啟動。')
        form.addRow('局部處理',self.partial_updates)
        self.compact_scene = self.app.scene
        self.compact_materials = QCheckBox("整理舊版重複材質（先另存 D5 專案）")
        self.compact_materials.setToolTip("預設保留既有材質識別。勾選後合併因UV定位產生的重複材質；D5中各自調整的設定無法全部保留。停止後勾選，再重新啟動。")
        material_notice = QLabel("材質隨模型完整傳送；D5 修改的繼承由固定關聯處理。")
        material_notice.setWordWrap(True)
        form.addRow("材質", material_notice)
        layout.addLayout(form)
        material_review=QPushButton('材質關聯與衝突…');material_review.clicked.connect(self.open_material_review);layout.addWidget(material_review)
        layer_button = QPushButton("圖層同步範圍…")
        layer_button.clicked.connect(self.open_layers)
        layout.addWidget(layer_button)
        daily = QGroupBox('日常同步')
        daily_layout = QVBoxLayout(daily)
        connection = QHBoxLayout()
        daily_layout.addLayout(connection)
        actions = QHBoxLayout()
        layout.insertWidget(1, daily)
        self.start_button = QPushButton("啟動連線")
        self.start_button.clicked.connect(self.start)
        self.stop_button = QPushButton("停止同步")
        self.stop_button.clicked.connect(lambda: self.stop())
        connection.addWidget(self.start_button)
        connection.addWidget(self.stop_button)
        daily_layout.addLayout(actions)
        self.pause_button = QPushButton("暫停")
        self.pause_button.setCheckable(True)
        self.pause_button.setStyleSheet("QPushButton:checked { background-color: #eda13b; color: #201500; font-weight: bold; }")
        self.pause_button.clicked.connect(lambda: self.set_paused(True))
        actions.addWidget(self.pause_button)
        self.resume_button = QPushButton("繼續")
        self.resume_button.clicked.connect(lambda: self.set_paused(False))
        actions.addWidget(self.resume_button)
        self.now_button = QPushButton("重新整理")
        self.now_button.setToolTip('立即更新一次；暫停時使用，完成後仍維持暫停。')
        self.now_button.clicked.connect(self.sync_now)
        actions.addWidget(self.now_button)
        daily_note = QLabel('新案與已移轉的專案都從這裡啟動。日常同步不讀取 D5A。')
        daily_note.setWordWrap(True)
        daily_layout.addWidget(daily_note)
        recovery = QGroupBox('舊案材質移轉')
        recovery_layout = QVBoxLayout(recovery)
        self.material_recovery_status = QLabel()
        self.material_recovery_status.setWordWrap(True)
        recovery_layout.addWidget(self.material_recovery_status)
        self.material_recovery_button = QPushButton("重新套用 D5A 材質…")
        self.material_recovery_button.setToolTip("停止同步後，可設定首次移轉或重新套用本案已保存的 D5A。")
        self.material_recovery_button.clicked.connect(self.start_material_recovery)
        recovery_layout.addWidget(self.material_recovery_button)
        layout.insertWidget(2, recovery)
        self.advanced_toggle=QPushButton('▶ 進階操作與診斷');self.advanced_toggle.setCheckable(True);layout.addWidget(self.advanced_toggle)
        self.advanced_section=QGroupBox('進階操作與診斷');advanced=QVBoxLayout(self.advanced_section)
        self.full_button=QPushButton('強制完整更新…');self.full_button.clicked.connect(self.sync_full_now)
        advanced.addWidget(self.full_button);advanced.addWidget(self.compact_materials)
        layout.addWidget(self.advanced_section);self.advanced_section.hide()
        self.advanced_toggle.toggled.connect(self.advanced_section.setVisible)
        self.advanced_toggle.toggled.connect(lambda opened:self.advanced_toggle.setText(('▼' if opened else '▶') + ' 進階操作與診斷'))
        records=QGroupBox('紀錄與備份');record_layout=QVBoxLayout(records);layout.addWidget(records)
        folder = QPushButton("開啟同步紀錄")
        folder.clicked.connect(self.open_folder)
        record_layout.addWidget(folder)
        diagnostic=QPushButton('複製診斷');diagnostic.clicked.connect(self.copy_diagnostics);record_layout.addWidget(diagnostic)
        self.auto_status = QCheckBox('同步時自動顯示狀態視窗')
        self.auto_status.setChecked(self.settings.value('status_auto_show',True,type=bool))
        self.auto_status.toggled.connect(lambda value:self.settings.setValue('status_auto_show',value))
        record_layout.addWidget(self.auto_status)
        self.detailed_log=QCheckBox('詳細逐物件日誌（檔案較大，重啟同步後生效）')
        self.detailed_log.setChecked(self.settings.value('detailed_log',False,type=bool))
        self.detailed_log.toggled.connect(lambda value:self.settings.setValue('detailed_log',value))
        advanced.addWidget(self.detailed_log)
        export_button=QPushButton('匯出診斷包…');export_button.clicked.connect(self.export_performance_bundle);record_layout.addWidget(export_button)
        backup_button=QPushButton('橋接備份與還原…');backup_button.clicked.connect(self.open_bridge_backups);record_layout.addWidget(backup_button)
        storage_button=QPushButton('D5 材質資料存放位置…');storage_button.clicked.connect(self.open_storage);record_layout.addWidget(storage_button)
        self.duplicate_scan=QCheckBox('辨識重複模型（只讀報告）')
        self.duplicate_scan.setChecked(self.settings.value('duplicate_scan',True,type=bool))
        self.duplicate_scan.toggled.connect(lambda value:self.settings.setValue('duplicate_scan',value))
        advanced.addWidget(self.duplicate_scan)
        duplicates=QPushButton('重複模型辨識報告…');duplicates.clicked.connect(self.open_duplicate_report);advanced.addWidget(duplicates)
        monitor_button=QPushButton('同步狀態…');monitor_button.clicked.connect(self.open_sync_status);record_layout.addWidget(monitor_button)
        self.status = QLabel("尚未啟動。需要已安裝官方 D5 LiveSync for Blender 1.0.0.0028。")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        from .save_reminder import SaveReminder
        self.save_reminder=SaveReminder();self.save_notice=QLabel();self.save_notice.setWordWrap(True)
        self.save_notice.setStyleSheet('color:#a85e00; background:#fff5dc; padding:6px;');self.save_notice.hide();layout.addWidget(self.save_notice)
        self.save_timer=QTimer(self);self.save_timer.setInterval(1000);self.save_timer.timeout.connect(self.refresh_save_notice);self.save_timer.start()
        self.metrics = QLabel("同步模型、材質與工具列建立的 D5 光源。不連動建模視角或最終出圖。")
        self.metrics.setWordWrap(True)
        layout.addWidget(self.metrics)
        layout.addStretch()
        self.timer = QTimer(self)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self.tick)
        app.on_document_changed(self.document_changed)
        if hasattr(app, "on_document_closed"):
            app.on_document_closed(self.document_closed)
        QApplication.instance().aboutToQuit.connect(self.shutdown)
        from .status_ui import SyncStatusMonitor
        self.progress = SyncStatusMonitor(self)
        self.refresh_material_recovery_status()
        self.buttons()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh_material_recovery_status()

    def open_sync_status(self):
        self.progress.show()

    def refresh_save_notice(self):
        text=self.save_reminder.text(self.app);self.save_notice.setText(text);self.save_notice.setVisible(bool(text))

    def open_duplicate_report(self):
        from .duplicate_ui import DuplicateReportDialog
        if self.duplicate_dialog is None:self.duplicate_dialog=DuplicateReportDialog(self)
        self.duplicate_dialog.refresh()
        if self.duplicate_dialog.isMinimized():self.duplicate_dialog.showNormal()
        else:self.duplicate_dialog.show()

    def open_bridge_backups(self):
        from .backup_ui import BridgeBackupsDialog
        if self.backup_dialog is None:self.backup_dialog=BridgeBackupsDialog(self)
        self.backup_dialog.refresh();self.backup_dialog.show()

    def open_storage(self):
        from .storage_ui import StorageDialog
        if self.storage_dialog is None:self.storage_dialog=StorageDialog(self)
        self.storage_dialog.refresh();self.storage_dialog.show()

    def buttons(self):
        active = self.process is not None and self.process.poll() is None
        file_busy=getattr(self,'bridge_file_task',False)
        if getattr(self, '_recovery_was_file_busy', False) and not file_busy:
            self.refresh_material_recovery_status()
        self._recovery_was_file_busy = file_busy
        self.start_button.setEnabled(not active and not file_busy)
        self.now_button.setEnabled(self.running and not self.reapplying_materials and not file_busy)
        self.pause_button.setEnabled(True)
        self.pause_button.setChecked(self.schedule.paused)
        self.resume_button.setEnabled(self.schedule.paused)
        self.stop_button.setEnabled(active)
        self.compact_materials.setEnabled(not active)
        self.detailed_log.setEnabled(not active)
        self.fast_motion.setEnabled(not active);self.full_button.setEnabled(self.running and not self.reapplying_materials and not file_busy)
        self.partial_updates.setEnabled(not active)
        self.material_recovery_button.setEnabled(not active and not file_busy)
        self.duplicate_scan.setEnabled(not active)
        self.blender.setEnabled(not active)
        self.d5.setEnabled(not active)
        self.blender_browse.setEnabled(not active)
        self.d5_browse.setEnabled(not active);self.detect_button.setEnabled(not active)
        self.state_changed.emit()

    def open_layers(self):
        from .layer_ui import LayerDialog
        if self.layer_dialog is None:
            self.layer_dialog = LayerDialog(self)
        elif self.layer_dialog.scene is not self.app.scene:
            self.layer_dialog.refresh()
        self.layer_dialog.show();self.layer_dialog.raise_();self.layer_dialog.activateWindow()

    def choose_blender(self):
        filename, _ = QFileDialog.getOpenFileName(self, "選擇 blender.exe", self.blender.text(), "Blender (blender.exe)")
        if filename:
            self.blender.setText(filename)

    def choose_d5(self):
        path=QFileDialog.getExistingDirectory(self,'選擇內含 d5_launcher.exe 的資料夾',self.d5.text())
        if path:self.d5.setText(path)

    def detect(self):
        self.blender.setText(choose(self.blender.text(),blender_candidates(),'blender'))
        self.d5.setText(choose(self.d5.text(),d5_candidates(),'d5'))
        self.status.setText('已重新偵測。按 D5 開始時會實際檢查所選 Blender 與官方 Sync。')

    def log_tail(self):
        if not self.session:return ''
        try:
            with (self.session.directory/'worker.log').open('rb') as stream:
                stream.seek(0,2);stream.seek(max(0,stream.tell()-8192));return stream.read().decode('utf-8',errors='replace')
        except OSError:return ''

    def recovery_setup_path(self, project_id=None):
        from .light_data import KEY
        from .recovery_diagnostics import setup_path
        if project_id is None:
            project_id=((getattr(self.app.scene,'plugin_data',{}) or {}).get(KEY) or {}).get('bridge_project_id')
        cache=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'IngeTrazoD5Bridge'
        return setup_path(cache,project_id)

    def save_recovery_diagnostic(self, report, project_id=None):
        self.last_recovery_diagnostic=(self.app.scene,report)
        path=self.recovery_setup_path(project_id)
        if path is not None:
            try:
                path.parent.mkdir(parents=True,exist_ok=True)
                write_json(path,report)
            except OSError:
                # Still include the report in this window's next diagnostic export.
                pass

    def recovery_diagnostic(self):
        path=self.recovery_setup_path()
        scene,report=getattr(self,'last_recovery_diagnostic',(None,{}))
        return report if scene is self.app.scene else read_json(path,{}) if path else {}

    def diagnostics(self):
        from . import __version__
        from .layer_scope import host_policy
        data={'compact_legacy_materials':self.compact_materials.isChecked(),'layer_sync_modes':host_policy(self.app.scene),'bridge':__version__,'blender':self.blender.text(),'d5':self.d5.text(),'error':self.last_error,'status':self.status.text()}
        data['source_diagnostic_errors']=list(self.source_recorder.errors) if self.source_recorder else []
        data['d5_monitor']=self.renderer_watch.report() if self.renderer_watch else {'armed':False}
        setup=self.recovery_diagnostic()
        if setup:data['legacy_material_setup']={k:v for k,v in setup.items() if k!='issues'}
        from .shared_storage import scene_storage
        try:data['bridge_storage']=scene_storage(self.app.scene,self.settings) or {'mode':'local'}
        except (OSError,ValueError) as exc:data['bridge_storage_error']=str(exc)
        if self.session:
            data.update(preflight=read_json(self.session.directory/'preflight.json',{}),worker=read_json(self.session.directory/'status.json',{}),
                        performance=read_json(self.session.directory/'performance-latest.json',{}),log_tail=self.log_tail())
            data['sdk_probe']=read_json(self.session.directory/'sdk-status.json',{})
            config=read_json(self.session.directory/'config.json',{})
            if config.get('project_directory'):
                data['backup']=read_json(Path(config['project_directory'])/'backup-status.json',{})
                data['replica_backup']=read_json(Path(config['project_directory'])/'replica-status.json',{})
                from .project_store import lock_info
                data['shared_writer']=lock_info(config['project_directory'])
                data['shared_health']=read_json(Path(config['project_directory'])/'shared-health.json',{})
            duplicates=read_json(self.session.directory/'duplicate-models-latest.json',{})
            data['duplicate_models']={k:duplicates.get(k) for k in ('revision','summary','applied','sdk_instancing_verified','errors')}
        return json.dumps(data,ensure_ascii=False,indent=2)

    def export_performance_bundle(self):
        from .perf_diagnostics import export_bundle
        directory=Path(self.settings.value('diagnostic_export_directory','') or QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation) or str(Path.home()))
        if not directory.is_dir():directory=Path.home()
        name='IngeTrazo-D5-效能診斷-'+time.strftime('%Y%m%d-%H%M%S')+'.zip'
        path,_=QFileDialog.getSaveFileName(self,'匯出診斷包',str(directory/name),'ZIP (*.zip)')
        if not path:return
        if not path.lower().endswith('.zip'):path+='.zip'
        try:
            working_scene=self.bound_scene is self.app.scene or self.bound_scene is None
            session_dir=self.session.directory if self.session and working_scene else None
            project=read_json(session_dir/'config.json',{}).get('project_directory') if session_dir else None
            export_bundle(session_dir,path,self.diagnostics(),
                          recovery_setup=self.recovery_diagnostic(),project=project)
            self.settings.setValue('diagnostic_export_directory',str(Path(path).resolve().parent));self.settings.sync()
            self.status.setText('診斷包已匯出：'+path)
            QMessageBox.information(self,'匯出診斷包','已匯出：\n'+path)
        except Exception as exc:
            self.status.setText('診斷包匯出失敗：'+str(exc))
            QMessageBox.warning(self,'匯出診斷包','匯出失敗：'+str(exc))

    def copy_diagnostics(self):
        QApplication.clipboard().setText(self.diagnostics())

    def fail(self,message):
        self.last_error=str(message);self.running=False;self.checking=False
        self.progress.failure(message)
        self.status.setText('無法開始／繼續同步：'+str(message)+'\n可按「複製診斷」取得詳細資料。')
        self.status.setStyleSheet('color: #c33;')
        if self.session:
            try:write_json(self.session.directory/'startup-error.json',{'message':str(message)})
            except OSError:pass

    def matches(self):
        return self.app.scene is self.bound_scene and self.app.scene.loose_mesh is self.bound_mesh

    def ensure_project(self):
        import re
        import uuid
        from core.history import SetPluginDataCommand
        from .light_data import KEY
        from .shared_storage import resolve_project

        raw = dict((getattr(self.app.scene, 'plugin_data', {}) or {}).get(KEY, {}) or {})
        project_id = raw.get('bridge_project_id')
        if not isinstance(project_id, str) or not re.fullmatch(r'[0-9a-f]{32}', project_id):
            if 'bridge_storage' in raw:
                raise ValueError('文件的共用專案識別遺失，拒絕建立新識別')
            raw['bridge_project_id'] = uuid.uuid4().hex
            self.app.viewport.history.execute(SetPluginDataCommand(KEY, raw))
            self.app.viewport.notify_scene_changed()
            self.app.viewport.update()
        return resolve_project(self.app.scene, self.settings)

    def start_material_recovery(self):
        if self.process and self.process.poll() is None:
            return
        self.choose_material_recovery(start_after=True)

    def saved_recovery_configured(self, scene):
        from .light_data import KEY
        from .material_recovery import recovery_configured
        from .shared_storage import resolve_project

        data = (getattr(scene, 'plugin_data', {}) or {}).get(KEY) or {}
        return bool(data.get('bridge_project_id')) and recovery_configured(
            resolve_project(scene, self.settings, create_local=False)
        )

    def refresh_material_recovery_status(self):
        try:
            configured = self.saved_recovery_configured(self.app.scene)
        except (OSError, ValueError):
            self.material_recovery_status.setText('目前無法讀取本案的橋接資料。')
            self.material_recovery_button.setText('舊案材質移轉…')
            return
        self.material_recovery_status.setText(
            '本案已有 D5A 與原 SKP 路徑設定。' if configured else
            '本案尚未設定。原模型若是直接匯入 D5 的 SKP，可從這裡移轉。'
        )
        self.material_recovery_button.setText(
            '重新套用 D5A 材質…' if configured else '首次移轉舊案材質…'
        )

    def choose_saved_recovery_action(self, start_after):
        dialog = QDialog(self)
        dialog.setWindowTitle('重新套用 D5A 材質' if start_after else '管理舊案材質來源')
        layout = QVBoxLayout(dialog)
        if start_after:
            notice = QLabel(
                '先在 D5 開啟要更新的專案副本。已對應的面會套用已保存的 D5A 外觀。'
            )
            notice.setWordWrap(True)
            layout.addWidget(notice)
        files = QFormLayout()
        files.addRow('D5A 材質來源', QLabel('已保存'))
        files.addRow('原 SKP 匯入路徑', QLabel('已保存'))
        layout.addLayout(files)

        action = None

        def accept_choice(choice):
            nonlocal action
            action = choice
            dialog.accept()

        actions = QHBoxLayout()
        layout.addLayout(actions)
        if start_after:
            saved = QPushButton('套用已保存的 D5A')
            saved.clicked.connect(lambda: accept_choice('saved'))
            actions.addWidget(saved)
        replace = QPushButton('更換來源檔…')
        replace.clicked.connect(lambda: accept_choice('new'))
        actions.addWidget(replace)
        cancel = QPushButton('取消')
        cancel.clicked.connect(dialog.reject)
        actions.addWidget(cancel)

        paths = QPushButton('▶ 路徑設定')
        paths.setCheckable(True)
        rebind = QPushButton('只更新原 SKP 路徑…')
        rebind.setToolTip('只變更 SKP 路徑，不套用 D5A。')
        rebind.clicked.connect(lambda: accept_choice('rebind'))
        paths.toggled.connect(rebind.setVisible)
        paths.toggled.connect(lambda opened: paths.setText(('▼' if opened else '▶') + ' 路徑設定'))
        layout.addWidget(paths)
        layout.addWidget(rebind)
        rebind.hide()
        cancel.setFocus()
        dialog.exec()
        return action

    def choose_material_recovery(self, *, start_after=False):
        if (self.process and self.process.poll() is None) or getattr(self, "bridge_file_task", False):
            return False
        scene = self.app.scene
        try:
            configured = self.saved_recovery_configured(scene)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "無法讀取橋接資料", str(exc))
            return False
        while self.app.scene is scene:
            action = self.choose_saved_recovery_action(start_after) if configured else 'new'
            if action is None or self.app.scene is not scene:
                break
            if action == 'saved':
                self.start(reapply_materials=True)
                return self.checking
            if action == 'rebind':
                return self.select_recovery_files(scene, start_after=start_after, reuse=True)
            if self.confirm_recovery_file_selection(start_after, can_go_back=configured):
                if self.app.scene is not scene:
                    return False
                return self.select_recovery_files(scene, start_after=start_after, reuse=False)
            if not configured:
                break
        return False

    def confirm_recovery_file_selection(self, start_after, *, can_go_back=False):
        guide = QMessageBox(self)
        guide.setWindowTitle("選擇舊案移轉來源" if start_after else "首次設定 D5 舊材質")
        guide.setText("請先在 D5 開啟替換前的專案副本，並匯出要接手的既有模型。")
        next_step = ("兩檔選完即開始移轉。無法對應的面會沿用 IGZ 材質。" if start_after else
                     "兩檔選完會保存本案的舊材質設定。")
        guide.setInformativeText(
            "1. 選 D5 匯出的模型檔（.d5a），讀取你在 D5 調好的材質。\n"
            "2. 選 D5 當初匯入的 SketchUp 檔（.skp），沿用原匯入路徑。\n\n"
            f"{next_step}\n新案直接使用「啟動連線」。"
        )
        proceed = guide.addButton("開始選檔", QMessageBox.ButtonRole.AcceptRole)
        cancel = guide.addButton("返回" if can_go_back else "取消", QMessageBox.ButtonRole.RejectRole)
        guide.setDefaultButton(proceed)
        guide.setEscapeButton(cancel)
        guide.exec()
        return guide.clickedButton() == proceed

    def select_recovery_files(self, scene, *, start_after, reuse):
        from .material_recovery import (UnsupportedAppearance, install_recovery, rebind_source,
                                        recovery_required, verify_rebind_source)
        from .project_store import ProjectLease
        from .shared_storage import scene_storage
        from .recovery_diagnostics import setup_report

        archive = ""
        if not reuse:
            archive, _ = QFileDialog.getOpenFileName(self, "1/2 選擇 D5 模型匯出檔（.d5a）", "", "D5 模型 (*.d5a)")
            if not archive or self.app.scene is not scene:
                return False
        title = "選擇 D5 原始匯入的 SketchUp 檔（.skp）"
        source, _ = QFileDialog.getOpenFileName(self, title if reuse else "2/2 " + title,
                                               str(Path(archive).parent) if archive else "", "SketchUp (*.skp)")
        if not source or self.app.scene is not scene:
            return False
        archive_name,source_name=(Path(p).name if p else '' for p in (archive,source))
        result={}
        try:
            project = self.ensure_project()
            storage = scene_storage(scene, self.settings)
            override = 'shared_recovery_skp/' + storage['storage_id'] if storage else None
            lease = ProjectLease(project).acquire()
            try:
                if reuse and override:
                    self.settings.setValue(override, str(verify_rebind_source(project, source)))
                    self.settings.sync()
                elif reuse:
                    rebind_source(project, source)
                else:
                    result=install_recovery(project, archive, source, generic=not recovery_required(project.name),
                                            extended_channels=start_after) or {}
                    if override:self.settings.remove(override)
            finally:
                lease.close()
        except UnsupportedAppearance as exc:
            self.save_recovery_diagnostic(setup_report('setup_failed',archive_name,source_name,
                error=str(exc),issues=exc.issues,materials=exc.catalog_materials),project.name)
            dialog = QMessageBox(QMessageBox.Icon.Warning, '無法完整還原舊材質', str(exc),
                                 QMessageBox.StandardButton.Ok, self)
            dialog.setInformativeText('本次未更新材質設定或向 D5 傳送。可展開詳細資料查看材質和欄位。')
            dialog.setDetailedText(exc.details)
            dialog.exec()
            return False
        except (OSError, ValueError, RuntimeError) as exc:
            error=str(exc)
            for value,name in ((archive,archive_name),(source,source_name)):
                if value:error=error.replace(value,name)
            self.save_recovery_diagnostic(setup_report('setup_failed',archive_name,source_name,error=error))
            QMessageBox.warning(self, "無法保存舊案材質", str(exc))
            return False
        issues=result.get('issues',{})
        stage='rebound' if reuse else 'validated_with_warnings' if issues else 'validated'
        self.save_recovery_diagnostic(setup_report(stage,archive_name,source_name,
                                                   materials=result.get('catalog_materials'),issues=issues),project.name)
        self.compact_materials.setChecked(False)
        self.refresh_material_recovery_status()
        message = '已更新原 SKP 路徑。' if reuse else '已保存本案的 D5 舊材質設定。'
        self.status.setText(message + (f" 匯出檔有 {len(issues)} 款待核對，可查看診斷。" if issues else ""))
        if start_after and not reuse:
            self.start(reapply_materials=True)
        return True

    def start(self, *, reapply_materials=False):
        if getattr(self,'bridge_file_task',False) or (self.skp_catalog_task is not None and self.skp_catalog_task.isRunning()):
            self.status.setText('橋接檔案作業尚未完成，請稍候再開始同步。');return
        if self.process and self.process.poll() is None:
            return
        try:
            self.cancelled=False;self.last_error='';self.status.setStyleSheet('')
            if self.motion_certificate:self.motion_certificate.close();self.motion_certificate=None
            self.session=None;self.process=None;self.source_recorder=None;self.force_full_next=False
            self.reapplying_materials = reapply_materials
            self.progress.begin_start()
            self.detect()
            blender = clean_path(self.blender.text())
            d5 = clean_path(self.d5.text())
            if not blender.is_file() or blender.name.lower() != "blender.exe":
                raise ValueError("請選擇有效的 blender.exe")
            if not (d5 / "d5_launcher.exe").is_file():
                raise ValueError("D5 資料夾內找不到 d5_launcher.exe")
            self.settings.setValue("blender", str(blender))
            self.settings.setValue("d5", str(d5))
            cache = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "IngeTrazoD5Bridge" / "sessions"
            from .shared_storage import scene_storage
            project = self.ensure_project()
            project_id = project.name
            self.bound_storage = scene_storage(self.app.scene, self.settings)
            from .material_recovery import PUBLIC_PROJECT_ID, recovery_configured
            if reapply_materials and not recovery_configured(project):
                raise ValueError("請先在「重新套用 D5A 材質」選擇 D5A 和原始 SKP。")
            public_test = reapply_materials and project_id == PUBLIC_PROJECT_ID
            self.session = SnapshotSession(cache)
            self.bound_scene = self.app.scene
            self.bound_mesh = self.app.scene.loose_mesh
            self.last_metrics_revision = 0
            self.schedule = SyncSchedule(self.schedule.paused)
            self.allowed_revision = 0
            self.retry_request = 0
            self.write_control()
            source_override = (self.settings.value('shared_recovery_skp/'+self.bound_storage['storage_id'], '')
                               if self.bound_storage else '')
            write_json(self.session.directory / "config.json", {"d5_path": str(d5), "incremental_d5": not self.compatibility.isChecked(),
                "project_directory": str(project), "project_id": project_id,
                "shared_storage":scene_storage(self.app.scene,self.settings),
                "explicit_material_reapply":reapply_materials,
                "material_recovery_source_override":str(source_override or ''),
                "public_recovery_project":public_test,
                "detailed_log":self.detailed_log.isChecked(),
                "duplicate_scan":self.duplicate_scan.isChecked(),
                "fast_transforms":self.fast_motion.isChecked(),
                "partial_updates":self.partial_updates.isChecked(),
                "compact_legacy_materials": self.compact_materials.isChecked()})
            self.log_file = (self.session.directory / "worker.log").open("w", encoding="utf-8")
            self.process = launch(blender, Path(__file__).parent/'preflight.py', self.session.directory, self.log_file)
            if reapply_materials and self.start_skp_catalog(project,source_override):
                config_path = self.session.directory / 'config.json'
                config = read_json(config_path, {})
                write_json(config_path, {**config, 'skp_catalog_pending': True})
            self.checking=True;self.check_started=time.monotonic();self.running = False
            self.dirty_at = None
            self.status.setText('正在檢查同步環境。首次使用本版後，請儲存 IGZ，以保存固定關聯。')
            self.timer.start()
        except Exception as exc:
            self.fail(exc)
            if self.log_file:
                self.log_file.close()
                self.log_file = None
        self.buttons()

    def confirm_public_recovery(self, report):
        config_path = self.session.directory / "config.json"
        config = read_json(config_path, {})
        if not config.get("public_recovery_project") or report.get("public_recovery_confirmed") is True:
            return True
        dialog = QMessageBox(self)
        dialog.setWindowTitle("公區材質試送")
        dialog.setText("請確認 D5 開啟的是公區專案的測試副本。")
        dialog.setInformativeText("這次會用原本的模型試送已核對的材質。部分貼圖及貼圖位置仍可能不同。")
        start = dialog.addButton("已開啟副本，開始試送", QMessageBox.ButtonRole.AcceptRole)
        cancel = dialog.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        dialog.setDefaultButton(cancel)
        dialog.setEscapeButton(cancel)
        dialog.exec()
        if dialog.clickedButton() != start:
            self.progress.stop("已取消公區材質試送")
            self.status.setText("已取消公區材質試送。")
            self.buttons()
            return False
        config["public_recovery_test"] = True
        write_json(config_path, config)
        return True

    def start_skp_catalog(self,project,source_override):
        from .backup_tasks import FileTask
        from .material_recovery import PROFILE_NAME
        from .skp_material_names import CATALOG_FILE
        from .skp_surfaces import prepare_surface_catalog
        profile=read_json(project/PROFILE_NAME/'profile.json',{})
        if not isinstance(profile,dict) or profile.get('matching')!='surfaces-v1' or not profile.get('source'):
            return
        source=source_override or profile['source']
        output=self.session.directory/CATALOG_FILE
        cache=self.session.directory.parents[1]/'skp-catalogs'/(project.name+'.json')
        if self.skp_catalog_task is not None:
            self.skp_catalog_task.deleteLater()
        def prepare():
            from .perf_diagnostics import PerfRecorder
            started=time.perf_counter()
            catalog=prepare_surface_catalog(source,cache)
            write_json(output,catalog)
            PerfRecorder(output.parent,journal='source-events.jsonl').event(
                'skp_surface_catalog_ready',seconds=time.perf_counter()-started,status=catalog.get('status'))
        self.skp_catalog_task=FileTask(prepare,self)
        def record_error(_, error):
            if error:
                try:
                    write_json(output, {'status':'unavailable','message':error})
                except OSError:
                    pass
        self.skp_catalog_task.result.connect(record_error)
        self.skp_catalog_task.start()
        return True

    def start_worker(self):
        if not self.matches():raise RuntimeError('檢查期間已切換模型，請為目前模型重新按 D5。')
        # Start the receiver first. The normal scheduler publishes the initial
        # snapshot so first-export failures use the same retry path as edits.
        if self.log_file:self.log_file.close()
        self.log_file=(self.session.directory/'worker.log').open('a',encoding='utf-8')
        self.process=launch(clean_path(self.blender.text()),Path(__file__).parent/'worker.py',self.session.directory,self.log_file)
        self.running=True;self.checking=False;self.dirty_at=None
        from .renderer_watch import RendererWatch
        self.renderer_watch=RendererWatch();self.stop_reason='';self.preview_was_active=False
        from .host_motion import MotionCertificate
        self.motion_certificate=MotionCertificate(self.app)
        self.session.motion_certificate=self.motion_certificate
        self.session.partial_enabled=self.partial_updates.isChecked()
        self.session.motion_enabled=self.fast_motion.isChecked()
        if self.reapplying_materials:
            self.force_full_next = True
            self.schedule.request()
        self.status.setText('檢查通過，正在連接 D5；首次可能需要在 D5 選擇模型關聯。')
        self.buttons()

    def publish(self,replace_pending=False):
        if not self.matches():
            raise RuntimeError("文件已切換，請重新開始同步")
        from formats.igz import save_scene
        from .perf_diagnostics import PerfRecorder
        if self.source_recorder is None or self.source_recorder.directory!=self.session.directory:
            self.source_recorder=PerfRecorder(self.session.directory,journal='source-events.jsonl')
        token = self.schedule.begin()
        self.exporting = True
        publishing_revision=self.session.revision if replace_pending else self.session.revision+1
        trigger=('reapply_d5a' if self.reapplying_materials else
                 'receiver_need_full' if replace_pending else 'manual_full' if self.force_full_next
                 else 'manual_update' if token[1] else 'initial' if not self.session.revision else 'document_changed')
        self.source_recorder.event('sync_requested',revision=publishing_revision,trigger=trigger,
                                   generation=token[0],published_generation=self.schedule.published_generation,
                                   content_version=getattr(self.app.scene,'content_version',None))
        def begin_export():
            self.progress.begin_revision(publishing_revision)
            self.source_recorder.event('snapshot_begin',revision=publishing_revision,trigger=trigger)
        try:
            result = self.session.publish(self.app.scene, save_scene,force_full=self.force_full_next,replace_pending=replace_pending,on_export=begin_export)
            self.force_full_next=False
            result.setdefault('sync_decision',{})['trigger']=trigger
            if result.get('kind')=='skipped':
                self.source_recorder.event('sync_skipped',revision=result['revision'],**result['sync_decision'])
                self.source_recorder.snapshot('sync-decision-latest.json',{'revision':result['revision'],**result['sync_decision']})
                self.schedule.published(token)
                self.status.setText('內容與已確認版本相同，已略過重複傳送。')
                return result
            self.source_recorder.event('snapshot_published',revision=result['revision'],seconds=result.get('export_seconds'),bytes=result.get('bytes'),kind=result.get('kind'),fallback_reason=result.get('fast_fallback_reason'))
            decision=result.get('sync_decision',{})
            self.source_recorder.snapshot('sync-decision-latest.json',{'revision':result['revision'],**decision})
            self.source_recorder.event('sync_decision',revision=result['revision'],**decision)
            self.last_export = time.monotonic()
            self.schedule.published(token)
            self.allowed_revision = result["revision"]
            self.write_control()
            return result
        except Exception as exc:
            self.source_recorder.event('snapshot_failed',revision=publishing_revision,error=str(exc))
            self.schedule.failed(token, time.monotonic())
            self.progress.failure('快照匯出失敗，保留修改並稍後重試：'+str(exc))
            raise
        finally:
            self.exporting = False

    def document_changed(self):
        if self.motion_certificate:self.motion_certificate.notice()
        if self.app.scene is not self.compact_scene:
            self.compact_materials.setChecked(False)
            self.compact_scene = self.app.scene
            self.refresh_material_recovery_status()
        if not (self.running or self.checking):
            return
        from .shared_storage import scene_storage
        try:storage_changed=scene_storage(self.app.scene,self.settings)!=getattr(self,'bound_storage',None)
        except (OSError,ValueError):storage_changed=True
        if storage_changed:
            self.stop(reason='橋接資料位置設定已變更，同步停止；請核對共用配對後重新啟動。')
            return
        if not self.matches():
            self.stop()
            self.status.setText("文件已切換，背景同步已停止；請為目前模型重新開始。")
        else:
            self.schedule.changed(time.monotonic())

    def open_material_review(self):
        from .material_review import show_review
        show_review(self)

    def document_closed(self, scene):
        self.save_reminder.pending=[p for p in self.save_reminder.pending if p['scene'] is not scene]
        if scene is self.bound_scene:
            self.stop()

    def write_control(self):
        if self.session:
            write_json(self.session.directory / "control.json", {
                "paused": self.schedule.paused,
                "allowed_revision": self.allowed_revision,
                "retry_request": self.retry_request,
            })

    def toggle_pause(self):
        self.set_paused(not self.schedule.paused)

    def set_paused(self, paused):
        if self.schedule.paused == paused:
            self.buttons()
            return
        self.schedule.paused = paused
        self.settings.setValue("paused", self.schedule.paused)
        self.settings.sync()
        # Cancel an unexported manual request when the user explicitly pauses.
        if self.schedule.paused:
            self.schedule.manual = False
        self.write_control()
        self.status.setText("已暫停：後續修改只累積；已提交的更新會完成。" if self.schedule.paused
                            else "已繼續：將合併傳送最新修改。")
        self.buttons()

    def sync_now(self):
        if self.running and not self.reapplying_materials:
            if not self.session.pending or self.schedule.dirty:
                self.schedule.request()
            self.retry_request += 1
            self.write_control()

    def sync_full_now(self):
        if not self.running or self.reapplying_materials:return
        if QMessageBox.question(self,'強制完整更新','將完整準備並傳送目前模型，耗時較長。確定執行？',
                                QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
        self.force_full_next=True;self.schedule.request()

    def tick(self):
        if not self.process:
            return
        if self.checking:
            code=self.process.poll()
            if code is None:
                if time.monotonic()-self.check_started>120:
                    self.stop(force=True);self.fail('Blender 啟動檢查超過 120 秒。請先確認所選 Blender 能正常開啟。')
                return
            report=read_json(self.session.directory/'preflight.json',{})
            self.checking=False
            self.timer.stop()
            if report.get('ok') and code==0:
                try:
                    if not self.matches():
                        raise RuntimeError('檢查期間已切換模型，請為目前模型重新按 D5。')
                    if self.confirm_public_recovery(report) and not self.cancelled:
                        self.start_worker()
                        self.timer.start()
                except Exception as exc:self.fail(exc)
            else:
                self.fail(report.get('message') if report and not report.get('ok') else f'Blender 啟動檢查中斷（代碼 {code}）。請先開啟所選 Blender 確認能正常運作，再按「複製診斷」查看載入錯誤。')
            if not self.running:
                self.timer.stop()
                if self.log_file:self.log_file.close();self.log_file=None
                self.buttons()
            return
        state = read_json(self.session.directory / "status.json", {})
        if self.cancelled:
            if self.process.poll() is not None:
                self.timer.stop()
                if self.log_file:self.log_file.close();self.log_file=None
            self.buttons()
            return
        sdk_probe=read_json(self.session.directory/'sdk-status.json',{})
        sdk_closed=False
        if self.renderer_watch and hasattr(self.renderer_watch,'observe_sdk') and time.time()-sdk_probe.get('updated_at',0)<10:
            sdk_closed=self.renderer_watch.observe_sdk(sdk_probe.get('state'),time.monotonic())
        if self.running and self.renderer_watch and (self.renderer_watch.closed(clean_path(self.d5.text()),time.monotonic()) or sdk_closed):
            if self.source_recorder:
                self.source_recorder.event('d5_closed',revision=self.session.revision,
                                           acknowledged_revision=self.session.acknowledged,pending=self.session.pending)
            if self.session.pending:self.schedule.changed(time.monotonic())
            self.stop(reason='D5 已關閉，同步已停止；尚未確認的修改會在重新連線時重新同步。')
            return
        from .host_activity import preview_active
        editing=preview_active(getattr(self.app,'viewport',None))
        if state:
            try:
                self.session.acknowledge(state)
            except ValueError as exc:
                self.stop()
                self.status.setText(str(exc))
                return
            if (not self.reapplying_materials and state.get('phase') in ('need_full','material_conflict') and state.get('processing_revision')==self.session.revision
                    and read_json(self.session.directory/'latest.json',{}).get('kind') in ('transforms','partial','visibility','full')
                    and (state.get('phase')!='material_conflict' or self.schedule.dirty or self.schedule.manual)
                    and not editing and not QApplication.mouseButtons()
                    and QApplication.activeModalWidget() is None
                    and not self.exporting and time.monotonic()>=self.schedule.retry_at):
                try:
                    self.publish(replace_pending=True);self.retry_request+=1;self.write_control()
                except Exception as exc:self.last_error=str(exc)
                return
            message = state.get("message", "")
            scope = state.get("layer_scope")
            if scope:
                message += (f"；圖層：更新{scope.get('normal_root_groups',0)}組、"
                            f"保留{scope.get('held_root_groups',0)}組、排除{scope.get('omitted_root_groups',0)}組")
            if self.schedule.dirty and self.session.pending:
                message += "；已合併新的修改，等待上一版完成。"
            if self.schedule.paused:
                message = "【已暫停自動同步】" + message
                if self.schedule.dirty:
                    message += "；有待更新修改，按「更新」傳送一次或按「繼續」。"
            self.status.setText(message)
            if state.get('phase') in ('error', 'retrying', 'retry_wait','material_conflict'):
                self.last_error=message;self.status.setStyleSheet('color: #c33;')
            else:
                self.status.setStyleSheet('')
            if state.get("phase") in ("sent", "idle", "reapply_complete") and state.get("revision", 0) > self.last_metrics_revision:
                self.last_metrics_revision = state["revision"]
                from .perf_diagnostics import decision_reason
                self.metrics.setText(
                    ({'visibility':'圖層顯示更新；','transforms':'快速位置更新；','partial':'局部形狀／材質更新；'}.get(state.get('update_kind'),'完整同步；'))+f"第 {state['revision']} 版：來源準備 {state.get('export_seconds', 0):.2f} 秒，"
                    f"Blender 接收 {state['import_seconds']:.2f} 秒，"
                    f"D5 傳送 {state['send_seconds']:.2f} 秒。\n"
                    "官方傳送成功不等於畫面已完成渲染收斂。"+
                    ('\n更新原因：'+decision_reason(state['sync_decision']) if state.get('sync_decision') else ''))
        if self.process.poll() is not None:
            self.running = False
            self.timer.stop()
            if self.cancelled:self.status.setText('背景同步已停止。')
            elif state.get("phase") not in ("error", "stopped", "reapply_complete"):
                self.fail(f'背景程序已結束（代碼 {self.process.returncode}）；請按「複製診斷」查看啟動錯誤。')
            if self.log_file:
                self.log_file.close()
                self.log_file = None
            self.buttons()
            return
        if self.reapplying_materials and self.session.revision:
            return
        if not self.running or self.exporting or not self.schedule.ready(
                time.monotonic(), self.delay.value(), self.session.pending):
            return
        if not self.matches():
            self.stop()
            return
        if editing or QApplication.mouseButtons() or QApplication.activeModalWidget() is not None:
            if editing and not self.preview_was_active and self.source_recorder:
                self.source_recorder.event('preview_deferred',tool=type(self.app.viewport.active_tool).__name__)
            self.preview_was_active=editing
            self.schedule.changed_at = time.monotonic()
            return
        self.preview_was_active=False
        now = time.monotonic()
        if now - self.last_export < 1.0:
            return
        try:
            self.publish()
        except Exception as exc:
            self.last_error = str(exc)
            self.status.setText("快照失敗，未傳送；保留修改並稍後重試：" + str(exc))
            self.status.setStyleSheet('color: #c33;')

    def stop(self, force=False,reason=''):
        if self.motion_certificate:self.motion_certificate.close();self.motion_certificate=None
        self.cancelled=True;self.checking=False
        self.stop_reason=reason
        self.progress.stop(reason)
        self.running = False
        self.dirty_at = None
        if self.session:
            try:
                self.session.stop()
            except OSError:
                pass
        process = self.process
        if process and process.poll() is None:
            if force:
                process.terminate()
            else:
                # Terminate only the exact child we own if native D5 connection
                # code is blocked and cannot consume the stop request.
                QTimer.singleShot(3000, lambda p=process: p.terminate() if p.poll() is None else None)
        self.buttons()
        if reason:self.status.setText(reason)

    def shutdown(self):
        if self.storage_dialog is not None and self.storage_dialog.task is not None:
            self.storage_dialog.task.wait()
        if self.backup_dialog is not None and self.backup_dialog.task is not None:
            self.backup_dialog.task.wait()
        if self.skp_catalog_task is not None:
            self.skp_catalog_task.wait()
        self.stop(force=True)

    def open_folder(self):
        path=self.session.directory if self.session else Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'IngeTrazoD5Bridge'
        path.mkdir(parents=True,exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
