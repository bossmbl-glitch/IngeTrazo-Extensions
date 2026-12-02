# SPDX-License-Identifier: GPL-3.0-or-later
"""Observe confirmed native saves; never monkey-patch the host save method."""
import copy
from .light_data import KEY

class SaveReminder:
    def __init__(self):self.pending=[]
    def mark(self,scene):
        raw=(getattr(scene,'plugin_data',{}) or {}).get(KEY,{}) or {}
        self.pending=[p for p in self.pending if p['scene'] is not scene]
        self.pending.append({'scene':scene,'config':copy.deepcopy(raw.get('bridge_storage')),
                             'content':getattr(scene,'content_version',None)})
    def text(self,app):
        scene=app.scene
        item=next((p for p in self.pending if p['scene'] is scene),None)
        if item is None:return ''
        raw=(getattr(scene,'plugin_data',{}) or {}).get(KEY,{}) or {}
        if raw.get('bridge_storage')!=item['config']:return '共用設定已變更，請重新確認並儲存模型。'
        window=getattr(app,'window',None)
        viewport=getattr(window,'viewport',None)
        saved=getattr(window,'_saved_content',None)
        path=getattr(window,'_current_path',None)
        current=getattr(scene,'content_version',None)
        if (getattr(viewport,'scene',None) is scene and path and current is not None and item['content'] is not None
                and isinstance(saved,int) and saved>=item['content'] and saved==current):
            self.pending.remove(item);return ''
        return '尚未確認存檔：請儲存這份模型，再交給其他電腦開啟。'
