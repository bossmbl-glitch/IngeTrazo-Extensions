# SPDX-License-Identifier: GPL-3.0-or-later
"""Legacy material reports are available even when Blender never starts."""
import re
import time

SETUP_FILE = 'legacy-material-setup.json'
MATCH_FILE = 'legacy-material-match.json'
TEXT_FILE = '舊材質核對報告.txt'


def setup_path(cache, project_id):
    if isinstance(project_id,str) and re.fullmatch('[0-9a-f]{32}',project_id):
        return cache/'recovery-diagnostics'/(project_id+'.json')
    return None


def setup_report(stage, archive, source, *, error='', issues=None, materials=None):
    return {'format':1, 'stage':stage, 'at':time.time(), 'd5a':archive, 'skp':source,
            'message':error, 'issues':issues or {}, 'catalog_materials':materials}


def match_report(stage, project_id, revision, *, matched=None, issues=None, evidence=None, message=''):
    return {'format':1, 'stage':stage, 'at':time.time(), 'project_id':project_id, 'revision':revision,
            'matched':matched or {}, 'unresolved':issues or {}, 'evidence':evidence or {}, 'message':message}


def report_text(setup, match):
    stages={'validated':'匯出檔已通過讀取與設定驗證', 'validated_with_warnings':'設定已保存，部分材質待核對',
            'setup_failed':'設定或讀取匯出檔失敗',
            'rebound':'已更新 SKP 路徑', 'checking':'正在核對面和材質', 'matched':'本機核對通過',
            'matched_with_warnings':'本機已準備 D5 外觀及 IGZ 來源材質',
            'blocked':'資料或來源未通過檢查，未進入 D5 傳送', 'confirmed':'D5 回報成功並保存橋接配對',
            'confirmed_with_warnings':'D5 已回報成功，未還原的面使用 IGZ 來源材質',
            'send_failed':'已進入傳送或確認階段，但未保存這輪成功紀錄'}
    lines=['D5 舊材質核對報告']
    if setup:
        lines.append('設定｜'+stages.get(setup.get('stage'), '未記錄'))
        for key,label in (('d5a','匯出檔'),('skp','原匯入模型'),('catalog_materials','讀到的材質數'),('message','訊息')):
            if setup.get(key) not in (None,''):
                lines.append(f'{label}：{setup[key]}')
        lines.extend(f'  {name}：{"、".join(fields)}' for name,fields in sorted(setup.get('issues',{}).items()))
    if match:
        lines.append('同步｜'+stages.get(match.get('stage'),'未記錄'))
        if 'source_material_fallback_authorized' in match:
            mode='未能還原的面自動使用 IGZ 來源材質' if match['source_material_fallback_authorized'] else '依本案原有還原流程'
            lines.append('來源材質補送｜'+mode)
        if match.get('revision') is not None:
            lines.append(f"同步版本：{match['revision']}")
        lines.append(f"已對應 {len(match.get('matched',{}))} 款，待核對 {len(match.get('unresolved',{}))} 項")
        if match.get('message'):
            lines.append(match['message'])
        evidence=match.get('evidence',{})
        cache={'cached':'使用有效的已確認紀錄','matcher_updated':'配對規則更新，重新核對',
               'retry_incomplete':'上輪仍有疑義，重新核對','rebuilt_mesh':'模型網格已更新，重新核對',
               'checked_faces':'按位置核對本輪模型面', 'confirmed_faces':'使用橋接檔中已保存的逐面分配',
               'new_archive':'第一次核對這份匯出檔','invalid_cache':'舊紀錄無效，重新核對',
               'unconfirmed':'上輪沒有收到成功回報，重新核對','skp_updated':'原 SKP 材質表已更新，重新核對'}
        if evidence.get('cache') in cache:
            lines.append('比對紀錄｜'+cache[evidence['cache']])
        skp=evidence.get('skp_catalog',{})
        if skp.get('status')=='read':
            lines.append(f"原 SKP｜讀取 {skp['named_slots']} 個具名材質槽")
        elif skp.get('status')=='unavailable':
            lines.append('原 SKP 材質表讀取失敗｜'+skp.get('message',''))
        if 'matched_faces' in evidence:
            lines.append(f"按位置核對｜已對應 {evidence['matched_faces']} 面，待核對 {evidence['unmatched_faces']} 面")
            lines.append(f"本機已套用 {evidence.get('applied_faces', 0)} 面，"
                         f"使用 IGZ 來源材質 {evidence.get('source_fallback_faces', 0)} 面。{evidence.get('appearance_pending_faces', 0)} 面已找到位置但外觀無法還原")
            lines.append('IGZ 材質 → 同位置原 SKP 材質 → D5A 材質')
            lines.extend(f"  {row['igz']} → {row['skp']} → {row['d5']}（{row['faces']} 面）"
                         for row in evidence.get('assignments', ()))
            lines.append('D5A 未使用的材質槽｜' + str(len(evidence.get('unused_d5_slots', ()))))
            lines.extend('  '+name for name in evidence.get('unused_d5_slots', ()))
        if evidence.get('retain_source_uv_for_projected_maps'):
            lines.append('全部有效貼圖採用三向映射，保留 IGZ UV｜'
                         +'、'.join(evidence['retain_source_uv_for_projected_maps']))
        if evidence.get('native_material_templates'):
            lines.append('準備傳送的 D5 材質範本')
            for name, template in sorted(evidence['native_material_templates'].items()):
                fields = '、'.join(evidence.get('native_material_fields', {}).get(name, ()))
                lines.append(f'  {name}｜{template}｜{fields}')
        if evidence.get('material_channels_pending'):
            lines.append('D5A 含有待核對的材質欄位')
            lines.extend(f'  {name}｜{"、".join(fields)}'
                         for name, fields in sorted(evidence['material_channels_pending'].items()))
        if evidence.get('name_matches'):
            lines.append('三方名稱已確認｜'+str(len(evidence['name_matches']))+' 款')
            lines.append('IGZ → 原 SKP → D5A')
            for name,old in sorted(evidence['name_matches'].items()):
                original=evidence.get('name_review',{}).get(name,{}).get('skp',name)
                lines.append(f'  {name} → {original} → {old}')
        for name,reason in sorted(match.get('unresolved',{}).items()):
            detail=evidence.get('materials',{}).get(name,{})
            names=evidence.get('name_review',{}).get(name,{})
            triangles=detail.get('igz_triangles')
            same_name=detail.get('same_name_d5_triangles')
            counts=f'（IGZ {triangles} 個三角面，同名 D5 {same_name} 個）' if triangles is not None and same_name is not None else ''
            description='、'.join(reason) if isinstance(reason,list) else reason
            lines.append(f'  {name}：{description}{counts}')
            name_issue={'duplicate_skp_name':'原 SKP 有重名材質','skp_name_missing':'原 SKP 無同名的材質槽',
                        'ambiguous_d5_name':'D5A 的材質名稱有歧義','d5_name_missing':'D5A 無對應的名稱',
                        'shared_d5_candidate':'多個 IGZ 材質對到同一個 D5A 名稱'}.get(names.get('status'))
            if name_issue:
                lines.append('    三方名稱｜'+name_issue)
            if detail.get('igz_mesh_examples'):
                lines.append('    IGZ 網格範例｜'+'、'.join(detail['igz_mesh_examples'][:3]))
            for candidate,geometry in sorted(detail.get('distinct_geometry',{}).items()):
                lines.append(f"    {candidate}｜去除完全重複的面後，IGZ {geometry['igz_distinct_triangles']} 面，"
                             f"D5 {geometry['d5_distinct_triangles']} 面")
        if match.get('matched'):
            lines.append('IGZ 材質 → D5 材質')
            for name,old in sorted(match['matched'].items()):
                detail=evidence.get('materials',{}).get(name,{})
                proof=f"（{detail.get('method')}）" if detail.get('method') else ''
                lines.append(f'  {name} → {old}{proof}')
    else:
        lines.append('尚無本次設定之後的 Blender 核對紀錄。')
    return '\n'.join(lines)+'\n'
