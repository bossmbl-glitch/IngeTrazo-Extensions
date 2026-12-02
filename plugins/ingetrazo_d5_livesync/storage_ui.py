# SPDX-License-Identifier: GPL-3.0-or-later
"""Stopped-session shared bridge selection; host changes stay on the UI thread."""
try:from .fs_paths import Path
except ImportError:from fs_paths import Path
from PySide6.QtWidgets import QDialog,QVBoxLayout,QHBoxLayout,QLabel,QLineEdit,QPushButton,QFileDialog,QMessageBox,QProgressBar
from PySide6.QtCore import Qt
import datetime as dt
from .shared_storage import CONFIG,scene_storage,resolve_project,publish,bind_existing
from .light_data import KEY

def display_time(value):
    try:
        when=dt.datetime.fromtimestamp(value,dt.timezone.utc) if isinstance(value,(float,int)) else dt.datetime.fromisoformat(value)
        return when.astimezone(dt.timezone(dt.timedelta(hours=8))).strftime('%Y-%m-%d %H:%M:%S')
    except (TypeError,ValueError):return '尚未執行'


class StorageDialog(QDialog):
    def __init__(self,panel):
        super().__init__(panel);self.panel=panel;self.task=None;self.notice_scene=panel.app.scene
        self.setWindowTitle('D5 材質資料存放位置');self.resize(800,680)
        layout=QVBoxLayout(self);layout.setContentsMargins(18,16,18,16);layout.setSpacing(8)
        text=QLabel('把同步資料放在共用資料夾，換一台電腦也能接續使用原本的 D5 材質。\n'
            '每個專案可以選不同位置，備份也會放在這裡。\n'
            '設定前請先停止同步；同一時間只能由一台電腦同步。')
        text.setWordWrap(True);layout.addWidget(text)
        self.current_heading=QLabel('目前存放位置');layout.addWidget(self.current_heading)
        self.current=QLineEdit();self.current.setReadOnly(True);layout.addWidget(self.current)
        layout.addWidget(QLabel('選擇共用資料夾'))
        row=QHBoxLayout();self.root=QLineEdit();self.root.setPlaceholderText('選擇其他電腦也能開啟的資料夾')
        self.root.setToolTip('程式會在選定資料夾內，為這個專案建立自己的資料夾。')
        row.addWidget(self.root);self.browse_button=QPushButton('瀏覽…');self.browse_button.clicked.connect(self.browse);row.addWidget(self.browse_button);layout.addLayout(row)
        self.publish_button=QPushButton('第一次設定：把這台電腦的資料複製過去');self.publish_button.clicked.connect(lambda:self.run(True));layout.addWidget(self.publish_button)
        self.attach_button=QPushButton('其他電腦接手：使用已經存好的資料');self.attach_button.clicked.connect(lambda:self.run(False));layout.addWidget(self.attach_button)
        self.attach_button.setToolTip('這台電腦的資料夾路徑不同時，也可用此按鈕重新指定。')
        tools=QHBoxLayout();layout.addLayout(tools)
        self.check_button=QPushButton('檢查能否接手');self.check_button.clicked.connect(lambda:self.inspect(False));tools.addWidget(self.check_button)
        self.history_button=QPushButton('完整檢查歷史備份');self.history_button.clicked.connect(lambda:self.inspect(True));tools.addWidget(self.history_button)
        self.owner_button=QPushButton('誰正在使用／中斷處理');self.owner_button.clicked.connect(self.show_owner);tools.addWidget(self.owner_button)
        self.progress_bar=QProgressBar();self.progress_bar.setRange(0,100);self.progress_bar.setValue(0);layout.addWidget(self.progress_bar)
        layout.addWidget(QLabel('另一處備份（請選另一顆磁碟或另一台伺服器；程式無法判斷是否同一實體設備）'))
        replica_row=QHBoxLayout();layout.addLayout(replica_row);self.replica_root=QLineEdit();self.replica_root.setPlaceholderText('未啟用；留空並套用可停用')
        replica_row.addWidget(self.replica_root);self.replica_browse=QPushButton('瀏覽…');self.replica_browse.clicked.connect(self.choose_replica);replica_row.addWidget(self.replica_browse)
        replica_actions=QHBoxLayout();layout.addLayout(replica_actions)
        self.replica_apply=QPushButton('套用另一處備份位置');self.replica_apply.clicked.connect(self.apply_replica);replica_actions.addWidget(self.replica_apply)
        self.replica_now=QPushButton('立即備份到另一處');self.replica_now.clicked.connect(self.replica_copy);replica_actions.addWidget(self.replica_now)
        self.replica_status=QLabel();self.replica_status.setWordWrap(True);self.replica_status.setTextFormat(Qt.TextFormat.PlainText);layout.addWidget(self.replica_status)
        self.notice=QLabel();self.notice.setWordWrap(True);self.notice.setTextFormat(Qt.TextFormat.PlainText);layout.addWidget(self.notice)
        self.set_notice('設定後請儲存這份模型，再交給其他人開啟。\n這台電腦原本的資料會保留。')
        close=QPushButton('關閉');close.clicked.connect(self.close);layout.addWidget(close)
        panel.state_changed.connect(self.controls);self.refresh()

    def stopped(self):
        p=self.panel
        return not (p.running or p.checking or p.exporting or (p.process and p.process.poll() is None))

    def controls(self):
        enabled=self.stopped() and self.task is None and not getattr(self.panel,'bridge_file_task',False)
        self.publish_button.setEnabled(enabled);self.attach_button.setEnabled(enabled);self.root.setEnabled(enabled);self.browse_button.setEnabled(enabled)
        for widget in (self.check_button,self.history_button,self.replica_root,self.replica_browse,self.replica_apply,self.replica_now):widget.setEnabled(enabled)
        self.owner_button.setEnabled(self.task is None)

    def set_notice(self,text,kind='idle'):
        self.notice.setText(text)
        self.notice.setStyleSheet({'success':'background:#eaf7e9; color:#216530; border:1px solid #9acb96; border-radius:4px; padding:10px;',
            'error':'color:#b42318; padding:4px;', 'busy':'color:#245b91; padding:4px;'}.get(kind,''))
        self.notice_scene=self.panel.app.scene

    def refresh(self):
        if self.task is not None:return
        if self.notice_scene is not self.panel.app.scene:self.set_notice('已切換模型，請重新確認這個專案的存放位置。')
        try:
            cfg=scene_storage(self.panel.app.scene,self.panel.settings)
            path=resolve_project(self.panel.app.scene,self.panel.settings,create_local=False)
            self.current_heading.setText('目前存放位置（共用資料夾）' if cfg else '目前存放位置（這台電腦）')
            self.current.setText(str(path));self.current.setToolTip(str(path));self.current.setCursorPosition(0)
            if cfg:self.root.setText(cfg['root']);self.root.setCursorPosition(0)
            from .backup_replica import SETTINGS,STATUS
            from .bridge_backups import read_json
            config=read_json(path/SETTINGS) if (path/SETTINGS).exists() else {}
            self.replica_root.setText(config.get('root',''))
            status=read_json(path/STATUS) if (path/STATUS).exists() else {}
            self.replica_status.setText('另一處備份：'+(str(status.get('error')) if status.get('error') else f"已保存 {status.get('total',0)} 份；{display_time(status.get('updated_at'))}" if config.get('root') else '未啟用'))
            if status.get('warning'):self.replica_status.setText(self.replica_status.text()+'\n'+str(status['warning']))
        except (OSError,ValueError) as exc:
            self.current_heading.setText('目前存放位置');self.current.setText('尚未取得存放位置');self.current.setToolTip(str(exc))
            raw=(getattr(self.panel.app.scene,'plugin_data',{}) or {}).get(KEY,{}) or {}
            if not raw.get('bridge_project_id'):self.set_notice('請先開啟原本的模型，完成一次 D5 同步並儲存模型，再回來設定。')
            else:self.set_notice('目前無法讀取資料夾。請確認伺服器連線與路徑。\n'+str(exc),'error')
        self.controls()

    def browse(self):
        path=QFileDialog.getExistingDirectory(self,'選擇其他電腦也能開啟的資料夾',self.root.text())
        if path:self.root.setText(path)

    def run(self,copy_local):
        if not self.stopped() or self.task is not None or getattr(self.panel,'bridge_file_task',False):return
        scene=self.panel.app.scene;raw=(getattr(scene,'plugin_data',{}) or {}).get(KEY,{}) or {};pid=raw.get('bridge_project_id','')
        try:
            import re
            if not isinstance(pid,str) or not re.fullmatch('[0-9a-f]{32}',pid):raise ValueError('請先完成一次 D5 同步並儲存模型，再回來設定。')
            root=Path(self.root.text()).expanduser()
            if not root.is_absolute():raise ValueError('請按「瀏覽」，選擇其他電腦也能開啟的資料夾。')
            cfg=scene_storage(scene,self.panel.settings)
            if copy_local:
                if cfg:raise ValueError('這個專案已經設定共用位置，不必再複製一次。\n若這台電腦的路徑不同，請使用「其他電腦接手」重新指定。')
                source=resolve_project(scene,self.panel.settings,create_local=False)
                action=lambda progress:publish(source,root,progress=progress)
            else:action=lambda progress:bind_existing(root,pid,cfg.get('storage_id') if cfg else None,progress=progress)
        except (OSError,ValueError) as exc:QMessageBox.warning(self,'無法設定存放位置',str(exc));return
        text=('會把這台電腦的同步資料和備份複製過去，原本的資料仍會保留。' if copy_local else '會使用這個資料夾裡已經存好的資料，不刪除這台電腦原本的資料。')
        text+='\n請先確認所有電腦都已停止同步，並使用對應的 D5 專案。\n資料會放在：'+str(root/pid)+'\n設定完成後，請儲存這份模型。'
        if QMessageBox.question(self,'設定 D5 材質資料存放位置',text,QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
        from .backup_tasks import FileTask
        self.panel.bridge_file_task=True;self.panel.buttons();out={}
        self.task=FileTask(action,self,with_progress=True);self.task.progress.connect(self.show_progress);self.task.result.connect(lambda result,error:out.update(result=result,error=error))
        def finished():
            self.task=None
            try:
                if out.get('error'):raise ValueError(out['error'])
                if self.panel.app.scene is not scene:raise ValueError('檔案已處理完成，但你已切換模型，所以沒有更改設定。請回原模型，按「其他電腦接手」選擇剛才的資料夾。')
                result=out['result'];latest=dict((getattr(scene,'plugin_data',{}) or {}).get(KEY,{}) or {})
                if latest.get('bridge_project_id')!=pid:raise ValueError('模型的同步設定已改變，本次沒有更改存放位置。請重新確認。')
                # Preserve all current light/layer settings; changing only storage.
                if CONFIG not in latest:
                    from core.history import SetPluginDataCommand
                    latest[CONFIG]=result;history=self.panel.app.viewport.history;history.execute(SetPluginDataCommand(KEY,latest))
                    if history.last_error:raise ValueError(history.last_error)
                    self.panel.save_reminder.mark(scene);self.panel.refresh_save_notice()
                    self.panel.app.viewport.notify_scene_changed();self.panel.app.viewport.update()
                elif latest[CONFIG].get('storage_id')!=result['storage_id']:
                    raise ValueError('模型已改用另一份共用資料，本次沒有更改存放位置。')
                self.panel.settings.setValue('shared_root/'+result['storage_id'],result['root']);self.panel.settings.sync()
                self.panel.settings.setValue('project_shared/'+pid,result['storage_id']);self.panel.settings.sync()
                self.set_notice('設定完成。請儲存這份模型，再交給其他人開啟。\n目前尚未啟動同步，這台電腦原本的資料也仍保留。','success')
                self.progress_bar.setRange(0,100);self.progress_bar.setValue(100)
                self.panel.status.setText(self.notice.text())
            except Exception as exc:
                self.progress_bar.setRange(0,100);self.progress_bar.setValue(0)
                self.set_notice('設定沒有完成，原本的存放位置沒有更改。\n'+str(exc),'error');self.panel.last_error=str(exc);self.panel.status.setText(self.notice.text())
                QMessageBox.warning(self,'存放位置未更改',str(exc))
            finally:
                self.panel.bridge_file_task=False;self.panel.buttons();self.refresh()
                if self.panel.backup_dialog:self.panel.backup_dialog.refresh()
        self.task.finished.connect(finished);self.task.finished.connect(self.task.deleteLater);self.task.start()
        self.show_progress({'phase':'正在檢查來源與目的地，完成前請勿關閉程式或中斷連線'});self.controls()

    def show_progress(self,value):
        phase=value.get('phase','正在處理');total=value.get('total_bytes',0)
        if total:
            self.progress_bar.setRange(0,100);self.progress_bar.setValue(min(99,int(value.get('bytes',0)*100/total)))
            phase+=f"：{value.get('files',0)}/{value.get('total_files',0)} 個檔案，{value.get('bytes',0)/1048576:.1f}/{total/1048576:.1f} MiB"
        elif value.get('total_files'):
            self.progress_bar.setRange(0,100);self.progress_bar.setValue(min(99,int(value.get('files',0)*100/value['total_files'])))
            phase+=f"：{value.get('files',0)}/{value['total_files']} 份"
        else:self.progress_bar.setRange(0,0)
        self.set_notice(phase,'busy')

    def auxiliary(self,action,done,require_stopped=True):
        if self.task is not None or getattr(self.panel,'bridge_file_task',False) or (require_stopped and not self.stopped()):return
        try:project=resolve_project(self.panel.app.scene,self.panel.settings,create_local=False)
        except (OSError,ValueError) as exc:self.set_notice(str(exc),'error');return
        from .backup_tasks import FileTask
        scene=self.panel.app.scene;out={};self.panel.bridge_file_task=True;self.panel.buttons()
        self.task=FileTask(lambda progress:action(project,progress),self,with_progress=True)
        self.task.progress.connect(self.show_progress);self.task.result.connect(lambda result,error:out.update(result=result,error=error))
        def finished():
            self.task=None;self.panel.bridge_file_task=False;self.panel.buttons();self.progress_bar.setRange(0,100)
            if out.get('error'):self.progress_bar.setValue(0);self.set_notice(str(out['error']),'error');self.panel.last_error=str(out['error'])
            elif self.panel.app.scene is scene:self.progress_bar.setValue(100);done(out.get('result'))
            else:self.set_notice('原模型作業已完成，請重新確認目前模型。')
            self.refresh();self.controls()
        self.task.finished.connect(finished);self.task.finished.connect(self.task.deleteLater);self.task.start();self.controls();self.show_progress({'phase':'正在處理'})

    def inspect(self,full):
        from .shared_health import check_project
        self.auxiliary(lambda p,progress:check_project(p,full=full,progress=progress),lambda result:self.set_notice(result['message'],'success'))

    def show_owner(self):
        from .project_store import lock_info
        def done(info):
            text=('電腦：'+str(info.get('host') or '未知')+'；程序：'+str(info.get('pid') or '未知')+'；開始時間：'+(display_time(info['created_at']) if info.get('created_at') else '未知') if info['locked'] else '目前沒有讀到共用占用標記。這不代表可以忽略啟動時的鎖檢查。')
            text+='\n若曾強制關閉或斷網，可能留下中斷鎖。請先讓所有電腦停止 IngeTrazo／背景 Blender，備份資料，再由管理者核對 shared-write.lock/owner.json。確認無寫入者後才可處理鎖；不提供一鍵搶鎖。'
            self.set_notice(text)
        self.auxiliary(lambda p,progress:lock_info(p),done,require_stopped=False)

    def choose_replica(self):
        path=QFileDialog.getExistingDirectory(self,'選擇另一顆磁碟或另一台伺服器',self.replica_root.text())
        if path:self.replica_root.setText(path)

    def apply_replica(self):
        from .backup_replica import save_settings
        root=self.replica_root.text().strip()
        self.auxiliary(lambda p,progress:save_settings(p,root),lambda result:self.set_notice('另一處備份設定已保存；啟動同步後會背景備份。請確認這是不同的實體儲存位置。','success'))

    def replica_copy(self):
        from .backup_replica import copy_pending
        from .bridge_backups import manual_point
        def action(project,progress):
            manual_point(project);return copy_pending(project)
        self.auxiliary(action,lambda result:self.set_notice(f"另一處備份完成，本次新增 {result['copied']} 份。" if result.get('enabled') else '尚未設定另一處備份位置。','success' if result.get('enabled') else 'idle'))

    def closeEvent(self,event):
        if self.task is not None:event.ignore();return
        super().closeEvent(event)
