"""data/*.json と index.html の検算をするスクリプト。

使い方:
    python3 tools/check.py             # 通常検算（data/checks.json と index.html に結果を埋め込む）
    python3 tools/check.py --draft     # 作業中モード（読み取り専用。予算・決算の数値検算のみ実行）
    python3 tools/check.py --release   # 公開前検算（読み取り専用。isSample: true やサンプル残存を NG にする）

--release は何も書き込まないため、必ず先に通常検算を実行してください。
index.html に埋め込まれた検算結果が古いままだと --release が NG になります。

どれか 1 つでも合わなければ、終了コード 1 で止まります。
"""
import argparse
import csv
import datetime
import hashlib
import json
import pathlib
import re
import struct
import sys
import urllib.parse
from collections import defaultdict

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from embed import ROOT, embed, load_config, safe_json, valid_muni_code  # noqa: E402

D = ROOT / 'data'
TEMPLATE_REPO = 'bakumon-mirai/local-budget-navi'
SAMPLE_OG_SHA256 = '51d2a9feb7e6884fc3cf89fb266cc5c3a0dd670fc76b3444ecee13cc95dd3c1a'
SAMPLE_PRIMARY_COLOR = '#2f6f8f'
SAMPLE_RUIJI_DESC = '人口5万人未満で、第2次・第3次産業の割合が一定以上の市'
SAMPLE_RUIJI_CRITERIA = [
    '人口規模が近い（おおむね4万〜6万人）',
    '面積と人口密度が近い',
    '財政力指数と人口の推移が近い',
]
SAMPLE_TAX_NOTE = '一般市（3級地）の標準税率（所得割6％・調整控除3％・均等割3,000円）を例にしています。'
ALLOWED_CATEGORIES = ('city', 'designated', 'town', 'ward')
ALLOWED_PROJECTS_MODES = ('all', 'excerpt', 'none')
ALLOWED_FEATURES = {'hojo', 'zeikin', 'kinrin', 'ruiji', 'kikin', 'kenCompare', 'choki', 'gikai', 'prevKessan'}
KYUCHI_TABLE = {1: (350000, 210000), 2: (315000, 189000), 3: (280000, 168000)}
TAX_NUM_RANGES = {
    'perCapita': (0, 20000, '円'),
    'wariBase': (0, 2000000, '円'),
    'wariAdd': (0, 2000000, '円'),
    'kintoBase': (0, 2000000, '円'),
    'kintoAdd': (0, 2000000, '円'),
    'kyuyoMinDeduction': (0, 2000000, '円'),
    'kyuyoMinThreshold': (0, 5000000, '円'),
    'kisoDeduction': (0, 2000000, '円'),
    'spouseIncomeLimitMan': (0, 500, '万円'),
}


def load(name, required=True):
    p = D / f'{name}.json'
    if not p.exists():
        if required:
            raise SystemExit(f'データファイルが見つかりません: {p}')
        return None
    txt = p.read_text(encoding='utf-8').strip()
    if not txt:
        if required:
            raise SystemExit(f'データファイルが空です: {p}')
        return None
    try:
        return json.loads(txt)
    except json.JSONDecodeError as e:
        raise SystemExit(f'{p.name} の JSON 構文エラー（{e.lineno}行目 {e.colno}列目付近）: {e.msg}')


def load_ref(filename):
    """tools/ref/ の参照 JSON を読み込む。ファイルが無い、または空ファイルなら None。"""
    p = ROOT / 'tools' / 'ref' / filename
    if not p.exists():
        return None
    txt = p.read_text(encoding='utf-8').strip()
    if not txt:
        return None
    try:
        obj = json.loads(txt)
    except json.JSONDecodeError as e:
        raise SystemExit(f'tools/ref/{filename} の JSON 構文エラー（{e.lineno}行目 {e.colno}列目付近）: {e.msg}')
    return obj if obj else None


def by(rows, key, val='amount'):
    out = defaultdict(int)
    for r in rows:
        out[r[key]] += r[val]
    return out


def extract_script(html_text, tag_id):
    m = re.search(rf'<script id="{re.escape(tag_id)}">(.*?)</script>', html_text, flags=re.S)
    return m.group(1) if m else None


def find_sample_strings(obj, path='', skip_paths=()):
    hits = []
    if path in skip_paths:
        return hits
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in ('credits',):
                continue
            sub = f'{path}.{k}' if path else k
            if sub in skip_paths:
                continue
            hits.extend(find_sample_strings(v, sub, skip_paths))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            hits.extend(find_sample_strings(v, f'{path}[{i}]', skip_paths))
    elif isinstance(obj, str):
        if 'サンプル' in obj or 'example.github.io' in obj:
            hits.append(path)
    return hits


def expected_category_from_code(code):
    """6 桁の全国地方公共団体コードから想定される category を返す（サンプル 99xxxx は None）。"""
    if not re.fullmatch(r'\d{6}', code) or code.startswith('99'):
        return None
    pref, kind = code[:2], code[2]
    if pref == '13' and kind == '1':
        return 'ward'
    if kind == '1':
        return 'designated'
    if kind == '2':
        return 'city'
    if kind in '34567':
        return 'town'
    return None


def code_errors(code):
    """団体コードの桁数と検査数字を確かめる（サンプル 99xxxx は桁数のみ）。"""
    if not re.fullmatch(r'\d{6}', code):
        return [f'団体コード "{code}" は 6 桁の数字ではありません（5 桁の場合は末尾に検査数字を付けた 6 桁にしてください）']
    if code.startswith('99'):
        return []
    if code[2:5] == '000':
        return [f'団体コード {code} は都道府県コード（対象外）です。市区町村の 6 桁コードを指定してください']
    return [] if valid_muni_code(code) else [f'団体コード {code} の検査数字（6 桁目）が正しくありません']


def wording_errors(cfg):
    """自治体の種類（市・町・村・区）や都道府県と、画面に出る呼称の食い違いを返す。"""
    muni, tax, cmp_cfg = cfg['municipality'], cfg.get('tax', {}), cfg.get('compare', {})
    feat = cfg.get('features', {})
    errs = []
    mtype = str(muni.get('type', ''))
    allowed = {'city': ('市',), 'designated': ('市',), 'town': ('町', '村'), 'ward': ('区',)}.get(muni.get('category'), ())
    if mtype not in allowed:
        return [f'municipality.type "{mtype}" が category="{muni.get("category")}" と合いません']
    if not str(muni.get('name', '')).endswith(mtype):
        errs.append(f'municipality.name "{muni.get("name")}" が「{mtype}」で終わっていません')

    def wrong_kind(text, ok_kinds):
        # 「市町村」「市区町村」「市町」「区分」は総称・一般語なので判定から外す
        t = re.sub(r'市区町村|市町村|市町|区分', '', str(text or ''))
        return any(k in t for k in '市町村区' if k not in ok_kinds)

    targets = [(f'municipality.{k}', muni.get(k), mtype) for k in ('residentTerm', 'taxName', 'bondName')]
    if feat.get('zeikin', True):
        targets.append(('tax.taxName', tax.get('taxName'), mtype))
    if feat.get('ruiji', True):
        kinds = '町村' if mtype in '町村' else mtype
        targets += [(f'compare.{k}', cmp_cfg.get(k), kinds) for k in ('ruijiTabLabel', 'ruijiTitle')]
    for path, text, kinds in targets:
        if not str(text or '').strip():
            errs.append(f'{path} が未設定です')
        elif wrong_kind(text, kinds):
            errs.append(f'{path} "{text}" が「{mtype}」の呼び方と合いません')

    pref = str(muni.get('prefecture', ''))
    if pref[-1:] not in ('都', '道', '府', '県'):
        errs.append(f'municipality.prefecture "{pref}" は都道府県名を省略せずに書いてください')
    else:
        names = [('municipality.prefectureShort', muni.get('prefectureShort')), ('municipality.prefGrantName', muni.get('prefGrantName'))]
        if feat.get('zeikin', True):
            names.append(('tax.prefTaxName', tax.get('prefTaxName')))
        errs += [f'{path} "{v}" が「{pref}」と合いません' for path, v in names if not str(v or '').startswith(pref[-1])]

    # C2: 比較文言に書かれた団体数と kinrinCodes / ruijiCodes の件数を照合（全角数字・「2市3町」合算・「20市のうち5市」対応）
    zen2han = str.maketrans('０１２３４５６７８９', '0123456789')
    unit_pat = r'(?:市町村|市区町村|市町|自治体|団体|市|町|村|区)'
    phrase_pat = re.compile(rf'(?:\d+\s*{unit_pat}\s*)+')
    num_pat = re.compile(rf'(\d+)\s*{unit_pat}')
    for feat_key, codes_key, fields in (
        ('kinrin', 'kinrinCodes', ('kinrinLead', 'kinrinWho')),
        ('ruiji', 'ruijiCodes', ('ruijiLead', 'ruijiWho')),
    ):
        if not feat.get(feat_key, True):
            continue
        n_codes = len(cmp_cfg.get(codes_key, {}) or {})
        for fk in fields:
            txt = str(cmp_cfg.get(fk) or '').translate(zen2han)
            # 「20市のうち」「（20市）のうち」「全国の110団体中」「福岡県の29市」などの母数表記は対象外にする
            cleaned = re.sub(rf'\d+\s*{unit_pat}\s*[）)]?\s*(?:のうち|中)', '', txt)
            cleaned = re.sub(rf'[^\s、。]*[都道府県]の\d+\s*{unit_pat}', '', cleaned)
            for m in phrase_pat.finditer(cleaned):
                total_in_phrase = sum(int(x) for x in num_pat.findall(m.group(0)))
                if total_in_phrase != n_codes:
                    errs.append(f'compare.{fk} の団体数「{m.group(0).strip()}」が {codes_key} の件数（{n_codes}件）と一致しません')
    return errs


def csv_errors(tables):
    """元の JSON が無い CSV や、JSON と中身・行数が違う CSV（消し忘れたサンプル等）を返す。"""
    def read_csv_rows(p):
        with p.open(encoding='utf-8-sig', newline='') as f:
            return list(csv.DictReader(f))

    errs = []
    for p in sorted(D.glob('*.csv')):
        src = 'projects' if p.name == 'kessan_prev.csv' else p.stem
        if not (D / f'{src}.json').exists():
            errs.append(f'{p.name}（元の {src}.json がない）')
            continue
        if src in tables:
            crows = read_csv_rows(p)
            jrows = tables[src]
            if len(crows) != len(jrows):
                errs.append(f'{p.name}（行数が {src}.json と違う: CSV={len(crows)} / JSON={len(jrows)}）')
            elif src == 'projects' and {r.get('name') for r in crows} != {r.get('name') for r in jrows}:
                errs.append(f'{p.name}（事業名が projects.json と違う）')
            elif src == 'rev_kikin' and {r.get('fund') for r in crows} != {r.get('fund') for r in jrows}:
                errs.append(f'{p.name}（基金名が rev_kikin.json と違う）')
    return errs


def contrast_ratio(hex1, hex2='#ffffff'):
    """WCAG 2.1 のコントラスト比を計算する。"""
    def lum(h):
        h = str(h).lstrip('#')
        rgb = []
        for i in (0, 2, 4):
            c = int(h[i:i + 2], 16) / 255.0
            rgb.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
        return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]

    if not (re.fullmatch(r'#[0-9a-fA-F]{6}', str(hex1)) and re.fullmatch(r'#[0-9a-fA-F]{6}', str(hex2))):
        return None
    l1, l2 = lum(hex1), lum(hex2)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def parse_fiscal_year_ad(fy_str):
    """'令和8年度' や 'R8'・'2026年度' から西暦年を返す。解析できなければ None。"""
    s = str(fy_str or '')
    if '令和元' in s:
        return 2019
    m = re.search(r'(?:令和|R)\s*(\d+)', s)
    if m:
        return 2018 + int(m.group(1))
    m = re.search(r'(20\d{2})', s)
    return int(m.group(1)) if m else None


def compare_sync_errors(cmp_, cmp_cfg, muni, feat):
    """C1: compare.json の比較先・類型・年度が site.config.json と一致しているか検証する。"""
    errs = []
    mcode = str(muni['code'])
    mname = muni['name']
    req_years = cmp_cfg.get('years')
    if req_years and cmp_.get('years') != req_years:
        errs.append(f'years が不一致（compare.json={cmp_.get("years")} / config={req_years}）')
    if feat.get('ruiji', True) or feat.get('kikin', True):
        cfg_grp = str(cmp_cfg.get('ruijiGroup') or '').strip()
        if not cfg_grp:
            errs.append('compare.ruijiGroup が未設定です（類似団体区分を設定してください）')
        elif cmp_.get('group') != cfg_grp:
            errs.append(f'ruijiGroup が不一致（compare.json="{cmp_.get("group")}" / config="{cfg_grp}"）')
        if not (cmp_.get('group_total') or 0):
            errs.append('compare.json の group_total が 0 です（compare.ruijiGroup を確認して build_compare.py を再実行してください）')
    if feat.get('kinrin', True):
        cfg_kinrin = cmp_cfg.get('kinrinCodes', {})
        if not cfg_kinrin:
            print('WARN  features.kinrin が ON ですが compare.kinrinCodes が空です（不要なら features.kinrin を false にしてください）', file=sys.stderr)
        if set(cmp_.get('kinrin', [])) != set(cfg_kinrin.keys()):
            errs.append('kinrinCodes が compare.json と不一致（build_compare.py を再実行してください）')
    if feat.get('ruiji', True):
        cfg_ruiji = cmp_cfg.get('ruijiCodes', {})
        if not cfg_ruiji:
            print('WARN  features.ruiji が ON ですが compare.ruijiCodes が空です（不要なら features.ruiji を false にしてください）', file=sys.stderr)
        if set(cmp_.get('ruiji', [])) != set(cfg_ruiji.keys()):
            errs.append('ruijiCodes が compare.json と不一致（build_compare.py を再実行してください）')
    names = cmp_.get('names', {})
    expected_names = {mcode: mname}
    if feat.get('kinrin', True):
        expected_names.update(cmp_cfg.get('kinrinCodes', {}))
    if feat.get('ruiji', True):
        expected_names.update(cmp_cfg.get('ruijiCodes', {}))
    for code, nm in expected_names.items():
        if names.get(code) != nm:
            errs.append(f'比較先の表示名が不一致（{code}: compare.json="{names.get(code)}" / config="{nm}"）')
    if feat.get('kinrin', True) and feat.get('kenCompare', True) and muni.get('category') in ('city', 'designated'):
        if not cmp_.get('ken'):
            if not str(muni.get('prefCode') or '').strip():
                errs.append('features.kenCompare が ON ですが municipality.prefCode が未設定のためランキングデータ（ken）がありません（prefCode を設定して build_compare.py を再実行してください）')
            else:
                errs.append('features.kenCompare が ON ですが compare.json にランキングデータ（ken）がありません（build_compare.py を再実行してください）')
    if (feat.get('ruiji', True) or feat.get('kikin', True)) and (cmp_.get('group_selected') or 0) > 1:
        if not cmp_.get('median') or not cmp_.get('rank'):
            errs.append('compare.json に中央値（median）または順位（rank）がありません（build_compare.py を再実行してください）')
    return errs


def url_errors(site, cmp_cfg, feat):
    """公開に必要な URL が空、または https:// で始まらないものを返す。"""
    urls = [(f'site.{k}', site.get(k)) for k in ('url', 'ogImage', 'repoUrl', 'issuesUrl')]
    if feat.get('ruiji', True):
        urls.append(('compare.hikakuDocUrl', cmp_cfg.get('hikakuDocUrl')))
    return [f'{path} が https:// で始まる URL ではない' for path, v in urls if not re.match(r'https://[^\s/]+', str(v or ''))]


def og_image_errors(site):
    """W4: site.ogImage が指すローカル画像の存在・PNG 形式・寸法・サンプル残存を確かめる。"""
    base = str(site.get('url') or '').rstrip('/') + '/'
    og = str(site.get('ogImage') or '').split('?')[0]
    if base != '/' and og.startswith(base):
        rel = urllib.parse.unquote(og[len(base):]) or 'og.png'
    elif og.endswith('/og.png'):
        rel = 'og.png'
    else:
        return []
    if rel != 'og.png':
        return [f'site.ogImage のパス（{rel}）はリポジトリ直下の og.png にしてください（GitHub Pages 公開時にサブディレクトリはコピーされません）']
    p = ROOT / rel
    if not p.is_file():
        return [f'site.ogImage が指す画像 {rel} がない']
    raw = p.read_bytes()
    if hashlib.sha256(raw).hexdigest() == SAMPLE_OG_SHA256:
        return [f'{rel} がプレースホルダー画像のまま']
    if len(raw) < 24 or raw[:8] != b'\x89PNG\r\n\x1a\n' or raw[12:16] != b'IHDR':
        return [f'{rel} が有効な PNG 画像ではない']
    w, h = struct.unpack('>II', raw[16:24])
    if w < 600 or h < 315:
        return [f'{rel} の寸法が小さすぎます（{w}x{h}、推奨 1200x630 以上・最小 600x315）']
    return []


def number_errors(muni, pop):
    """総額・振り分け額・人口が整数で書かれているかを確かめる。"""
    def is_int(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v // 1

    errs = []
    for k in ('budgetTotalThousand', 'prevBudgetTotalThousand'):
        if not is_int(muni.get(k)) or muni[k] <= 0:
            errs.append(f'site.config.json: municipality.{k} は 30000000 のような正の整数（千円）で書いてください（{muni.get(k)!r}）')
    for k in ('taxToOtherThousand', 'koufukinToKenkokuThousand'):
        v = muni.get(k)
        if v is not None and (not is_int(v) or v < 0):
            errs.append(f'site.config.json: municipality.{k} は 0 以上の整数（千円）で書いてください（{v!r}）')
    if not isinstance(pop, list) or not pop or not isinstance(pop[0], dict):
        errs.append('population.json: 人口の行がありません')
    else:
        for i, r in enumerate(pop, 1):
            v = r.get('population') if isinstance(r, dict) else None
            if not is_int(v) or v <= 0:
                errs.append(f'population.json {i}行目: population は 50000 のような正の整数で書いてください（{v!r}）')
    return errs


def to_rate(tax, key, default):
    """税率を float にする。数値として読めなければ None。"""
    v = tax.get(key, default)
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def validate_schema(rk, rko, kk, ek, eko, pj, hojo):
    """W5: 必須項目・数値型・ID 重複を日本語で分かりやすく検証する。"""
    errs = []

    def check_rows(fname, rows, req_str, req_num):
        for i, r in enumerate(rows, 1):
            if not isinstance(r, dict):
                errs.append(f'{fname} {i}行目: オブジェクトではありません')
                continue
            for k in req_str:
                if not isinstance(r.get(k), str) or not r[k].strip():
                    errs.append(f'{fname} {i}行目: {k} が欠落または空です')
            for k in req_num:
                v = r.get(k)
                if not isinstance(v, (int, float)) or isinstance(v, bool):
                    errs.append(f'{fname} {i}行目: {k} が数値ではありません（{v!r}）')
                elif k in ('amount', 'prev') and v < 0:
                    errs.append(f'{fname} {i}行目: {k} が負の値です（{v!r}）。増減欄を取り違えていないか確認してください')

    check_rows('rev_kan.json', rk, ['kan', 'group'], ['amount', 'prev'])
    check_rows('rev_kou.json', rko, ['kan', 'kou'], ['amount'])
    check_rows('rev_kikin.json', kk, ['fund'], ['amount'])
    for i, r in enumerate(kk, 1):
        if not isinstance(r, dict):
            continue
        if r.get('ippan') is not None:
            iv = r.get('ippan')
            av = r.get('amount')
            if not isinstance(iv, (int, float)) or isinstance(iv, bool) or iv < 0 or (isinstance(av, (int, float)) and iv > av):
                errs.append(f'rev_kikin.json {i}行目: ippan は 0〜amount の数値で書いてください（{iv!r}）')
        if r.get('prev') is not None:
            pv = r.get('prev')
            if not isinstance(pv, (int, float)) or isinstance(pv, bool) or pv < 0:
                errs.append(f'rev_kikin.json {i}行目: prev は null または 0 以上の数値で書いてください（{pv!r}）')
    check_rows('exp_kan.json', ek, ['kan', 'group'], ['amount', 'prev', 'kenkoku', 'chihousai', 'sonota', 'ippan'])
    all_exp_kans = {r.get('kan') for r in ek if isinstance(r, dict) and r.get('kan')}
    for i, r in enumerate(ek, 1):
        if isinstance(r, dict) and r.get('group') != r.get('kan') and r.get('group') in all_exp_kans:
            errs.append(f'exp_kan.json {i}行目: group（{r.get("group")!r}）が別の款名と重複しています（まとめる場合は "その他の款" 等にしてください）')
    check_rows('exp_kou.json', eko, ['kan', 'kou'], ['amount'])
    # W2: 款の重複チェック
    for fname, rows in (('rev_kan.json', rk), ('exp_kan.json', ek)):
        seen_kan = set()
        for i, r in enumerate(rows, 1):
            kn = r.get('kan') if isinstance(r, dict) else None
            if kn in seen_kan:
                errs.append(f'{fname} {i}行目: 款 "{kn}" が重複しています')
            seen_kan.add(kn)
    if hojo:
        check_rows('hojo.json', hojo, ['name', 'proj'], ['amount'])
    if pj:
        check_rows('projects.json', pj, ['id', 'kan', 'kou', 'name'], ['amount'])
        seen = set()
        for i, p in enumerate(pj, 1):
            pid = p.get('id')
            if pid in seen:
                errs.append(f'projects.json {i}行目: id "{pid}" が重複しています')
            seen.add(pid)
            for pk in ('prev_budget', 'prev_kessan'):
                pv = p.get(pk)
                if pv not in (None, ''):
                    if not isinstance(pv, (int, float)) or isinstance(pv, bool):
                        errs.append(f'projects.json {i}行目: {pk} が数値ではありません（{pv!r}）')
                    elif pv < 0:
                        errs.append(f'projects.json {i}行目: {pk} が負の値です（{pv!r}）')
    return errs


def project_notes_errors(notes):
    """projectNotes が {事業名: [文字列 or {b|t,u}]} の形式かを検証する。"""
    if notes is None:
        return []
    if not isinstance(notes, dict):
        return ['site.config.json: projectNotes はオブジェクト（辞書）で書いてください']
    errs = []
    for k, v in notes.items():
        if not isinstance(v, list):
            errs.append(f'site.config.json: projectNotes["{k}"] は文字列ではなく配列で書いてください')
            continue
        for idx, item in enumerate(v):
            if isinstance(item, str):
                continue
            if isinstance(item, dict) and ('b' in item or ('t' in item and 'u' in item)):
                if 'u' in item and not re.match(r'https://[^\s/]+', str(item.get('u') or '')):
                    errs.append(f'site.config.json: projectNotes["{k}"][{idx}].u は https:// で始まる URL を書いてください')
                continue
            errs.append(f'site.config.json: projectNotes["{k}"][{idx}] の形式が不正です（文字列または {{"b":...}} / {{"t":..., "u":...}}）')
    return errs


def main():
    ap = argparse.ArgumentParser()
    mode_grp = ap.add_mutually_exclusive_group()
    mode_grp.add_argument('--release', action='store_true', help='公開前モード（読み取り専用。isSample: true を NG にする）')
    mode_grp.add_argument('--draft', action='store_true', help='作業中モード（読み取り専用。予算・決算の数値検算のみを実行）')
    args = ap.parse_args()

    cfg = load_config()
    if not isinstance(cfg, dict):
        raise SystemExit('site.config.json のルートはオブジェクト（{...}）で指定してください。')
    for req_sec in ('municipality', 'site', 'theme'):
        if not isinstance(cfg.get(req_sec), dict):
            raise SystemExit(f'site.config.json: {req_sec} はオブジェクト（{{...}}）で指定してください（null 不可）。')
    for opt_sec in ('features', 'operator', 'tax', 'compare', 'kikin', 'gikai'):
        if opt_sec in cfg and not isinstance(cfg.get(opt_sec), dict):
            raise SystemExit(f'site.config.json: {opt_sec} はオブジェクト（{{...}}）で指定してください（null 不可）。')
    is_sample = bool(cfg.get('isSample', False))
    projects_mode = cfg.get('projectsMode', 'all')
    feat = cfg.get('features', {})
    muni = cfg['municipality']
    site = cfg['site']
    op = cfg.get('operator', {})
    tax = cfg.get('tax', {})
    theme = cfg['theme']
    cmp_cfg = cfg.get('compare', {})
    mname = str(muni.get('name') or '')
    mcode = str(muni.get('code') or '')
    mcat = muni.get('category', '')
    if mcat == 'prefecture' or muni.get('type') in ('都', '道', '府', '県'):
        raise SystemExit('都道府県はこのテンプレートの当面の対象外です（市区町村向け）。')
    if projects_mode not in ALLOWED_PROJECTS_MODES:
        raise SystemExit(f'projectsMode "{projects_mode}" は無効です（許可値: {", ".join(ALLOWED_PROJECTS_MODES)}）。')
    bad_feat = [k for k, v in feat.items() if k not in ALLOWED_FEATURES or not isinstance(v, bool)]
    if bad_feat:
        raise SystemExit(f'site.config.json: features に未知のキーまたは真偽値（true/false）以外の値があります: {", ".join(bad_feat)}')
    fy = str(muni.get('fiscalYear') or '')
    pfy = str(muni.get('prevFiscalYear') or '')
    tax_name = muni.get('taxName', '市税')
    bond_name = muni.get('bondName', '市債')
    pref_grant = muni.get('prefGrantName', '県支出金')

    rk = load('rev_kan')
    rko = load('rev_kou')
    ek = load('exp_kan')
    eko = load('exp_kou')
    kk = load('rev_kikin')
    pj = [] if projects_mode == 'none' else (load('projects', required=True) or [])
    pop = load('population')
    use_cmp = any(feat.get(k, True) for k in ('kinrin', 'ruiji', 'kikin'))
    use_choki = feat.get('kikin', True) and feat.get('choki', True)
    use_hojo = feat.get('hojo', True)
    use_gikai = feat.get('gikai', True) and projects_mode != 'none'

    cmp_ = load('compare', required=False) if use_cmp else None
    choki = load('choki', required=False) if use_choki else None
    hojo = load('hojo', required=False) if use_hojo else []
    gikai = load('gikai', required=False) if use_gikai else {}

    card = load_ref('kessan_card.json')
    josho = load_ref('josho_tsumitate.json') or {}

    # W5: スキーマ・型・重複の事前検証（エラーなら親切な日本語で終了）
    schema_errs = number_errors(muni, pop) + validate_schema(rk, rko, kk, ek, eko, pj, hojo) + project_notes_errors(cfg.get('projectNotes'))
    if schema_errs:
        print('入力データの形式エラー:')
        for e in schema_errs[:15]:
            print('  NG ', e)
        raise SystemExit(1)

    tax_to_other = int(muni.get('taxToOtherThousand') or 0)
    koufu_to_kenkoku = int(muni.get('koufukinToKenkokuThousand') or 0)
    total = int(muni['budgetTotalThousand'])
    total_prev = int(muni['prevBudgetTotalThousand'])
    def _fmt_oku(val_thousand):
        o10 = round(val_thousand / 10000)
        if o10 >= 100000:
            cho, rem = divmod(o10, 100000)
            return f'{cho:,}兆{rem / 10:,.1f}億円' if rem else f'{cho:,}兆円'
        return f'{o10 / 10:,.1f}億円'

    total_oku = _fmt_oku(total)
    prev_oku = _fmt_oku(total_prev)

    checks = []

    def add(group, label, ok, n, detail=''):
        checks.append({'group': group, 'label': label, 'ok': ok, 'n': n, 'detail': detail})

    # --- 0. データ帰属・サンプル混入・設定漏れ・同期チェック（C1〜C4・W1〜W7） ---
    g0 = 'データ帰属と設定の整合'
    if is_sample:
        sample_ok = (not args.release) and mcode == '992011' and mname == 'サンプル市'
        if args.release:
            detail = '公開前チェック（--release）では isSample: false にして実データへ差し替えてください'
        elif mcode != '992011' or mname != 'サンプル市':
            detail = f'isSample: true のまま実在自治体名・コード（{mname} / {mcode}）へ変更されています'
        else:
            detail = f'code={mcode}（テンプレート確認用）'
        add(g0, 'サンプルモードの整合（実公開時は --release で検証）', sample_ok, 1, detail)
    else:
        # W1: OFF の機能も含めて data/*.json 全体のサンプル残留を検査
        bad_sources = []
        for p in sorted(D.glob('*.json')):
            if p.name == 'checks.json':
                continue
            try:
                obj = json.loads(p.read_text(encoding='utf-8'))
            except json.JSONDecodeError as e:
                raise SystemExit(f'{p.name} の JSON 構文エラー（{e.lineno}行目 {e.colno}列目付近）: {e.msg}')
            if isinstance(obj, list):
                sample_rows = [i for i, r in enumerate(obj, 1) if isinstance(r, dict) and r.get('isSample')]
                if sample_rows:
                    bad_sources.append(f'{p.name}({sample_rows[0]}行目等 {len(sample_rows)}件に "isSample": true が残存)')
            elif isinstance(obj, dict) and (obj.get('isSample') or obj.get('_meta', {}).get('isSample')):
                bad_sources.append(f'{p.name}("isSample": true が残存)')
        if {str(r.get('code')) for r in pop if r.get('code')} - {mcode}:
            bad_sources.append('population.json(code不一致)')
        if cmp_ and str(cmp_.get('self') or '') != mcode:
            bad_sources.append(f'compare.json(self={cmp_.get("self")})')
        if choki and choki.get('_meta', {}).get('code') and str(choki['_meta']['code']) != mcode:
            bad_sources.append('choki.json(code不一致)')
        if card and (card.get('_meta', {}).get('isSample') or (card.get('_meta', {}).get('code') and str(card['_meta']['code']) != mcode)):
            bad_sources.append('tools/ref/kessan_card.json')
        if josho and (josho.get('_isSample') or (josho.get('_code') and str(josho['_code']) != mcode)):
            bad_sources.append('tools/ref/josho_tsumitate.json')
        if total == 30000000 and any(r.get('amount') == 7800000 for r in rk) and any(r.get('amount') == 5800000 for r in rk):
            bad_sources.append('予算額がサンプル市（300億円）のまま')
        all_projects = load('projects', required=False) or []
        if feat.get('prevKessan', True) is False and (D / 'kessan_prev.csv').exists():
            bad_sources.append('kessan_prev.csv（prevKessan: false のため削除してください）')
        bad_sources.extend(csv_errors({
            'rev_kan': rk, 'rev_kou': rko, 'rev_kikin': kk,
            'exp_kan': ek, 'exp_kou': eko, 'projects': all_projects, 'population': pop,
        }))
        add(
            g0,
            f'実データモードで架空サンプルや別自治体のデータ（code≠{mcode}）が混入していない',
            len(bad_sources) == 0,
            1,
            '混入なし' if not bad_sources else '要差し替え/削除：' + '、'.join(bad_sources),
        )

        # C1 & C2 & C3 & W1 & W2 & W3 & W4 & W10: 設定の書き換え忘れ・サンプル既定値チェック
        cfg_bad = []
        skip_paths = set()
        if not use_gikai:
            skip_paths.add('gikai')
        if not use_hojo:
            skip_paths.add('hojo')
        if not feat.get('zeikin', True):
            skip_paths.add('tax')
        if not feat.get('kikin', True):
            skip_paths.add('kikin')
        if projects_mode == 'none':
            skip_paths.add('projectNotes')
        if not use_cmp:
            skip_paths.add('compare')
        else:
            if not feat.get('kinrin', True):
                skip_paths.update({'compare.kinrinTitle', 'compare.kinrinLead', 'compare.kinrinDisclaimer', 'compare.kinrinWho', 'compare.kinrinCodes', 'compare.kenTitle', 'compare.kenNote'})
            elif not feat.get('kenCompare', True):
                skip_paths.update({'compare.kenTitle', 'compare.kenNote'})
            if not feat.get('ruiji', True):
                skip_paths.update({'compare.ruijiTitle', 'compare.ruijiTabLabel', 'compare.ruijiLead', 'compare.ruijiWho', 'compare.ruijiGroup', 'compare.ruijiGroupDesc', 'compare.ruijiCodes', 'compare.ruijiCriteria', 'compare.ruijiNote', 'compare.hikakuDocUrl'})
        def src_enabled(s):
            sf = s.get('feature')
            if not sf:
                return True
            lst = sf if isinstance(sf, list) else [sf]
            return any(feat.get(k, True) for k in lst)
        srcs = cfg.get('sources', [])
        active_srcs = [s for s in srcs if src_enabled(s)]
        for i, s in enumerate(srcs):
            if not src_enabled(s):
                skip_paths.add(f'sources[{i}]')
        sample_cfg_hits = find_sample_strings(cfg, skip_paths=skip_paths)
        if sample_cfg_hits:
            cfg_bad.append(f'サンプル文言残存({len(sample_cfg_hits)}か所: ' + ', '.join(sample_cfg_hits) + ')')
        if use_hojo and not str((cfg.get('hojo') or {}).get('methodNote') or '').strip():
            cfg_bad.append('hojo.methodNote（補助金の抽出方法の説明）が未設定')
        if use_gikai and not str((cfg.get('gikai') or {}).get('methodNote') or '').strip():
            cfg_bad.append('gikai.methodNote（議会言及の集計方法の説明）が未設定')
        gikai_tpl = str((cfg.get('gikai') or {}).get('minuteUrlTemplate') or '').strip()
        if use_gikai and gikai_tpl and not re.match(r'https://[^\s/]+', gikai_tpl):
            cfg_bad.append('gikai.minuteUrlTemplate は https:// で始まる URL を書いてください')
        if not op.get('name') or '運営者名' in str(op.get('name')) or '書き換えてください' in str(op.get('name')):
            cfg_bad.append('operator.name が未設定')
        disclaimer = str(op.get('disclaimer') or '')
        if not re.search(r'非公式|公式(?:サイト|ページ)?(?:では|じゃ)(?:あり|ござい)ません|公式のものでは(?:あり|ござい)ません', disclaimer):
            cfg_bad.append('operator.disclaimer に公式サイトではない（非公式）旨の否定表現がない')
        if '当初予算' not in disclaimer or not ('補正' in disclaimer or '決算' in disclaimer):
            cfg_bad.append('operator.disclaimer に当初予算であり補正・決算とは異なる旨がない')
        # 「架空請求」などの正当な語があるため、運営者欄と有効な出典欄だけを見る
        if any('架空' in str(t) for t in (disclaimer, muni.get('budgetSourceLabel', ''), *(s.get('label', '') for s in active_srcs))):
            cfg_bad.append('免責文または出典名に「架空」の文言が残っている')
        for k in ('repoUrl', 'issuesUrl'):
            if TEMPLATE_REPO in str(site.get(k, '')):
                cfg_bad.append(f'site.{k} がテンプレート配布元のまま')
        if feat.get('ruiji', True) and TEMPLATE_REPO in str(cmp_cfg.get('hikakuDocUrl', '')):
            cfg_bad.append('compare.hikakuDocUrl がテンプレート配布元のまま')
        budget_srcs = [s for s in active_srcs if s.get('role') == 'budget']
        if not budget_srcs or not any(str(s.get('url', '')).startswith('https://') for s in budget_srcs):
            cfg_bad.append('予算書の出典（role: budget）に公式 URL（https://）がない')
        bad_src_urls = [s.get('label', '?') for s in active_srcs if s.get('url') and not re.match(r'https://[^\s/]+', str(s.get('url')))]
        if bad_src_urls:
            cfg_bad.append(f'sources の url が https:// で始まらない（{"、".join(bad_src_urls[:3])}）')
        if str(theme.get('primary', '')).lower() == SAMPLE_PRIMARY_COLOR:
            cfg_bad.append('theme.primary がテンプレート既定色のまま')
        cr_accent = contrast_ratio(theme.get('primaryAccent', ''), '#ffffff')
        if cr_accent is not None and cr_accent < 4.5:
            cfg_bad.append(f'theme.primaryAccent の白背景とのコントラスト比が不足（{cr_accent:.2f}:1、4.5:1 以上を推奨）')
        if theme.get('rowHighlight') is not None and not re.fullmatch(r'#[0-9a-fA-F]{6}', str(theme.get('rowHighlight'))):
            cfg_bad.append(f'theme.rowHighlight が #RRGGBB 形式ではない（{theme.get("rowHighlight")!r}）')
        fund_colors = [str(theme.get(k, '')).lower() for k in ('c0', 'c1', 'c2', 'c3')]
        low_c = [k for k, col in zip(('c0', 'c1', 'c2', 'c3'), fund_colors) if (contrast_ratio(col, '#ffffff') or 0) < 1.5]
        if low_c:
            cfg_bad.append(f'theme.{",".join(low_c)} が白に近すぎて図が見えにくい')
        if len(set(fund_colors)) == 1:
            cfg_bad.append('theme.c0〜c3 がすべて同じ色です')
        elif all(re.fullmatch(r'#[0-9a-f]{6}', c) for c in fund_colors):
            rgbs = [(int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)) for c in fund_colors]
            close_pairs = [
                f'c{i}・c{j}'
                for i in range(4) for j in range(i + 1, 4)
                if ((rgbs[i][0] - rgbs[j][0]) ** 2 + (rgbs[i][1] - rgbs[j][1]) ** 2 + (rgbs[i][2] - rgbs[j][2]) ** 2) ** 0.5 < 70
            ]
            if close_pairs:
                cfg_bad.append(f'theme の財源色どうしが近すぎて区別しにくい（{"、".join(close_pairs)}）')
        cfg_bad.extend(url_errors(site, cmp_cfg, feat))
        cfg_bad.extend(og_image_errors(site))
        if feat.get('ruiji', True):
            if cmp_cfg.get('ruijiGroupDesc') == SAMPLE_RUIJI_DESC:
                cfg_bad.append('compare.ruijiGroupDesc がサンプル文のまま')
            criteria = cmp_cfg.get('ruijiCriteria') or []
            if criteria == SAMPLE_RUIJI_CRITERIA or any('おおむね4万〜6万人' in str(x) for x in criteria):
                cfg_bad.append('compare.ruijiCriteria がサンプル文のまま')
            hikaku_p = ROOT / 'docs' / 'hikaku.md'
            if hikaku_p.is_file():
                htxt = hikaku_p.read_text(encoding='utf-8', errors='ignore')
                if any(w in htxt for w in ('サンプル市', 'サンプル県', 'ひかり市')):
                    cfg_bad.append('docs/hikaku.md にサンプル市の記述が残っている')
        if feat.get('zeikin', True) and SAMPLE_TAX_NOTE in str(tax.get('sourceNote', '')):
            cfg_bad.append('tax.sourceNote がサンプル文のまま')
        add(g0, 'site.config.json・配色・og.png のプレースホルダーがすべて書き換えられている', len(cfg_bad) == 0, 1, 'すべて設定済み' if not cfg_bad else '、'.join(cfg_bad))

    # C2: projectsMode・自治体区分（category）・団体コード・税率・級地の厳密整合
    cat_errs = code_errors(mcode)
    if projects_mode not in ALLOWED_PROJECTS_MODES:
        cat_errs.append(f'projectsMode "{projects_mode}" は無効（許可値: {", ".join(ALLOWED_PROJECTS_MODES)}）')
    pref_code = str(muni.get('prefCode') or '')
    if pref_code and pref_code != mcode[:2]:
        cat_errs.append(f'prefCode "{pref_code}" が団体コード {mcode} の先頭 2 桁と一致しません')
    if mcat not in ALLOWED_CATEGORIES:
        cat_errs.append(f'category "{mcat}" は無効（許可値: {", ".join(ALLOWED_CATEGORIES)}）')
    exp_cat = expected_category_from_code(mcode)
    if exp_cat and mcat != exp_cat:
        cat_errs.append(f'団体コード {mcode} は category="{exp_cat}" であるべきですが "{mcat}" になっています')
    if re.fullmatch(r'\d{6}', mcode) and not mcode.startswith('99'):
        pref_idx = int(mcode[:2])
        pref_list = [
            '北海道', '青森県', '岩手県', '宮城県', '秋田県', '山形県', '福島県',
            '茨城県', '栃木県', '群馬県', '埼玉県', '千葉県', '東京都', '神奈川県',
            '新潟県', '富山県', '石川県', '福井県', '山梨県', '長野県', '岐阜県',
            '静岡県', '愛知県', '三重県', '滋賀県', '京都府', '大阪府', '兵庫県',
            '奈良県', '和歌山県', '鳥取県', '島根県', '岡山県', '広島県', '山口県',
            '徳島県', '香川県', '愛媛県', '高知県', '福岡県', '佐賀県', '長崎県',
            '熊本県', '大分県', '宮崎県', '鹿児島県', '沖縄県',
        ]
        if 1 <= pref_idx <= 47:
            exp_pref = pref_list[pref_idx - 1]
            if str(muni.get('prefecture') or '').strip() != exp_pref:
                cat_errs.append(f'団体コード {mcode} の都道府県は「{exp_pref}」ですが prefecture="{muni.get("prefecture")}" になっています')
    if feat.get('zeikin', True) and mcat in ALLOWED_CATEGORIES:
        if tax.get('rate') is None or tax.get('adjustmentRate') is None:
            cat_errs.append('tax.rate と tax.adjustmentRate は省略せず数値で明記してください（一般市町村・特別区: 0.06 / 0.03、政令市: 0.08 / 0.04）')
        else:
            rate = to_rate(tax, 'rate', None)
            adj = to_rate(tax, 'adjustmentRate', None)
            if rate is None or adj is None:
                cat_errs.append('tax.rate / tax.adjustmentRate は 0.06 のような数値で書いてください（"6%" は不可）')
            elif mcat == 'designated':
                if not (0.075 <= rate <= 0.09):
                    cat_errs.append(f'政令指定都市の所得割率が想定外（{round(rate * 1000) / 10}%、標準 8%）')
                if not (0.035 <= adj <= 0.045):
                    cat_errs.append(f'政令指定都市の調整控除率が想定外（{round(adj * 1000) / 10}%、標準 4%）')
            else:
                if not (0.055 <= rate <= 0.065):
                    cat_errs.append(f'一般市町村・特別区の所得割率が想定外（{round(rate * 1000) / 10}%、標準 6%）')
                if not (0.025 <= adj <= 0.035):
                    cat_errs.append(f'一般市町村・特別区の調整控除率が想定外（{round(adj * 1000) / 10}%、標準 3%）')
        kyuchi = tax.get('kyuchi')
        if isinstance(kyuchi, bool) or kyuchi not in KYUCHI_TABLE:
            cat_errs.append(f'tax.kyuchi（級地）は 1・2・3 のいずれかを整数で指定してください（現在: {kyuchi!r}）')
        else:
            kb_exp, ka_exp = KYUCHI_TABLE[kyuchi]
            has_override_url = bool(re.match(r'https://[^\s/]+', str(tax.get('kintoOverrideUrl') or '')))
            if tax.get('kintoBase') is not None and tax.get('kintoBase') != kb_exp and not has_override_url:
                cat_errs.append(f'tax.kintoBase={tax.get("kintoBase")} が {kyuchi}級地（{kb_exp}）と一致しません（条例の独自基準を使う場合は tax.kintoOverrideUrl に根拠 URL を記入してください）')
            if tax.get('kintoAdd') is not None and tax.get('kintoAdd') != ka_exp and not has_override_url:
                cat_errs.append(f'tax.kintoAdd={tax.get("kintoAdd")} が {kyuchi}級地（{ka_exp}）と一致しません（条例の独自基準を使う場合は tax.kintoOverrideUrl に根拠 URL を記入してください）')
        # C1: tax の金額・控除項目すべてが数値型かつ妥当な範囲かを検証
        for tk, (lo, hi, unit) in TAX_NUM_RANGES.items():
            if tk in tax and tax[tk] is not None:
                tv = tax[tk]
                if not isinstance(tv, (int, float)) or isinstance(tv, bool) or not (lo <= tv <= hi):
                    cat_errs.append(f'tax.{tk} は {lo}〜{hi}{unit} の数値で書いてください（現在: {tv!r}）')
    # W6 & W2: 必須表示項目・fiscalYear / fiscalYearShort・ruijiCriteria 型・R9 税制改正チェック
    if not str(site.get('name') or '').strip():
        cat_errs.append('site.name が未設定です')
    if not fy.strip():
        cat_errs.append('municipality.fiscalYear が未設定です（例：令和8年度）')
    if not pfy.strip():
        cat_errs.append('municipality.prevFiscalYear が未設定です（例：令和7年度）')
    if not str(muni.get('budgetSourceLabel') or '').strip():
        cat_errs.append('municipality.budgetSourceLabel が未設定です')
    rcrit = cmp_cfg.get('ruijiCriteria')
    if rcrit is not None and (not isinstance(rcrit, list) or not all(isinstance(x, str) for x in rcrit)):
        cat_errs.append('compare.ruijiCriteria は文字列の配列（[...]）で書いてください')
    fy_ad = parse_fiscal_year_ad(fy)
    pfy_ad = parse_fiscal_year_ad(pfy)
    if fy_ad and pfy_ad and (fy_ad - pfy_ad != 1):
        cat_errs.append(f'municipality.prevFiscalYear（{pfy}）が fiscalYear（{fy}）の前年度ではありません')
    fy_short = str(muni.get('fiscalYearShort') or '').strip()
    pfy_short = str(muni.get('prevFiscalYearShort') or '').strip()
    if not fy_short:
        cat_errs.append('municipality.fiscalYearShort が未設定です（例：R8）')
    elif fy_ad and parse_fiscal_year_ad(fy_short) != fy_ad:
        cat_errs.append(f'municipality.fiscalYearShort（{fy_short}）が fiscalYear（{fy}）と一致しません')
    if not pfy_short:
        cat_errs.append('municipality.prevFiscalYearShort が未設定です（例：R7）')
    elif pfy_ad and parse_fiscal_year_ad(pfy_short) != pfy_ad:
        cat_errs.append(f'municipality.prevFiscalYearShort（{pfy_short}）が prevFiscalYear（{pfy}）と一致しません')
    bsl = str(muni.get('budgetSourceLabel') or '')
    bsl_years = {parse_fiscal_year_ad(m.group(0)) for m in re.finditer(r'令和元|(?:令和|R)\s*\d+|20\d{2}', bsl)}
    bsl_years.discard(None)
    if fy_ad and bsl_years and fy_ad not in bsl_years:
        print(f'WARN  municipality.budgetSourceLabel の年度（{bsl}）が fiscalYear（{fy}）と異なります', file=sys.stderr)
    for lbl_path, lbl_txt in (
        ('site.description', site.get('description')),
        ('site.ogDescription', site.get('ogDescription')),
        ('projectsLead', cfg.get('projectsLead')),
        ('operator.disclaimer', op.get('disclaimer')),
    ):
        t_str = str(lbl_txt or '')
        t_years = {parse_fiscal_year_ad(m.group(0)) for m in re.finditer(r'令和元|(?:令和|R)\s*\d+|20\d{2}', t_str)}
        t_years.discard(None)
        if fy_ad and t_years and fy_ad not in t_years:
            print(f'WARN  {lbl_path} に含まれる年度が fiscalYear（{fy}）と異なります', file=sys.stderr)
    budget_src_years = set()
    has_budget_src_with_year = False
    for src_i, src in enumerate(cfg.get('sources') or []):
        s_lbl = str((src or {}).get('label') or '')
        if '予算' in s_lbl and '決算' not in s_lbl:
            s_years = {parse_fiscal_year_ad(m.group(0)) for m in re.finditer(r'令和元|(?:令和|R)\s*\d+|20\d{2}', s_lbl)}
            s_years.discard(None)
            if s_years:
                has_budget_src_with_year = True
                budget_src_years.update(s_years)
                allowed_src_years = {y for y in (fy_ad, pfy_ad) if y}
                if fy_ad and not (s_years & allowed_src_years):
                    print(f'WARN  sources[{src_i}].label の年度（{s_lbl}）が fiscalYear（{fy}）と異なります', file=sys.stderr)
    if fy_ad and has_budget_src_with_year and fy_ad not in budget_src_years:
        print(f'WARN  sources の予算書出典に fiscalYear（{fy}）が含まれていません', file=sys.stderr)
    builtin_kan_descs = {
        '民生費', '保健福祉費', 'こども育成費', '環境費', '経済観光文化費', '港湾費',
        '市民費', '住宅都市費', '道路下水道費', '労働費', '災害復旧費', '諸支出金',
        '予備費', '教育費', '衛生費', '総務費', '土木費', '警察費', '公債費',
        '商工費', '消防費', '農林水産業費', '議会費',
    }
    kan_descs = cfg.get('kanDescriptions') if isinstance(cfg.get('kanDescriptions'), dict) else {}
    missing_kan_descs = [
        r['kan'] for r in ek
        if r.get('kan') and r['kan'] not in builtin_kan_descs
        and r['kan'] not in kan_descs
    ]
    if missing_kan_descs:
        print(
            f'WARN  exp_kan.json の款「{"・".join(missing_kan_descs)}」の説明が未登録です。'
            'site.config.json の kanDescriptions に説明を追記してください（短い説明を分ける場合は kanShortDescriptions も設定可）',
            file=sys.stderr,
        )
    if feat.get('zeikin', True) and tax.get('incomeYearLabel'):
        inc_ad = parse_fiscal_year_ad(tax.get('incomeYearLabel'))
        if fy_ad and inc_ad and (fy_ad - inc_ad != 1):
            cat_errs.append(f'tax.incomeYearLabel（{tax.get("incomeYearLabel")}）が fiscalYear（{fy}）の前年ではありません')
    if feat.get('zeikin', True) and fy_ad and fy_ad >= 2027:
        r9_bad = []
        kmd = tax.get('kyuyoMinDeduction')
        if kmd is None or (isinstance(kmd, (int, float)) and kmd <= 650000):
            r9_bad.append('kyuyoMinDeduction（例：740000）')
        kmt = tax.get('kyuyoMinThreshold')
        if kmt is None or (isinstance(kmt, (int, float)) and kmt <= 1900000):
            r9_bad.append('kyuyoMinThreshold（例：2200000）')
        sil = tax.get('spouseIncomeLimitMan')
        if sil is None or (isinstance(sil, (int, float)) and sil <= 123):
            r9_bad.append('spouseIncomeLimitMan（例：136）')
        if r9_bad:
            cat_errs.append(f'令和9年度（2027年度）以降の税制改正に合わせて {"・".join(r9_bad)} を更新してください')
    add(g0, '自治体区分・団体コード・個人住民税率/調整控除/級地が整合している', len(cat_errs) == 0, 1, f'category={mcat}, code={mcode}' if not cat_errs else '、'.join(cat_errs))

    word_errs = wording_errors(cfg)
    add(g0, '市・町・村・区や都道府県の呼び方が自治体区分と合っている', len(word_errs) == 0, 1, 'すべて一致' if not word_errs else '、'.join(word_errs))

    # W4 & W6 & W7 & C1: 有効タブのデータ存在・必須項目・compare.json 整合チェック
    req_bad = []
    def _pop_date_key(r):
        m = re.fullmatch(r'(\d{4})-(\d{1,2})-(\d{1,2})', str(r.get('date') or ''))
        return (int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else (0, 0, 0)

    latest_pop = max(pop, key=_pop_date_key) if pop else None
    if not latest_pop or not latest_pop.get('population') or int(latest_pop['population']) <= 0:
        req_bad.append('population.json の人口が未設定')
    else:
        pop_val = int(latest_pop['population'])
        if pop_val < 50:
            req_bad.append(f'population.json の人口が極端に小さい（{pop_val}人）')
        pop_date = str(latest_pop.get('date', ''))
        m_dt = re.fullmatch(r'(\d{4})-(\d{1,2})-(\d{1,2})', pop_date)
        if not m_dt:
            req_bad.append('population.json の date が YYYY-MM-DD 形式ではない')
        else:
            try:
                dt_obj = datetime.date(int(m_dt.group(1)), int(m_dt.group(2)), int(m_dt.group(3)))
            except ValueError:
                req_bad.append(f'population.json の date（{pop_date}）が実在しない日付です')
            else:
                if fy_ad and not (fy_ad - 2 <= dt_obj.year <= fy_ad + 1):
                    req_bad.append(f'population.json の基準日（{pop_date}）が対象年度（{fy}）と大きくずれている')
    if feat.get('kinrin', True) and mcode in (cmp_cfg.get('kinrinCodes') or {}):
        req_bad.append(f'compare.kinrinCodes に自団体コード（{mcode}）が含まれています')
    if feat.get('ruiji', True) and mcode in (cmp_cfg.get('ruijiCodes') or {}):
        req_bad.append(f'compare.ruijiCodes に自団体コード（{mcode}）が含まれています')
    if use_cmp and cmp_ is None:
        req_bad.append('比較/基金タブが ON だが data/compare.json がない')
    if use_choki and choki is None:
        req_bad.append('長期推移が ON だが data/choki.json がない')
    if use_hojo and (hojo is None or len(hojo) == 0):
        req_bad.append('補助金タブが ON だが data/hojo.json がない/空')
    if use_gikai and (gikai is None or not any(k != '_meta' for k in gikai)):
        req_bad.append('議会言及が ON だが data/gikai.json がない/空')
    if cmp_:
        if cmp_.get('self') not in cmp_.get('series', {}):
            req_bad.append('compare.json の self が series に存在しない')
        else:
            req_bad.extend(compare_sync_errors(cmp_, cmp_cfg, muni, feat))
            latest_y = (cmp_.get('years') or [None])[-1]
            cmp_pop = cmp_['series'][cmp_['self']].get(latest_y, {}).get('pop') if latest_y else None
            if latest_pop and latest_pop.get('population') and cmp_pop:
                ratio = int(latest_pop['population']) / cmp_pop
                if not (0.85 <= ratio <= 1.15):
                    req_bad.append(f'population.json（{int(latest_pop["population"]):,}人）と総務省人口（{cmp_pop:,}人）が15%超乖離している')
                elif not (0.95 <= ratio <= 1.05):
                    print(
                        f'WARN  population.json（{int(latest_pop["population"]):,}人）と総務省人口（{cmp_pop:,}人）が5%超乖離しています（差: {(ratio - 1) * 100:+.1f}%）',
                        file=sys.stderr,
                    )
    # W2: 事業名・事業 ID の参照整合（黙って消えるのを防ぐ）
    if pj:
        pj_names = {p['name'] for p in pj}
        pj_ids = {p['id'] for p in pj}
        res_proj = str(cfg.get('kikin', {}).get('reserveProjectName') or '').strip()
        if feat.get('kikin', True) and res_proj and res_proj not in pj_names:
            req_bad.append(f'kikin.reserveProjectName "{res_proj}" が projects.json に見つからない')
        bad_notes = [k for k in (cfg.get('projectNotes') or {}) if k not in pj_names]
        if bad_notes:
            req_bad.append(f'projectNotes の事業名が projects.json にない（{"、".join(bad_notes[:5])}）')
        if use_hojo and hojo and projects_mode == 'all':
            bad_hojo = sorted({h['proj'] for h in hojo if h.get('proj') not in pj_names})
            if bad_hojo:
                req_bad.append(f'hojo.json の proj が projects.json にない（{"、".join(bad_hojo[:5])}）')
        if use_gikai and gikai:
            bad_gk = [k for k in gikai if k != '_meta' and k not in pj_ids]
            if bad_gk:
                req_bad.append(f'gikai.json の事業 ID が projects.json にない（{"、".join(bad_gk[:5])}）')
            bad_gk_n = [
                k for k, v in gikai.items()
                if k != '_meta' and (not isinstance(v, dict) or not isinstance(v.get('n'), int) or isinstance(v.get('n'), bool) or v['n'] < 1)
            ]
            if bad_gk_n:
                req_bad.append(f'gikai.json の件数 n が 1 以上の整数でない項目があります（{"、".join(bad_gk_n[:5])}）')
    add(g0, '有効なタブのデータ・比較設定・必須項目がすべて揃っている', len(req_bad) == 0, 1, 'すべて正常' if not req_bad else '、'.join(req_bad))

    # C1 & C3: index.html の robots タグと埋め込みデータ同期チェック
    html_text = (ROOT / 'index.html').read_text(encoding='utf-8')
    robots_tags = re.findall(r'<meta name="robots" content="(.*?)">', html_text)
    expected_robots = 'noindex, nofollow' if is_sample else 'index, follow'
    robots_ok = (len(robots_tags) == 1 and robots_tags[0] == expected_robots)
    add(g0, 'index.html の robots メタタグが 1 つで isSample と一致', robots_ok, 1, f'{robots_tags}（期待: {expected_robots}）')

    html_errs = []
    if re.search(r'^(?:<<<<<<< |=======$|>>>>>>> )', html_text, flags=re.M):
        html_errs.append('Git の衝突マーカー（<<<<<<< 等）が残存')
    for m_src in re.finditer(r'<script[^>]+src="([^"]+)"', html_text):
        src_val = m_src.group(1).strip()
        if src_val and not re.match(r'^https?://', src_val):
            if not (ROOT / src_val.split('?')[0]).is_file():
                html_errs.append(f'存在しないスクリプト参照({src_val})')
    add(
        g0,
        'index.html に衝突マーカー残存・欠落スクリプト参照がない',
        len(html_errs) == 0,
        1,
        '正常' if not html_errs else '、'.join(html_errs) + '（docs/fork-guide.md のセクション 6 を参照し、テンプレート側の index.html を採用して再同期してください）',
    )

    stale = []
    if extract_script(html_text, 'site-config') != f'window.SITE_CONFIG = {safe_json(cfg)};':
        stale.append('site-config')
    pj_embed = (
        [{k: v for k, v in p.items() if k not in ('prev_kessan', 'prev_page')} for p in pj]
        if feat.get('prevKessan', True) is False else pj
    )
    expected_dash = {'rev_kan': rk, 'rev_kou': rko, 'rev_kikin': kk, 'exp_kan': ek, 'exp_kou': eko, 'projects': pj_embed, 'population': pop}
    if extract_script(html_text, 'dash-data') != f'dash._load({safe_json(expected_dash)});':
        stale.append('dash-data')
    if extract_script(html_text, 'cmp-data') != f'window.KM_CMP = {safe_json(cmp_)};':
        stale.append('cmp-data')
    if extract_script(html_text, 'choki-data') != f'window.KM_CHOKI = {safe_json(choki)};':
        stale.append('choki-data')
    if extract_script(html_text, 'hojo-data') != f'window.KM_HOJO = {safe_json(hojo or [])};':
        stale.append('hojo-data')
    if extract_script(html_text, 'gikai-data') != f'window.KM_GIKAI = {safe_json(gikai or {})};':
        stale.append('gikai-data')
    m_theme = re.search(r'/\* THEME-START \*/(.*?)/\* THEME-END \*/', html_text, flags=re.S)
    theme_block = m_theme.group(1) if m_theme else ''
    for css_var, cfg_key in (
        ('--theme-primary', 'primary'), ('--theme-primary-accent', 'primaryAccent'),
        ('--theme-highlight', 'highlight'), ('--theme-danger', 'danger'),
        ('--km-c0', 'c0'), ('--km-c1', 'c1'), ('--km-c2', 'c2'), ('--km-c3', 'c3'),
    ):
        expected_line = f'{css_var}: {theme.get(cfg_key)};'
        if expected_line not in theme_block:
            stale.append(f'theme({cfg_key})')
            break
    add(
        g0,
        'index.html の埋め込みデータ・配色が site.config.json / data/*.json と一致',
        len(stale) == 0,
        7,
        'すべて同期済み' if not stale else '未同期（python3 tools/build_site.py を実行）：' + '、'.join(stale),
    )

    # --- 1. 当初予算（一般会計） ---
    g = f'{fy} 当初予算（一般会計）'
    s = sum(r['amount'] for r in rk)
    add(g, f'歳入の款の合計＝予算書の総額（{total_oku}）', s == total, 1, f'{s:,}千円')
    s = sum(r['prev'] for r in rk)
    add(g, f'歳入の款の前年度の合計＝{pfy}当初の総額（{prev_oku}）', s == total_prev, 1, f'{s:,}千円')
    s = sum(r['amount'] for r in ek)
    add(g, '歳出の款の合計＝予算書の総額', s == total, 1, f'{s:,}千円')
    s = sum(r['prev'] for r in ek)
    add(g, f'歳出の款の前年度の合計＝{pfy}当初の総額', s == total_prev, 1, f'{s:,}千円')

    ok = [r for r in ek if r['kenkoku'] + r['chihousai'] + r['sonota'] + r['ippan'] == r['amount']]
    add(g, '歳出の款ごとに、財源内訳4つ（国県支出金・地方債・その他・一般財源）の合計＝款の額', len(ok) == len(ek), len(ek), f'{len(ok)}/{len(ek)}')

    for side, kan, kou in [('歳入', rk, rko), ('歳出', ek, eko)]:
        sk = by(kou, 'kan')
        known_kan = {r['kan'] for r in kan}
        extra_kan = sorted({r['kan'] for r in kou if r['kan'] not in known_kan})
        tgt = [r for r in kan if r['amount']]
        ok = [r for r in tgt if sk[r['kan']] == r['amount']]
        det = f'{len(ok)}/{len(tgt)}' + (f'（存在しない款：{"、".join(extra_kan)}）' if extra_kan else '')
        add(g, f'{side}の款ごとに、項の合計＝款の額', len(ok) == len(tgt) and not extra_kan, len(tgt), det)

    allowed_rev_groups = {
        tax_name, '特別区交付金', '特別区財政調整交付金', '地方交付税', '地方消費税交付金',
        '譲与税・各種交付金', '国庫支出金', pref_grant, bond_name, '基金の取り崩しなど', 'その他の収入',
    }
    unknown_groups = sorted({r.get('group', '') for r in rk if r.get('amount', 0) > 0 and r.get('group') not in allowed_rev_groups})
    add(
        g,
        '歳入の group 名がすべてサンキー図の定義と一致',
        len(unknown_groups) == 0,
        len(rk),
        'すべて一致' if not unknown_groups else '未知の group：' + '、'.join(unknown_groups),
    )

    rg = defaultdict(int)
    for r in rk:
        rg[r['group']] += r['amount']
    ippan_out = sum(r['ippan'] for r in ek)
    kenkoku_out = sum(r['kenkoku'] for r in ek)
    bond_out = sum(r['chihousai'] for r in ek)
    sonota_out = sum(r['sonota'] for r in ek)

    tax_in = rg[tax_name]
    tax_to_o = max(0, min(tax_in, tax_to_other))
    tax_to_g = tax_in - tax_to_o
    kokko = rg['国庫支出金']
    ken_amt = rg[pref_grant]
    koufu = rg['譲与税・各種交付金']
    koufu_to_k = max(0, min(koufu, koufu_to_kenkoku, kenkoku_out))
    kokko_to_k = min(kokko, kenkoku_out - koufu_to_k)
    kokko_to_g = kokko - kokko_to_k
    ken_to_k = max(0, min(ken_amt, kenkoku_out - koufu_to_k - kokko_to_k))
    ken_to_g = ken_amt - ken_to_k
    bond_in = rg[bond_name]
    bond_to_d = min(bond_in, bond_out)
    bond_to_g = bond_in - bond_to_d
    # C4 & 優先度高1: 繰入金の一般財源分。各行に ippan があればそれを優先し、無ければ type=="zaicho"（無ければ完全一致「財政調整基金」）を一般財源とする
    has_typed = any(r.get('type') == 'zaicho' for r in kk)
    zaicho_partial = [r for r in kk if '財政調整' in str(r.get('fund', '')) and r.get('fund') != '財政調整基金' and r.get('type') != 'zaicho' and r.get('ippan') is None]
    bad_kikin_type = [r.get('type') for r in kk if r.get('type') not in (None, '', 'zaicho', 'other', 'kaikei')]
    zaicho_in = 0
    for r in kk:
        if r.get('ippan') is not None:
            zaicho_in += r['ippan']
        elif r.get('type') == 'zaicho' or (not has_typed and r.get('fund') == '財政調整基金'):
            zaicho_in += r['amount']
    kuri_to_g = min(zaicho_in, rg['基金の取り崩しなど'])
    kuri_to_o = max(0, rg['基金の取り崩しなど'] - kuri_to_g)
    base_to_g = (
        tax_to_g + rg['特別区交付金'] + rg['特別区財政調整交付金'] + rg['地方交付税']
        + rg['地方消費税交付金'] + (koufu - koufu_to_k)
        + kokko_to_g + ken_to_g + bond_to_g + kuri_to_g
    )
    other_in = rg['その他の収入']
    other_to_g = max(0, min(other_in, ippan_out - base_to_g))
    other_to_o = other_in - other_to_g

    in_g = base_to_g + other_to_g
    in_k = koufu_to_k + kokko_to_k + ken_to_k
    in_d = bond_to_d
    in_o = tax_to_o + kuri_to_o + other_to_o
    flow_ok = (in_g == ippan_out and in_k == kenkoku_out and in_d == bond_out and in_o == sonota_out)
    flow_detail = (
        f'一般:{in_g - ippan_out:+,} 国県:{in_k - kenkoku_out:+,} '
        f'債:{in_d - bond_out:+,} 他:{in_o - sonota_out:+,}千円'
    )
    add(g, 'サンキー図の財源4区分の流入合計＝歳出側の財源内訳合計', flow_ok, 4, '4/4 一致' if flow_ok else flow_detail)

    if projects_mode == 'all':
        s = sum(p['amount'] for p in pj)
        add(g, f'事業一覧（{len(pj)}件）の合計＝予算書の総額', s == total, 1, f'{s:,}千円')
        sp = defaultdict(int)
        for p in pj:
            sp[(p['kan'], p['kou'])] += p['amount']
        ok = [r for r in eko if sp[(r['kan'], r['kou'])] == r['amount']]
        add(g, '歳出の項ごとに、事業の合計＝項の額', len(ok) == len(eko), len(eko), f'{len(ok)}/{len(eko)}')
        has_prev_b = [p for p in pj if p.get('prev_budget') not in (None, '')]
        miss_prev_b = [p for p in pj if p.get('prev_budget') in (None, '')]
        if has_prev_b and miss_prev_b and len(miss_prev_b) / max(1, len(pj)) > 0.1:
            print(
                f'WARN  事業一覧の前年度予算額（prev_budget）に {len(miss_prev_b)}/{len(pj)}件の null があります'
                '（PDF の「△」付き減少額の読み落とし等がないか確認してください。新規事業は 0 にしてください）',
                file=sys.stderr,
            )
        if has_prev_b:
            sp_prev_kan = defaultdict(int)
            kan_has_null = set()
            for p in pj:
                if p.get('prev_budget') in (None, ''):
                    kan_has_null.add(p['kan'])
                else:
                    sp_prev_kan[p['kan']] += p['prev_budget']
            check_ek = [r for r in ek if r['kan'] not in kan_has_null]
            null_ek = [r for r in ek if r['kan'] in kan_has_null]
            ok_prev_kan = [r for r in check_ek if sp_prev_kan[r['kan']] == r['prev']]
            bad_prev_kan = [
                f"{r['kan']}（差:{sp_prev_kan[r['kan']] - r['prev']:+,}）"
                for r in check_ek if sp_prev_kan[r['kan']] != r['prev']
            ]
            over_null_kan = [
                f"{r['kan']}（入力計:{sp_prev_kan[r['kan']]:,}＞款前年度:{r['prev']:,}）"
                for r in null_ek if sp_prev_kan[r['kan']] > r['prev']
            ]
            skip_names = '・'.join(r['kan'] for r in null_ek[:5]) + ('ほか' if len(null_ek) > 5 else '')
            skip_note = f'（ほか{len(null_ek)}款[{skip_names}]は null を含むため上限のみ照合）' if null_ek else ''
            all_bad = bad_prev_kan + over_null_kan
            title_prev = (
                '歳出の款ごとに、事業の前年度予算額の合計＝款の前年度額'
                if check_ek else
                '歳出の款ごとに、事業の前年度予算額の合計≦款の前年度額（上限のみ確認）'
            )
            detail_head = f'{len(ok_prev_kan)}/{len(check_ek)}{skip_note}' if check_ek else f'全{len(null_ek)}款に null を含むため上限のみ確認'
            add(
                g,
                title_prev,
                len(all_bad) == 0,
                len(ek),
                detail_head
                + ('。不一致：' + '、'.join(all_bad[:5]) + '（廃止・統合で前年度のみにある目・事業は amount: 0・prev_budget に前年度額を入れた行を追加してください）' if all_bad else ''),
            )
    elif projects_mode == 'excerpt':
        s = sum(p['amount'] for p in pj)
        add(g, f'主要事業一覧（抜粋 {len(pj)}件）の合計≦予算書の総額', 0 < s <= total, 1, f'{s:,}千円（総額の{s / total * 100:.1f}%）')
        limit = {(r['kan'], r['kou']): r['amount'] for r in eko}
        sp = defaultdict(int)
        for p in pj:
            sp[(p['kan'], p['kou'])] += p['amount']
        bad = [f'{k}/{ko}' + ('（予算書の款・項にない）' if (k, ko) not in limit else '（項の額を超える）')
               for (k, ko), v in sp.items() if v > limit.get((k, ko), -1)]
        add(g, '主要事業の款・項が予算書にあり、項ごとの合計≦項の額', not bad, len(sp), f'{len(sp) - len(bad)}/{len(sp)}' + ('。不一致：' + '、'.join(bad[:5]) if bad else ''))
        has_prev_ex = [p for p in pj if p.get('prev_budget') not in (None, '')]
        if has_prev_ex:
            sp_prev_kan = defaultdict(int)
            for p in has_prev_ex:
                sp_prev_kan[p['kan']] += p['prev_budget']
            ek_prev = {r['kan']: r['prev'] for r in ek}
            bad_prev = [
                f'{k}({v:,}>{ek_prev.get(k, 0):,})'
                for k, v in sp_prev_kan.items() if v > ek_prev.get(k, 0)
            ]
            add(
                g,
                '主要事業の款ごとの前年度予算額の合計≦款の前年度額',
                not bad_prev,
                len(sp_prev_kan),
                f'{len(sp_prev_kan) - len(bad_prev)}/{len(sp_prev_kan)}' + ('。超過：' + '、'.join(bad_prev[:5]) if bad_prev else ''),
            )
    if pj and feat.get('prevKessan', True):
        for p in pj:
            pk = p.get('prev_kessan')
            pb = p.get('prev_budget')
            if isinstance(pk, (int, float)) and not isinstance(pk, bool) and isinstance(pb, (int, float)) and not isinstance(pb, bool) and pb > 0:
                ratio = pk / pb
                if ratio > 3.0 or (pk > 0 and ratio < 0.1):
                    print(
                        f'WARN  事業「{p["name"]}」の前年度決算額（{pk:,}千円）が前年度当初予算額（{pb:,}千円）の{ratio * 100:.0f}%です（桁違いがないか確認してください）',
                        file=sys.stderr,
                    )

    s = sum(k['amount'] for k in kk)
    kuri_row = next((r for r in rk if r['kan'] == '繰入金'), None)
    if kuri_row is not None:
        add(g, '基金の取り崩しなど（繰入金）の内訳の合計＝繰入金の款の額', s == kuri_row['amount'], 1, f'{s:,}千円')
        has_all_kk_prev = bool(kk) and all(k.get('prev') is not None for k in kk)
        if has_all_kk_prev:
            s_prev = sum(k['prev'] for k in kk)
            add(g, '基金の取り崩しなど（繰入金）の前年度内訳の合計＝前年度繰入金の款の額', s_prev == kuri_row['prev'], 1, f'{s_prev:,}千円（款の前年度：{kuri_row["prev"]:,}千円）')
        elif any(k.get('prev') is not None for k in kk):
            s_prev_part = sum(k['prev'] for k in kk if k.get('prev') is not None)
            if s_prev_part > kuri_row['prev']:
                add(g, '基金の取り崩しなど（繰入金）の前年度内訳の合計≦前年度繰入金の款の額', False, 1, f'部分合計 {s_prev_part:,}千円 が款の前年度 {kuri_row["prev"]:,}千円を超過')
    kikin_errs = []
    if zaicho_partial and not has_typed:
        names_p = '・'.join(str(r.get('fund')) for r in zaicho_partial)
        kikin_errs.append(f'「{names_p}」は "type": "zaicho"（または "ippan"）を付けるか「財政調整基金」に揃えてください')
    if bad_kikin_type:
        kikin_errs.append(f'rev_kikin.json の type が不正（許可値: zaicho / other / kaikei）: {bad_kikin_type}')
    if kk:
        add(g, '繰入金内訳の財政調整基金区分が明示・一致している', len(kikin_errs) == 0, len(kk), '正常' if not kikin_errs else '、'.join(kikin_errs))
    if use_hojo and hojo:
        over_total = [f'{h["name"]}({h["amount"]:,}千円)' for h in hojo if h['amount'] > total]
        add(g, f'補助金一覧（{len(hojo)}件）の金額が予算総額を超えていない', not over_total, len(hojo), '正常' if not over_total else '超過：' + '、'.join(over_total[:5]))
        if pj:
            pj_amt = defaultdict(int)
            for p in pj:
                pj_amt[p['name']] += p['amount']
            for h in hojo:
                if h['proj'] in pj_amt and h['amount'] > pj_amt[h['proj']]:
                    print(f'WARN  補助金「{h["name"]}」（{h["amount"]:,}千円）が対応事業「{h["proj"]}」（{pj_amt[h["proj"]]:,}千円）を超えています', file=sys.stderr)

    # --- 2. 決算の比較（総務省 市町村別決算状況調） ---
    if cmp_:
        ys = cmp_.get('years') or []
        if not ys:
            add('決算の比較（総務省 市町村別決算状況調）', 'data/compare.json に比較対象年度（years）が含まれている', False, 1, 'years が空です。build_compare.py を再実行してください')
        else:
            g = f'決算の比較（総務省 市町村別決算状況調 {ys[0]}〜{ys[-1]}）'
            tg = list(cmp_['names'])
            n, ok_cnt = 0, 0
            for c in tg:
                for y in ys:
                    v = cmp_['series'].get(c, {}).get(y, {})
                    kt, kz, kg, kto = v.get('kikin_total'), v.get('kikin_zaicho'), v.get('kikin_gensai'), v.get('kikin_tokutei')
                    if kt is None:
                        continue
                    n += 1
                    if None not in (kz, kg, kto) and kt == kz + kg + kto:
                        ok_cnt += 1
            add(g, '積立金（基金）の現在高＝財政調整基金＋減債基金＋その他特定目的基金', n > 0 and ok_cnt == n, n, f'{ok_cnt}/{n}（{len(tg)}団体×{len(ys)}年度）')

            me_code = str(cmp_.get('self') or muni['code'])
            if choki and me_code in cmp_.get('series', {}):
                choki_errs = []
                choki_n = 0
                if ys[-1] not in choki:
                    choki_errs.append(f'最新年度 {ys[-1]} がありません（build_choki.py を再実行してください）')
                common_keys = ('zaiseiryoku', 'keijo', 'jisshitsu_kosai', 'shorai_futan', 'ssk', 'kikin_zaicho', 'kikin_total', 'chihosai')
                for y in ys:
                    if y not in choki or y not in cmp_['series'][me_code]:
                        continue
                    cv, dv = cmp_['series'][me_code][y], choki[y]
                    if not isinstance(dv, dict):
                        continue
                    for ck in common_keys:
                        a_v, b_v = cv.get(ck), dv.get(ck)
                        if a_v is None or b_v is None:
                            continue
                        choki_n += 1
                        tol = 0.01 if ck in ('zaiseiryoku', 'keijo', 'jisshitsu_kosai', 'shorai_futan') else 0
                        if abs(a_v - b_v) > tol:
                            choki_errs.append(f'{y}.{ck}(choki={b_v} != compare={a_v})')
                add(
                    g,
                    '長期推移データ（choki.json）の最新年度・共通指標が compare.json と一致',
                    len(choki_errs) == 0 and choki_n > 0,
                    choki_n,
                    f'{choki_n}/{choki_n} 一致' if not choki_errs else '、'.join(choki_errs[:5]),
                )
            if card and me_code in cmp_.get('series', {}):
                card_code = str(card.get('_meta', {}).get('code') or '')
                if card_code and card_code != mcode:
                    add(
                        g,
                        f'{mname}の値が、別の資料（総務省「市町村決算カード」）の値と一致',
                        False,
                        1,
                        f'参照ファイル（tools/ref/kessan_card.json）が別自治体（code={card_code}）のものです。自地域の値に差し替えるか削除してください',
                    )
                else:
                    pairs = [
                        ('zaiseiryoku', '財政力指数'), ('keijo', '経常収支比率'), ('jisshitsu_kosai', '実質公債費比率'),
                        ('ssk', '標準財政規模'), ('kikin_zaicho', '財調'), ('kikin_gensai', '減債'), ('kikin_tokutei', '特定目的'),
                        ('chihosai', '地方債現在高'), ('tannendo', '単年度収支'), ('jisshitsu_tannendo', '実質単年度収支'),
                    ]
                    n, ok_cnt, bad = 0, 0, []
                    matched_years = 0
                    ignored_notes = []
                    for y in ys:
                        if y not in card or y not in cmp_['series'][me_code]:
                            continue
                        matched_years += 1
                        if not isinstance(card[y], dict):
                            bad.append(f'{y}（決算カードの形式不正）')
                            n += 1
                            continue
                        ign = card[y].get('_ignore') or {}
                        if not isinstance(ign, dict):
                            bad.append(f'{y}（_ignore は辞書で書いてください）')
                            n += 1
                            continue
                        for a, b in pairs:
                            if b in ign:
                                reason = str(ign[b] or '').strip()
                                if not reason:
                                    n += 1
                                    bad.append(f'{y} {b}（_ignore に理由が未記入）')
                                else:
                                    ignored_notes.append(f'{y} {b}＝{reason}')
                                continue
                            n += 1
                            v_cmp = cmp_['series'][me_code][y].get(a)
                            v_card = card[y].get(b)
                            if b in card[y] and (
                                (a == 'zaiseiryoku' and isinstance(v_cmp, (int, float)) and isinstance(v_card, (int, float)) and round(float(v_cmp), 2) == round(float(v_card), 2))
                                or v_cmp == v_card
                            ):
                                ok_cnt += 1
                            else:
                                bad.append(f'{y} {b}')
                    ign_txt = f'（除外{len(ignored_notes)}件：{"、".join(ignored_notes[:5])}）' if ignored_notes else ''
                    add(
                        g,
                        f'{mname}の値が、別の資料（総務省「市町村決算カード」）の値と一致',
                        n > 0 and ok_cnt == n,
                        n,
                        ('対象年度が一致しません（0件）' if n == 0 else f'{ok_cnt}/{n}（{len(pairs)}項目×{matched_years}年度）{ign_txt}')
                        + ('。不一致：' + '、'.join(bad) if bad else ''),
                    )

            if josho and me_code in cmp_.get('series', {}) and any(y in josho for y in ys[1:]):
                josho_code = str(josho.get('_code') or '')
                if josho_code and josho_code != mcode:
                    add(
                        g,
                        f'{mname}の財政調整基金の残高の増減＝積立金＋決算剰余金の積み立て−取り崩し',
                        False,
                        1,
                        f'参照ファイル（tools/ref/josho_tsumitate.json）が別自治体（code={josho_code}）のものです。自地域の値に差し替えるか削除してください',
                    )
                else:
                    n, ok_cnt, bad = 0, 0, []
                    for a, b in zip(ys, ys[1:]):
                        if b not in josho:
                            continue
                        if a not in cmp_['series'][me_code] or b not in cmp_['series'][me_code]:
                            bad.append(f'{b}（compare.json に該当年度なし）')
                            n += 1
                            continue
                        va, vb = cmp_['series'][me_code][a], cmp_['series'][me_code][b]
                        jb = josho[b]
                        if not isinstance(jb, dict) or not isinstance(jb.get('amount'), (int, float)) or isinstance(jb.get('amount'), bool):
                            bad.append(f'{b}（josho_tsumitate.json の amount が不正）')
                            n += 1
                            continue
                        if None in (va.get('kikin_zaicho'), vb.get('kikin_zaicho'), vb.get('tsumitate'), vb.get('torikuzushi')):
                            bad.append(f'{b}（欠損値）')
                            n += 1
                            continue
                        n += 1
                        diff = vb['kikin_zaicho'] - va['kikin_zaicho']
                        calc = vb['tsumitate'] + jb['amount'] - vb['torikuzushi']
                        if diff == calc:
                            ok_cnt += 1
                        else:
                            bad.append(f'{b}（差{diff - calc:,}千円）')
                    add(
                        g,
                        f'{mname}の財政調整基金の残高の増減＝積立金＋決算剰余金の積み立て−取り崩し',
                        n > 0 and ok_cnt == n,
                        n,
                        f'{ok_cnt}/{n}（{ys[1]}〜{ys[-1]}）' + ('。不一致：' + '、'.join(bad) if bad else ''),
                    )

    info = {
        'prev_kessan': sum(1 for p in pj if p.get('prev_kessan') not in (None, '')),
        'prev_budget': sum(1 for p in pj if p.get('prev_budget') not in (None, '')),
        'projects': len(pj),
    }
    # W4: 公開画面（「説明と出典」タブ）には予算・決算の数値検算だけを載せ、設定・同期チェックは CLI/CI のみで検証する
    public_checks = [c for c in checks if c['group'] != g0]
    # W1: 別自治体やサンプルの josho_tsumitate.json を誤って公開画面へ埋め込まない
    j_code = str(josho.get('_code') or '') if isinstance(josho, dict) else ''
    j_sample = bool(josho.get('_isSample') or josho.get('isSample')) if isinstance(josho, dict) else False
    embed_josho = josho if (isinstance(josho, dict) and (not j_code or j_code == mcode) and (is_sample or not j_sample)) else {}
    out = {'checks': public_checks, 'info': info, 'josho': embed_josho}

    # C4: --release / --draft は読み取り専用（data/checks.json や index.html を汚さない）
    if not args.release and not args.draft:
        (D / 'checks.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
        embed('check-data', 'KM_CHECKS', out)

    # 画面に出る検算結果が、いまのデータで計算したものか（--release でだけ確かめる。結果自体は画面に載せない）
    results = list(public_checks) if args.draft else list(checks)
    if args.release and not is_sample:
        saved = load('checks', required=False)
        shown = extract_script(html_text, 'check-data') == f'window.KM_CHECKS = {safe_json(out)};'
        fresh = shown and saved == out
        results.append({
            'ok': fresh,
            'label': '画面に載る検算結果（checks.json と index.html）が最新',
            'detail': '最新' if fresh else '古い検算結果が残っています。先に python3 tools/check.py（--release なし）を実行してください',
        })
        lic_errs = []
        lic_p, notice_p = ROOT / 'LICENSE', ROOT / 'NOTICE'
        if not lic_p.is_file():
            lic_errs.append('LICENSE がない')
        else:
            lic_txt = lic_p.read_text(encoding='utf-8', errors='ignore')
            if 'Yuji Yamada' not in lic_txt or 'Permission is hereby granted, free of charge' not in lic_txt:
                lic_errs.append('LICENSE に原著作者（Yuji Yamada）または MIT License 本文がない')
        if not notice_p.is_file() or not notice_p.read_text(encoding='utf-8', errors='ignore').strip():
            lic_errs.append('NOTICE がないまたは空')
        cr = cfg.get('credits')
        has_credit = (isinstance(cr, str) and bool(cr.strip())) or (isinstance(cr, dict) and bool(str(cr.get('upstreamName') or '').strip()))
        if not has_credit:
            lic_errs.append('site.config.json の credits（画面上の本家への帰属表記）が空')
        readme_p = ROOT / 'README.md'
        if not readme_p.is_file():
            lic_errs.append('README.md がない')
        else:
            rm_txt = readme_p.read_text(encoding='utf-8', errors='ignore')
            if '非公式' not in rm_txt:
                lic_errs.append('README.md に非公式である旨の記載がない')
            if not any(k in rm_txt for k in ('komoro-budget', 'local-budget-navi', 'LICENSE', 'MIT')):
                lic_errs.append('README.md にライセンス・帰属表記への言及がない')
        results.append({
            'ok': len(lic_errs) == 0,
            'label': 'ライセンス・帰属表記（LICENSE / NOTICE / credits）が揃っている',
            'detail': 'すべて正常' if not lic_errs else '、'.join(lic_errs),
        })

    for c in results:
        print('OK ' if c['ok'] else 'NG ', c['label'], c['detail'])
    if args.draft and cmp_ and str(cmp_.get('self') or '') != mcode:
        print(f'WARN compare.json の self（{cmp_.get("self")}）が municipality.code（{mcode}）と異なります（作業中モード）。')
    if args.release and not is_sample:
        readme_p = ROOT / 'README.md'
        if readme_p.is_file() and 'サンプル市' in readme_p.read_text(encoding='utf-8', errors='ignore'):
            print('WARN README.md に「サンプル市」の記述が残っています。自地域向けの説明に書き換えることを推奨します。')
    if not all(c['ok'] for c in results):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
