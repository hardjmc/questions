"""題庫檢查:push 前跑一次,有錯就不要上線。

    python3 tools/validate_bank.py Questions.json

錯誤(會讓 App 顯示壞掉):題號重複、正解超出範圍、格式標記沒成對、$ 沒成對、
數學式大括號不平衡或用了 App 不支援的指令、optionsRich 數量不符、表格欄數不一致、圖片無法解碼。
警告(要人工看一眼):格式版和純文字版的數字對不起來。
"""
import json, re, sys, base64, io
from collections import Counter

KNOWN = {'frac', 'dfrac', 'tfrac', 'sqrt', 'text', 'mathrm', 'left', 'right',
         'times', 'div', 'pm', 'mp', 'cdot', 'le', 'leq', 'ge', 'geq', 'ne', 'neq', 'approx', 'lt', 'gt',
         'pi', 'circ', 'degree', 'angle', 'triangle', 'perp', 'parallel', 'cong', 'sim', 'infty',
         'alpha', 'beta', 'gamma', 'theta', 'Delta', 'lambda', 'mu', 'rightarrow', 'to', 'Rightarrow',
         'therefore', 'because', 'quad'}
TAG = re.compile(r'</?([ubi])>')

def check_markup(s, where, errs):
    stack = []
    for m in TAG.finditer(s):
        t = m.group(1)
        if m.group(0).startswith('</'):
            if not stack or stack[-1] != t: errs.append(f'{where}: 標記 </{t}> 沒有對應的開頭'); return
            stack.pop()
        else:
            stack.append(t)
    if stack: errs.append(f'{where}: 標記 <{stack[-1]}> 沒有結尾')
    body = s.replace('\\$', '')
    if body.count('$') % 2: errs.append(f'{where}: $ 沒有成對'); return
    for expr in re.findall(r'\$([^$]*)\$', body):
        depth = 0
        for ch in expr:
            depth += ch == '{'; depth -= ch == '}'
            if depth < 0: break
        if depth != 0: errs.append(f'{where}: 數學式大括號不平衡:{expr}')
        for cmd in re.findall(r'\\([A-Za-z]+)', expr):
            if cmd not in KNOWN: errs.append(f'{where}: App 不支援的指令 \\{cmd}')

def to_plain(s):
    s = TAG.sub('', s)
    s = re.sub(r'\\sqrt\{([^{}]*)\}', r'√\1', s)
    for _ in range(3): s = re.sub(r'\\frac\{([^{}]*)\}\{([^{}]*)\}', r'\1/\2', s)
    return s.replace('$', '')

# 「故選 B」「答案A正確」「應選（C）」……;後面接小寫字母的是英文單字(故選 Are),不算
ANSWER_LETTER = re.compile(r'(?:故選|應選|答案(?:為|是)?|正解(?:為|是)?)\s*[（(]?([A-D])(?![a-z])')

SUPSUB = str.maketrans('⁰¹²³⁴⁵⁶⁷⁸⁹₀₁₂₃₄₅₆₇₈₉', '01234567890123456789')
def digits(s): return Counter(re.findall(r'\d', s.translate(SUPSUB)))   # x²、L₁ 的上下標也算數字

def main(path):
    d = json.load(open(path)); qs = d['questions'] if isinstance(d, dict) else d
    errs, warns = [], []
    ids = Counter(q['id'] for q in qs)
    errs += [f'題號 {i} 重複 {n} 次' for i, n in ids.items() if n > 1]
    for q in qs:
        i = q['id']
        if not q['options'] or not 0 <= q['answerIndex'] < len(q['options']): errs.append(f'{i}: 正解索引超出範圍')
        for key in ('stem', 'explanation', 'stemRich', 'explanationRich'):
            if key in q and '$' in q[key] or key.endswith('Rich') and key in q: check_markup(q.get(key, ''), f'{i}.{key}', errs)
        if 'optionsRich' in q:
            if len(q['optionsRich']) != len(q['options']): errs.append(f'{i}: optionsRich 數量和 options 不同')
            for k, o in enumerate(q['optionsRich']): check_markup(o, f'{i}.optionsRich[{k}]', errs)
            for k, (r, p) in enumerate(zip(q['optionsRich'], q['options'])):
                if digits(to_plain(r)) != digits(p): warns.append(f'{i}.選項{k}: 數字對不上 「{p}」 vs 「{to_plain(r)}」')
        if 'table' in q:
            t = q['table']; rows = t.get('rows') or []
            width = len(t['header']) if t.get('header') else (len(rows[0]) if rows else 0)
            if not rows: errs.append(f'{i}: 表格沒有資料列')
            for r in rows:
                if len(r) != width: errs.append(f'{i}: 表格某列有 {len(r)} 欄,應為 {width} 欄')
            for cell in (t.get('header') or []) + [c for r in rows for c in r] + ([t['caption']] if t.get('caption') else []):
                check_markup(cell, f'{i}.table', errs)
        if 'explanationRich' in q and digits(to_plain(q['explanationRich'])) != digits(q['explanation']):
            warns.append(f'{i}.詳解: 數字對不上')
        if 'stemRich' in q and 'table' not in q and digits(to_plain(q['stemRich'])) != digits(q['stem']):
            warns.append(f'{i}.題幹: 數字對不上')
        # 1.10 起的欄位
        if len(set(q['options'])) != len(q['options']): errs.append(f'{i}: 選項重複')
        if 'difficulty' in q and q['difficulty'] not in (1, 2, 3): errs.append(f'{i}: difficulty 必須是 1/2/3')
        if 'legacyOrder' in q:
            lo = q['legacyOrder']
            if sorted(lo) != list(range(len(q['options']))): errs.append(f'{i}: legacyOrder 不是選項位置的排列')
        # 詳解裡寫明的正解字母要和 answerIndex 一致(v13 重排選項時曾漏改 69 題)
        for key in ('explanation', 'explanationRich'):
            for m in ANSWER_LETTER.finditer(q.get(key, '')):
                if 'ABCD'.index(m.group(1)) != q['answerIndex']:
                    errs.append(f'{i}.{key}: 寫「{m.group(0)}」但正解是 {"ABCD"[q["answerIndex"]]}')
        if 'listening' in q:
            l = q['listening']
            if not l.get('script') or not l.get('prompt'): errs.append(f'{i}: listening 缺 script 或 prompt')
            elif l['script'] not in q['stem']: errs.append(f'{i}: 舊版相容:stem 要包含聽力原文')
        if 'group' in q:
            g = q['group']
            if not all(g.get(k) for k in ('id', 'title', 'passage')): errs.append(f'{i}: group 缺 id/title/passage')
            if not q.get('groupStem'): errs.append(f'{i}: 題組小題缺 groupStem')
            elif g.get('passage') and g['passage'] not in q['stem']: errs.append(f'{i}: 舊版相容:stem 要包含題組文章')
        elif 'groupStem' in q: errs.append(f'{i}: 有 groupStem 卻沒有 group')
        if q.get('imageData'):
            try:
                from PIL import Image
                Image.open(io.BytesIO(base64.b64decode(q['imageData']))).verify()
            except Exception as e:
                errs.append(f'{i}: 圖片無法解碼({e})')
    # 題組:同組每題的 group 物件要一模一樣
    groups = {}
    for q in qs:
        if 'group' in q:
            gid = q['group'].get('id')
            if gid in groups and groups[gid] != q['group']: errs.append(f'{q["id"]}: 題組 {gid} 內容和同組其他題不一致')
            groups.setdefault(gid, q['group'])
    rich = sum(1 for q in qs if any(k in q for k in ('stemRich', 'optionsRich', 'explanationRich', 'table')))
    print(f'{len(qs)} 題,有格式欄位 {rich} 題,附圖 {sum(1 for q in qs if q.get("imageData"))} 題')
    for w in warns: print('警告', w)
    for e in errs: print('錯誤', e)
    print(f'錯誤 {len(errs)}、警告 {len(warns)}')
    return 1 if errs else 0

if __name__ == '__main__':
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else 'Questions.json'))
