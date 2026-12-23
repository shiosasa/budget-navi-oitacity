"""site.config.json と data/*.json を index.html に一括反映するスクリプト。

使い方:
    python3 tools/build_site.py

- site.config.json のタイトル・メタ情報（サンプル時は noindex 付与）・テーマ配色・設定オブジェクトと、
  data/*.json を index.html に埋め込む。
- 任意データが存在しない場合、または対応する features / projectsMode が無効な場合は、
  古いサンプルが残らないよう index.html 上は空データで上書きする（元 CSV は削除しない）。
"""
import csv
import html as html_lib
import json
import pathlib
import re
import struct
import sys
import urllib.parse

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from embed import ROOT, embed, load_config, safe_json  # noqa: E402

DATA_DIR = ROOT / 'data'
DASH_TABLES = ['rev_kan', 'rev_kou', 'rev_kikin', 'exp_kan', 'exp_kou', 'projects', 'population']
ALLOWED_PROJECTS_MODES = ('all', 'excerpt', 'none')
ALLOWED_FEATURES = {'hojo', 'zeikin', 'kinrin', 'ruiji', 'kikin', 'kenCompare', 'choki', 'gikai', 'prevKessan'}
DEFAULT_CSV_HEADERS = {
    'rev_kan': ['no', 'kan', 'amount', 'prev', 'group'],
    'rev_kou': ['kan', 'kou', 'amount'],
    'rev_kikin': ['fund', 'amount', 'prev'],
    'exp_kan': ['no', 'kan', 'amount', 'prev', 'kenkoku', 'chihousai', 'sonota', 'ippan', 'group'],
    'exp_kou': ['kan', 'kou', 'amount'],
    'projects': ['id', 'kan', 'kou', 'name', 'amount', 'page', 'prev_budget', 'prev_kessan', 'prev_page'],
    'population': ['date', 'population', 'basis'],
    'kessan_prev': ['name', 'budget', 'prev_budget', 'prev_kessan', 'seika_page'],
}


def load_json(name, required=True):
    p = DATA_DIR / f'{name}.json'
    if not p.exists():
        if required:
            raise SystemExit(f'必須データが見つかりません: {p}')
        return None
    try:
        return json.loads(p.read_text(encoding='utf-8'))
    except json.JSONDecodeError as e:
        raise SystemExit(
            f'{p.relative_to(ROOT)} の JSON 構文エラー（{e.lineno}行目 {e.colno}列目付近）: {e.msg}\n'
            'カンマの抜け・余分な末尾カンマ・引用符の閉じ忘れを確認してください。'
        )


def write_csv(name, rows):
    p = DATA_DIR / f'{name}.csv'
    if not rows:
        fields = DEFAULT_CSV_HEADERS.get(name)
        if not fields:
            return
        with p.open('w', encoding='utf-8-sig', newline='') as f:
            csv.DictWriter(f, fieldnames=fields).writeheader()
        return
    # 1 行目に無い列も落とさないよう、全行のキーを出現順に集める
    fields = [k for k in dict.fromkeys(k for r in rows for k in r) if k != 'isSample']
    with p.open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: ('' if r.get(k) is None else r.get(k)) for k in fields})


def write_kessan_prev(projects):
    """前年度の当初・決算だけを抜き出した kessan_prev.csv を projects.json から作る。"""
    has_prev = any(p.get(k) is not None for p in projects for k in ('prev_budget', 'prev_kessan'))
    # 前年度の数字が無くなったときも、古い数字が残らないよう既存ファイルは書き直す
    if has_prev or (DATA_DIR / 'kessan_prev.csv').exists():
        write_csv('kessan_prev', [{
            'name': p.get('name'), 'budget': p.get('amount'), 'prev_budget': p.get('prev_budget'),
            'prev_kessan': p.get('prev_kessan'), 'seika_page': p.get('prev_page'),
        } for p in projects])


def replace_tag(src, pattern, replacement):
    out, n = re.subn(pattern, lambda m: replacement, src, count=1, flags=re.S)
    if n != 1:
        raise SystemExit(f'index.html の置換箇所が見つかりません: {pattern}')
    return out


def hex_to_rgba(hex_color, alpha):
    if not re.fullmatch(r'#[0-9a-fA-F]{6}', str(hex_color)):
        raise SystemExit(f'theme の色コードは #RRGGBB の 6 桁 16 進数で指定してください: {hex_color}')
    h = hex_color.lstrip('#')
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f'rgba({r}, {g}, {b}, {alpha})'


def main():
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
    site = cfg['site']
    muni = cfg['municipality']
    theme = cfg['theme']
    feat = cfg.get('features', {})
    projects_mode = cfg.get('projectsMode', 'all')

    # W3 & W7: projectsMode・features・必須キーの検証
    if muni.get('category') == 'prefecture' or muni.get('type') in ('都', '道', '府', '県'):
        raise SystemExit('都道府県はこのテンプレートの当面の対象外です（市区町村向け）。')
    if projects_mode not in ALLOWED_PROJECTS_MODES:
        raise SystemExit(f'projectsMode "{projects_mode}" は無効です（許可値: {", ".join(ALLOWED_PROJECTS_MODES)}）。')
    if not isinstance(feat, dict):
        raise SystemExit('site.config.json: features はオブジェクト（{...}）で指定してください。')
    bad_feat = [k for k, v in feat.items() if k not in ALLOWED_FEATURES or not isinstance(v, bool)]
    if bad_feat:
        raise SystemExit(f'site.config.json: features に未知のキーまたは真偽値（true/false）以外の値があります: {", ".join(bad_feat)}')
    missing_site = [f'site.{k}' for k in ('name', 'description', 'url', 'ogImage') if k not in site]
    missing_muni = [f'municipality.{k}' for k in ('name', 'fiscalYear') if k not in muni]
    if missing_site or missing_muni:
        raise SystemExit(f'site.config.json に必須項目が不足しています: {", ".join(missing_site + missing_muni)}')

    # 1. dash._load 用のメインデータを読み込み、有効な表のみ CSV 同期（W8: 既存 CSV は削除しない）
    dash_obj = {}
    for name in DASH_TABLES:
        if name == 'projects' and projects_mode == 'none':
            dash_obj['projects'] = []
            continue
        rows = load_json(name, required=True)
        if name == 'projects' and feat.get('prevKessan', True) is False:
            rows = [{k: v for k, v in r.items() if k not in ('prev_kessan', 'prev_page')} for r in rows]
        dash_obj[name] = rows
        write_csv(name, rows)
        if name == 'projects' and feat.get('prevKessan', True) is not False:
            write_kessan_prev(rows)

    # 2. index.html のメタタグ・テーマ・埋め込みデータを更新
    index_path = ROOT / 'index.html'
    src = index_path.read_text(encoding='utf-8')

    sample_prefix = '【架空データ】' if is_sample else ''
    badge = f"{site['badge']}・" if site.get('badge') else ''
    title = f"{sample_prefix}{site['name']}｜{muni['name']} {muni['fiscalYear']}予算（{badge}非公式）"
    esc_title = html_lib.escape(title, quote=True)
    esc_desc = html_lib.escape(site['description'], quote=True)
    esc_og_desc = html_lib.escape(site.get('ogDescription', site['description']), quote=True)
    esc_url = html_lib.escape(site['url'], quote=True)
    esc_og_img = html_lib.escape(site['ogImage'], quote=True)
    emoji = urllib.parse.quote(site.get('iconEmoji', '📊'))

    for k in ('primary', 'primaryAccent', 'gradientStart', 'gradientEnd', 'bgStart', 'bgEnd', 'highlight', 'danger', 'c0', 'c1', 'c2', 'c3'):
        if not re.fullmatch(r'#[0-9a-fA-F]{6}', str(theme.get(k, ''))):
            raise SystemExit(f'theme.{k} は #RRGGBB の 6 桁 16 進数で指定してください: {theme.get(k)}')
    if theme.get('rowHighlight') is not None and not re.fullmatch(r'#[0-9a-fA-F]{6}', str(theme.get('rowHighlight'))):
        raise SystemExit(f'theme.rowHighlight は #RRGGBB の 6 桁 16 進数で指定してください: {theme.get("rowHighlight")}')

    src = replace_tag(src, r'<title>.*?</title>', f'<title>{esc_title}</title>')
    robots_tag = '<meta name="robots" content="noindex, nofollow">' if is_sample else '<meta name="robots" content="index, follow">'
    # 重複した robots タグがあればすべて 1 つに正規化する
    src = replace_tag(src, r'(?:<meta name="robots" content="[^"]*">\s*)+', robots_tag + '\n')
    src = replace_tag(src, r'<meta name="description" content=".*?">', f'<meta name="description" content="{esc_desc}">')
    src = replace_tag(src, r'<meta property="og:title" content=".*?">', f'<meta property="og:title" content="{esc_title}">')
    src = replace_tag(src, r'<meta property="og:description" content=".*?">', f'<meta property="og:description" content="{esc_og_desc}">')
    src = replace_tag(src, r'<meta property="og:url" content=".*?">', f'<meta property="og:url" content="{esc_url}">')
    src = replace_tag(src, r'<meta property="og:image" content=".*?">', f'<meta property="og:image" content="{esc_og_img}">')
    og_file = ROOT / 'og.png'
    if og_file.is_file():
        raw_og = og_file.read_bytes()
        if len(raw_og) >= 24 and raw_og[:8] == b'\x89PNG\r\n\x1a\n' and raw_og[12:16] == b'IHDR':
            og_w, og_h = struct.unpack('>II', raw_og[16:24])
            src = replace_tag(src, r'<meta property="og:image:width" content=".*?">', f'<meta property="og:image:width" content="{og_w}">')
            src = replace_tag(src, r'<meta property="og:image:height" content=".*?">', f'<meta property="og:image:height" content="{og_h}">')
    src = replace_tag(
        src,
        r'<link rel="icon" href=".*?">',
        f'<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns=\'http://www.w3.org/2000/svg\' viewBox=\'0 0 100 100\'%3E%3Ctext y=\'.9em\' font-size=\'90\'%3E{emoji}%3C/text%3E%3C/svg%3E">',
    )
    src = replace_tag(src, r'<meta name="theme-color" content=".*?">', f'<meta name="theme-color" content="{html_lib.escape(theme["primary"], quote=True)}">')

    theme_css = f"""  --theme-primary: {theme['primary']};
  --theme-primary-accent: {theme['primaryAccent']};
  --theme-gradient: linear-gradient(to bottom right, {theme['gradientStart']}, {theme['gradientEnd']});
  --theme-bg-dashboard: linear-gradient(135deg, {theme['bgStart']} 0%, {theme['bgEnd']} 100%);
  --theme-highlight: {theme['highlight']};
  --theme-danger: {theme['danger']};
  --theme-focus: {hex_to_rgba(theme['primary'], 0.4)};
  --km-c0: {theme['c0']};
  --km-c1: {theme['c1']};
  --km-c2: {theme['c2']};
  --km-c3: {theme['c3']};
  --km-row-hl: {theme.get('rowHighlight', '#eef5f9')};"""
    src = replace_tag(
        src,
        r'/\* THEME-START \*/.*?/\* THEME-END \*/',
        f'/* THEME-START */\n{theme_css}\n  /* THEME-END */',
    )

    dash_block = f'<script id="dash-data">dash._load({safe_json(dash_obj)});</script>'
    src = replace_tag(src, r'<script id="dash-data">.*?</script>', dash_block)

    index_path.write_text(src, encoding='utf-8')

    # 3. 各 JSON データを <script id="..."> へ埋め込む（無い・OFF の場合は空データで上書き）
    embed('site-config', 'SITE_CONFIG', cfg)

    use_cmp = any(feat.get(k, True) for k in ('kinrin', 'ruiji', 'kikin'))
    use_choki = feat.get('kikin', True) and feat.get('choki', True)
    use_hojo = feat.get('hojo', True)
    use_gikai = feat.get('gikai', True) and projects_mode != 'none'

    optional_specs = [
        ('cmp-data', 'KM_CMP', 'compare', use_cmp, None),
        ('choki-data', 'KM_CHOKI', 'choki', use_choki, None),
        ('hojo-data', 'KM_HOJO', 'hojo', use_hojo, []),
        ('gikai-data', 'KM_GIKAI', 'gikai', use_gikai, {}),
        ('check-data', 'KM_CHECKS', 'checks', True, None),
    ]
    for tag_id, var, filename, enabled, empty_val in optional_specs:
        data = load_json(filename, required=False) if enabled else None
        embed(tag_id, var, empty_val if data is None else data)

    print('index.html と data/*.csv を site.config.json および data/*.json から同期しました。')


if __name__ == '__main__':
    main()
