"""check.py / build_site.py の回帰テスト（通信なし・標準ライブラリのみ）。

使い方:
    python3 tools/test_check.py

サンプル市のデータを一時フォルダにコピーし、政令市・一般市・町・特別区の設定に書き換えて、
正しい設定は --release を通ること、消し忘れや設定ミスは NG になることを確かめます。
リポジトリのファイルは変更しません。自地域のデータに差し替えた fork では自動的にスキップします。
"""
import json
import os
import pathlib
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
IS_SAMPLE = json.loads((ROOT / 'site.config.json').read_text(encoding='utf-8')).get('isSample')

CASES = {
    'designated': dict(name='福岡市', type='市', code='401307', pref='福岡県', tax='市税', bond='市債', person='市民', juminzei='市民税', ruiji='似た市と比べる', rate=(0.08, 0.04)),
    'city': dict(name='那珂川市', type='市', code='402311', pref='福岡県', tax='市税', bond='市債', person='市民', juminzei='市民税', ruiji='似た市と比べる', rate=(0.06, 0.03)),
    'town': dict(name='吉富町', type='町', code='406422', pref='福岡県', tax='町税', bond='町債', person='町民', juminzei='町民税', ruiji='似た町村と比べる', rate=(0.06, 0.03)),
    'ward': dict(name='文京区', type='区', code='131059', pref='東京都', tax='特別区税', bond='特別区債', person='区民', juminzei='特別区民税', ruiji='似た区と比べる', rate=(0.06, 0.03)),
}


def read(p):
    return json.loads(p.read_text(encoding='utf-8'))


def write(p, obj):
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding='utf-8')


def scrub(o, name, pref):
    """設定からサンプル・配布元の文言を除く。"""
    if isinstance(o, dict):
        return {k: scrub(v, name, pref) for k, v in o.items()}
    if isinstance(o, list):
        return [scrub(v, name, pref) for v in o]
    if not isinstance(o, str):
        return o
    for a, b in [('サンプル市', name), ('サンプル県', pref), ('架空サンプル', '公式'), ('サンプル', ''), ('架空の', ''),
                 ('example.github.io', 'test.github.io'), ('bakumon-mirai/local-budget-navi', 'test/test')]:
        o = o.replace(a, b)
    return o


def make_valid_png(w=1200, h=630):
    """テスト用の最小限の有効 PNG バイト列を生成する。"""
    raw = zlib.compress(b'\x00\x20\x40\x60' * w + b'\x00\x20\x40\x60' * w * (h - 1), level=1)

    def chunk(tag, data):
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)

    return (
        b'\x89PNG\r\n\x1a\n'
        + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
        + chunk(b'IDAT', raw)
        + chunk(b'IEND', b'')
    )


TEST_PNG = make_valid_png()


@unittest.skipUnless(IS_SAMPLE, 'サンプルデータのときだけ実行します')
class CheckTest(unittest.TestCase):
    def setUp(self):
        self.copy_site()

    def copy_site(self):
        """サンプル一式を新しい一時フォルダにコピーし、以降の操作対象にする。"""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = pathlib.Path(tmp.name) / 'site'
        shutil.copytree(ROOT, self.dir, ignore=shutil.ignore_patterns('.git', '.venv', '.cache', '__pycache__', 'work'))

    def run_tool(self, name, *args):
        env = {**os.environ, 'PYTHONIOENCODING': 'utf-8'}
        r = subprocess.run([sys.executable, f'tools/{name}', *args], cwd=self.dir, capture_output=True, text=True, encoding='utf-8', env=env)
        return r.returncode, r.stdout + r.stderr

    def edit(self, rel, fn):
        obj = read(self.dir / rel)
        fn(obj)
        write(self.dir / rel, obj)

    def make_real(self, category='city'):
        """fork-guide の最小構成（比較タブも OFF）と同じ状態にする。"""
        v = CASES[category]
        cfg = scrub(read(self.dir / 'site.config.json'), v['name'], v['pref'])
        short = v['pref'][-1]
        cfg.update(isSample=False, projectsMode='none', projectNotes={})
        cfg['features'].update({k: False for k in ('hojo', 'gikai', 'prevKessan', 'kinrin', 'ruiji', 'kikin')})
        cfg['municipality'].update(
            name=v['name'], type=v['type'], category=category, code=v['code'], prefCode=v['code'][:2], prefecture=v['pref'],
            prefectureShort=short, residentTerm=v['person'], taxName=v['tax'], bondName=v['bond'], prefGrantName=f'{short}支出金')
        cfg['operator'].update(name='テスト運営者', disclaimer='公式サイトではありません。当初予算であり補正予算・決算とは異なります。')
        cfg['theme']['primary'] = '#336699'
        cfg['tax'].update(taxName=v['juminzei'], prefTaxName=f'{short}民税', rate=v['rate'][0], adjustmentRate=v['rate'][1], kyuchi=1, sourceNote='公式ページで確認')
        cfg['compare'].update(ruijiTabLabel=v['ruiji'], ruijiTitle=v['ruiji'], ruijiGroupDesc='テスト類型説明', ruijiCriteria=['人口規模が近い（テスト）'])
        cfg['sources'][0]['url'] = 'https://example.com/'
        write(self.dir / 'site.config.json', cfg)

        for f in ('projects.json', 'projects.csv', 'kessan_prev.csv', 'hojo.json', 'gikai.json', 'compare.json', 'compare.csv', 'choki.json'):
            (self.dir / 'data' / f).unlink()
        for f in ('kessan_card.json', 'josho_tsumitate.json'):
            (self.dir / 'tools' / 'ref' / f).unlink()
        names = {'市税': v['tax'], '市債': v['bond'], '県支出金': f'{short}支出金'}
        for f in ('rev_kan', 'rev_kou', 'rev_kikin', 'exp_kan', 'exp_kou', 'population'):
            rows = read(self.dir / f'data/{f}.json')
            for r in rows:
                r.pop('isSample', None)
                r.pop('code', None)
                for k in ('kan', 'group'):
                    if k in r:
                        r[k] = names.get(r[k], r[k])
                # 「サンプル市の金額のまま」の判定にかからないよう、税と交付税を 1,000 千円ずらす
                if f == 'rev_kan' or (f == 'rev_kou' and r.get('kou') in ('市民税', '地方交付税')):
                    r['amount'] += {v['tax']: 1000, '地方交付税': -1000}.get(r['kan'], 0)
            write(self.dir / f'data/{f}.json', rows)
        (self.dir / 'docs/hikaku.md').write_text('# 選定記録\n\nテスト地域の比較先選定記録です。\n', encoding='utf-8')
        (self.dir / 'og.png').write_bytes(TEST_PNG)

    def release(self, refresh=True):
        self.assertEqual(self.run_tool('build_site.py')[0], 0)
        if refresh:
            self.run_tool('check.py')
        return self.run_tool('check.py', '--release')

    def assert_ng(self, result, text):
        code, out = result
        self.assertEqual(code, 1, out)
        self.assertNotIn('Traceback', out)
        self.assertIn(text, out)

    def cfg(self, fn):
        self.edit('site.config.json', fn)

    def test_sample_passes_and_release_blocks_it(self):
        self.assertEqual(self.run_tool('check.py')[0], 0)
        self.assert_ng(self.run_tool('check.py', '--release'), 'isSample: false')

    def test_all_categories_pass_release(self):
        for category in CASES:
            with self.subTest(category):
                self.copy_site()
                self.make_real(category)
                code, out = self.release()
                self.assertEqual(code, 0, out)

    def test_stale_sample_checks_are_rejected(self):
        self.make_real()
        self.assert_ng(self.release(refresh=False), '古い検算結果が残っています')

    def test_leftover_sample_csv_is_rejected(self):
        self.make_real()
        for f in ('projects.csv', 'kessan_prev.csv'):
            shutil.copy(ROOT / 'data' / f, self.dir / 'data' / f)
        self.assert_ng(self.release(), 'projects.csv')

    def test_wrong_wording_for_town(self):
        self.make_real('town')
        self.cfg(lambda c: c['tax'].update(taxName='市民税'))
        self.assert_ng(self.release(), 'tax.taxName')

    def test_bad_municipality_code(self):
        self.make_real()
        for code, text in (('40231', '6 桁'), ('402312', '検査数字')):
            self.cfg(lambda c: c['municipality'].update(code=code))
            self.assert_ng(self.release(), text)

    def test_rate_as_text(self):
        self.make_real()
        self.cfg(lambda c: c['tax'].update(rate='6%'))
        self.assert_ng(self.release(), '数値で書いてください')

    def test_missing_disclaimer(self):
        self.make_real()
        self.cfg(lambda c: c['operator'].update(disclaimer=''))
        self.assert_ng(self.release(), 'operator.disclaimer')

    def test_missing_og_image(self):
        self.make_real()
        (self.dir / 'og.png').unlink()
        self.assert_ng(self.release(), 'og.png がない')

    def test_empty_urls(self):
        self.make_real()
        self.cfg(lambda c: c['site'].update(url='', ogImage='', repoUrl='', issuesUrl=''))
        code, out = self.release()
        self.assertEqual(code, 1, out)
        for k in ('url', 'ogImage', 'repoUrl', 'issuesUrl'):
            self.assertIn(f'site.{k} が https://', out)

    def test_numbers_as_text(self):
        self.make_real()
        self.cfg(lambda c: c['municipality'].update(budgetTotalThousand='300億円', taxToOtherThousand='1,000'))
        self.edit('data/population.json', lambda rows: rows[0].update(population='50,000'))
        result = self.release()
        for text in ('municipality.budgetTotalThousand', 'municipality.taxToOtherThousand', 'population.json 1行目'):
            self.assert_ng(result, text)

    def test_build_stops_without_robots_tag(self):
        p = self.dir / 'index.html'
        p.write_text(p.read_text(encoding='utf-8').replace('<meta name="robots"', '<meta name="removed"'), encoding='utf-8')
        code, out = self.run_tool('build_site.py')
        self.assertEqual(code, 1, out)
        self.assertIn('robots', out)

    def test_kessan_prev_csv_follows_projects_json(self):
        self.edit('data/projects.json', lambda rows: rows[0].update(name='改名した事業', prev_kessan=12345))
        self.assertEqual(self.run_tool('build_site.py')[0], 0)
        self.assertRegex((self.dir / 'data/kessan_prev.csv').read_text(encoding='utf-8-sig'), r'改名した事業,\d+,\d+,12345,')

    def test_hojo_without_amount(self):
        self.make_real()
        self.cfg(lambda c: c['features'].update(hojo=True))
        write(self.dir / 'data/hojo.json', [{'name': '補助金', 'proj': '事業'}])
        self.assert_ng(self.release(), 'hojo.json 1行目: amount')

    def test_excerpt_with_unknown_kan(self):
        self.make_real()
        self.cfg(lambda c: c.update(projectsMode='excerpt'))
        write(self.dir / 'data/projects.json', [{'id': '1', 'kan': '存在しない款', 'kou': '項', 'name': '事業', 'amount': 1}])
        self.assert_ng(self.release(), '予算書の款・項にない')

    def test_csv_keeps_columns_missing_from_first_row(self):
        self.make_real()
        self.cfg(lambda c: c.update(projectsMode='excerpt'))
        row = {'kan': '民生費', 'kou': '児童福祉費', 'amount': 1}
        write(self.dir / 'data/projects.json', [{'id': '1', 'name': 'A', **row}, {'id': '2', 'name': 'B', 'prev_budget': 5, **row}])
        code, out = self.release()
        self.assertEqual(code, 0, out)
        self.assertIn('prev_budget', (self.dir / 'data/projects.csv').read_text(encoding='utf-8-sig'))

    def test_koufukin_counted_as_grant(self):
        """国県支出金が国庫＋県を超える予算書でも、設定すれば検算が通る。"""
        self.make_real()
        rev = {r['kan']: r for r in read(self.dir / 'data/rev_kan.json')}
        grants = rev['国庫支出金']['amount'] + rev['県支出金']['amount']
        exp = read(self.dir / 'data/exp_kan.json')
        move = grants + 1000 - sum(r['kenkoku'] for r in exp)
        target = max(exp, key=lambda r: r['ippan'])
        target['kenkoku'] += move
        target['ippan'] -= move
        write(self.dir / 'data/exp_kan.json', exp)
        self.assert_ng(self.release(), '国県:-1,000')
        self.cfg(lambda c: c['municipality'].update(koufukinToKenkokuThousand=1000))
        code, out = self.release()
        self.assertEqual(code, 0, out)

    def test_invalid_projects_mode_is_rejected(self):
        """C2: projectsMode の打ち間違いを build_site.py と check.py の両方で止める。"""
        self.make_real()
        self.cfg(lambda c: c.update(projectsMode='excerp'))
        self.assert_ng(self.run_tool('build_site.py'), 'projectsMode')
        self.assert_ng(self.run_tool('check.py', '--release'), 'projectsMode')

    def test_compare_sync_mismatch_is_rejected(self):
        """C1: compare.json の比較先・類型が設定と食い違えば NG。"""
        self.make_real()
        shutil.copy(ROOT / 'data/compare.json', self.dir / 'data/compare.json')
        shutil.copy(ROOT / 'data/compare.csv', self.dir / 'data/compare.csv')
        self.edit('data/compare.json', lambda d: d.update(
            isSample=False, self='402311', group='別類型',
            names={**d['names'], '402311': '那珂川市'},
            series={**d['series'], '402311': d['series']['992011']},
        ))
        self.cfg(lambda c: (c['features'].update(ruiji=True), c['compare'].update(ruijiGroup='都市Ⅰ－２')))
        self.assert_ng(self.release(), 'ruijiGroup が不一致')

    def test_sample_ruiji_criteria_and_missing_kyuchi_are_rejected(self):
        """C3: サンプルの選定基準や級地未設定を NG にする。"""
        self.make_real()
        self.cfg(lambda c: c['tax'].pop('kyuchi', None))
        self.assert_ng(self.release(), 'tax.kyuchi')
        self.cfg(lambda c: (
            c['tax'].update(kyuchi=1),
            c['features'].update(ruiji=True),
            c['compare'].update(ruijiCriteria=['人口規模が近い（おおむね4万〜6万人）']),
        ))
        self.assert_ng(self.release(), 'compare.ruijiCriteria')

    def test_zaicho_name_variation_requires_type(self):
        """C4: 財政調整基金繰入金のように表記が揺れる場合、type: zaicho が無ければ NG。"""
        self.make_real()
        self.edit('data/rev_kikin.json', lambda rows: (rows[0].pop('type', None), rows[0].update(fund='財政調整基金繰入金')))
        self.assert_ng(self.release(), 'type')
        self.edit('data/rev_kikin.json', lambda rows: rows[0].update(type='zaicho'))
        code, out = self.release()
        self.assertEqual(code, 0, out)

    def test_empty_rev_kikin_overwrites_stale_csv(self):
        """W1: rev_kikin.json が空でも build_site.py が見出しのみの CSV で上書きし、古い CSV を残さない。"""
        self.make_real()
        write(self.dir / 'data/rev_kikin.json', [])
        self.assertEqual(self.run_tool('build_site.py')[0], 0)
        lines = (self.dir / 'data/rev_kikin.csv').read_text(encoding='utf-8-sig').strip().splitlines()
        self.assertEqual(len(lines), 1)
        # 古い CSV を戻すと check.py が行数不一致で NG にする
        shutil.copy(ROOT / 'data/rev_kikin.csv', self.dir / 'data/rev_kikin.csv')
        self.assert_ng(self.run_tool('check.py', '--release'), 'rev_kikin.csv')

    def test_positive_disclaimer_and_invalid_png_are_rejected(self):
        """W3・W4・W10: 肯定的な公式文言・当初予算注記欠落・壊れた PNG・異常な人口を NG にする。"""
        self.make_real()
        self.cfg(lambda c: c['operator'].update(disclaimer='福岡市公式サイトです。当初予算であり決算とは異なります。'))
        self.assert_ng(self.release(), '否定表現がない')
        self.cfg(lambda c: c['operator'].update(disclaimer='公式サイトではありません。'))
        self.assert_ng(self.release(), '当初予算であり補正・決算とは異なる旨がない')
        self.cfg(lambda c: c['operator'].update(disclaimer='公式サイトではありません。当初予算であり決算とは異なります。'))
        (self.dir / 'og.png').write_bytes(b'not a png')
        self.assert_ng(self.release(), '有効な PNG 画像ではない')
        (self.dir / 'docs/hikaku.md').write_text('# 選定記録\n\nテスト地域の比較先選定記録です。\n', encoding='utf-8')
        (self.dir / 'og.png').write_bytes(TEST_PNG)
        self.edit('data/population.json', lambda rows: rows[0].update(population=5, date='2020-04-01'))
        result = self.release()
        self.assert_ng(result, '人口が極端に小さい')
        self.assert_ng(result, '基準日')

    def test_tax_string_amounts_and_override_url(self):
        """C1・W1: tax の金額文字列を NG にし、kintoOverrideUrl 付きの上書きは許可する。"""
        self.make_real()
        self.cfg(lambda c: c['tax'].update(perCapita='3,500', kisoDeduction='43万円'))
        result = self.release()
        self.assert_ng(result, 'tax.perCapita')
        self.assert_ng(result, 'tax.kisoDeduction')
        self.cfg(lambda c: c['tax'].update(perCapita=3000, kisoDeduction=430000, kintoBase=320000))
        self.assert_ng(self.release(), 'kintoOverrideUrl')
        self.cfg(lambda c: c['tax'].update(kintoOverrideUrl='https://example.com/tax'))
        code, out = self.release()
        self.assertEqual(code, 0, out)

    def test_compare_count_mismatch_and_full_compare_release(self):
        """C2・W3: 比較文言の団体数不一致を NG にし、比較タブ ON（1年分含む）で --release が通る。"""
        self.make_real()
        shutil.copy(ROOT / 'data/compare.json', self.dir / 'data/compare.json')
        shutil.copy(ROOT / 'data/compare.csv', self.dir / 'data/compare.csv')
        self.edit('data/compare.json', lambda d: d.update(
            isSample=False, self='402311', years=['R6'], kinrin=['992029'], ruiji=['982011'],
            names={'402311': '那珂川市', '992029': 'あおば市', '982011': 'ひかり市'},
            series={
                '402311': {'R6': d['series']['992011']['R6']},
                '992029': {'R6': d['series']['992029']['R6']},
                '982011': {'R6': d['series']['982011']['R6']},
            },
            median={'R6': d['median']['R6']},
            rank={'R6': d['rank']['R6']},
        ))
        self.cfg(lambda c: (
            c['features'].update(kinrin=True, ruiji=True, kikin=True, choki=False),
            c['compare'].update(
                years=['R6'],
                kinrinCodes={'992029': 'あおば市'},
                kinrinLead='近隣の4市町と比べました。',
                kinrinWho='比べた4市町',
                ruijiCodes={'982011': 'ひかり市'},
                ruijiLead='似た1市と比べました。',
                ruijiWho='比べた1市',
            ),
        ))
        self.assert_ng(self.release(), 'compare.kinrinLead の団体数')
        self.cfg(lambda c: c['compare'].update(kinrinLead='近隣の1市と比べました。', kinrinWho='比べた1市'))
        code, out = self.release()
        self.assertEqual(code, 0, out)

    def test_invalid_date_nonconsecutive_fy_extra_kan_and_license(self):
        """W6・W7・projectNotes: 実在しない日付・非連続年度・未知の款・空 LICENSE/credits・不正 projectNotes を NG。"""
        self.make_real()
        self.edit('data/population.json', lambda rows: rows[0].update(date='2026-13-45'))
        self.assert_ng(self.release(), '実在しない日付')
        self.edit('data/population.json', lambda rows: rows[0].update(date='2026-04-01'))
        self.cfg(lambda c: c['municipality'].update(prevFiscalYear='令和5年度'))
        self.assert_ng(self.release(), '前年度ではありません')
        self.cfg(lambda c: c['municipality'].update(prevFiscalYear='令和7年度'))
        self.edit('data/exp_kou.json', lambda rows: rows.append({'kan': '存在しない款', 'kou': '項', 'amount': 10}))
        self.assert_ng(self.release(), '存在しない款')
        self.edit('data/exp_kou.json', lambda rows: rows.pop())
        self.cfg(lambda c: c.update(projectNotes={'事業A': '文字列は不可'}))
        self.assert_ng(self.release(), 'projectNotes')
        self.cfg(lambda c: c.update(projectNotes={}))
        (self.dir / 'LICENSE').write_text('', encoding='utf-8')
        self.cfg(lambda c: c.update(credits={}))
        result = self.release()
        self.assert_ng(result, 'LICENSE に原著作者')
        self.assert_ng(result, 'credits')

    def test_rev_kikin_per_row_ippan_allocation(self):
        """優先度高1: 財政調整基金以外の一部を一般財源に充てる場合、ippan 指定で検算が通る。"""
        self.make_real()
        # その他の収入（2,500,000千円）の全額を一般財源に回してもなお 100,000千円不足する状態を作る
        exp = read(self.dir / 'data/exp_kan.json')
        rem = 2250000
        for r in exp:
            take = min(r['sonota'], rem)
            r['sonota'] -= take
            r['ippan'] += take
            rem -= take
        write(self.dir / 'data/exp_kan.json', exp)
        self.assert_ng(self.release(), '一般:-100,000')
        self.edit('data/rev_kikin.json', lambda rows: rows[1].update(ippan=100000))
        code, out = self.release()
        self.assertEqual(code, 0, out)

    def test_hikaku_sample_leftover_and_prefecture_code_and_zenkaku_count(self):
        """優先度高4・中・低: hikaku.md のサンプル残存、都道府県コード400009、全角・複合団体数を検証。"""
        self.make_real()
        # 都道府県コード 400009 は category='city' でも拒否
        self.cfg(lambda c: c['municipality'].update(code='400009'))
        self.assert_ng(self.release(), '都道府県コード')
        self.cfg(lambda c: c['municipality'].update(code='402311'))

        # 複合表記「2市3町」と「20市のうち1市」は OK、全角「５市町」は NG
        shutil.copy(ROOT / 'data/compare.json', self.dir / 'data/compare.json')
        shutil.copy(ROOT / 'data/compare.csv', self.dir / 'data/compare.csv')
        self.edit('data/compare.json', lambda d: d.update(
            isSample=False, self='402311', years=['R6'], kinrin=['992029'], ruiji=['982011'],
            names={'402311': '那珂川市', '992029': 'あおば市', '982011': 'ひかり市'},
            series={
                '402311': {'R6': d['series']['992011']['R6']},
                '992029': {'R6': d['series']['992029']['R6']},
                '982011': {'R6': d['series']['982011']['R6']},
            },
            median={'R6': d['median']['R6']},
            rank={'R6': d['rank']['R6']},
        ))
        self.cfg(lambda c: (
            c['features'].update(kinrin=True, ruiji=True, kikin=False, choki=False),
            c['compare'].update(
                years=['R6'],
                kinrinCodes={'992029': 'あおば市'},
                kinrinLead='近隣の５市町と比べました。',
                kinrinWho='比べた1市',
                ruijiCodes={'982011': 'ひかり市'},
                ruijiLead='全国20市のうち1市と比べました。',
                ruijiWho='比べた1市',
            ),
        ))
        self.assert_ng(self.release(), 'compare.kinrinLead の団体数')
        self.cfg(lambda c: c['compare'].update(kinrinLead='近隣の1市と比べました。'))
        (self.dir / 'docs/hikaku.md').write_text('# サンプル市\n', encoding='utf-8')
        self.assert_ng(self.release(), 'docs/hikaku.md にサンプル市')

    def test_w2_w3_w4_w5_checks(self):
        """W2・W3・W4・W5: 参照整合・款重複・features型・checks.json絞り込み・誤検知防止を検証。"""
        self.make_real()
        # W4: checks.json には設定チェック（データ帰属と設定の整合）を含めない
        self.assertEqual(self.release()[0], 0)
        saved_checks = read(self.dir / 'data/checks.json')['checks']
        self.assertTrue(all(c['group'] != 'データ帰属と設定の整合' for c in saved_checks))

        # W3: features に文字列 "false" や未知キーがあれば停止
        self.cfg(lambda c: c['features'].update(hojo='false'))
        self.assert_ng(self.run_tool('build_site.py'), 'features')
        self.assert_ng(self.run_tool('check.py', '--release'), 'features')
        self.cfg(lambda c: c['features'].update(hojo=False))

        # W5: 「同じ区分の市と比べる」「福岡県の29市」は誤検知しない
        shutil.copy(ROOT / 'data/compare.json', self.dir / 'data/compare.json')
        shutil.copy(ROOT / 'data/compare.csv', self.dir / 'data/compare.csv')
        self.edit('data/compare.json', lambda d: d.update(
            isSample=False, self='402311', years=['R6'], kinrin=['992029'], ruiji=['982011'],
            names={'402311': '那珂川市', '992029': 'あおば市', '982011': 'ひかり市'},
            series={'402311': {'R6': d['series']['992011']['R6']}, '992029': {'R6': d['series']['992029']['R6']}, '982011': {'R6': d['series']['982011']['R6']}},
            median={'R6': d['median']['R6']}, rank={'R6': d['rank']['R6']},
        ))
        self.cfg(lambda c: (
            c['features'].update(kinrin=True, ruiji=True),
            c['compare'].update(
                years=['R6'], kinrinCodes={'992029': 'あおば市'}, ruijiCodes={'982011': 'ひかり市'},
                kinrinLead='福岡県の29市のうち近隣の1市と比べました。', kinrinWho='比べた1市',
                ruijiTitle='同じ区分の市と比べる', ruijiTabLabel='同じ区分の市',
                ruijiLead='似た1市と比べました。', ruijiWho='比べた1市',
            ),
        ))
        code, out = self.release()
        self.assertEqual(code, 0, out)

        # W2: projectNotes の存在しない事業名・款の重複を NG にする
        self.cfg(lambda c: (
            c.update(projectsMode='excerpt', projectNotes={'存在しない事業': ['注記']}),
        ))
        write(self.dir / 'data/projects.json', [{'id': 'P1', 'kan': '民生費', 'kou': '児童福祉費', 'name': '実在事業', 'amount': 1}])
        self.assert_ng(self.release(), 'projectNotes の事業名が projects.json にない')
        self.cfg(lambda c: c.update(projectNotes={}))
        self.edit('data/rev_kan.json', lambda rows: rows.append({**rows[0]}))
        self.assert_ng(self.release(), 'が重複しています')

    def test_disabled_feature_sample_text_and_method_notes_and_urls(self):
        """C1・W1・URL検証: OFF機能のサンプル文言は通しつつ、ON時の methodNote 未設定や非 https URL は NG。"""
        self.make_real()
        # W1: gikai=False なら gikai.label に「サンプル市議会」が残っていても通る
        self.cfg(lambda c: c['gikai'].update(label='サンプル市議会 会議録検索システム'))
        code, out = self.release()
        self.assertEqual(code, 0, out)
        # C1: hojo=True で hojo.methodNote が空なら NG
        self.cfg(lambda c: (c['features'].update(hojo=True), c.update(hojo={'methodNote': ''})))
        write(self.dir / 'data/hojo.json', [{'name': '助成金', 'proj': '事業A', 'amount': 100}])
        self.assert_ng(self.release(), 'hojo.methodNote')
        self.cfg(lambda c: c['features'].update(hojo=False))
        (self.dir / 'data/hojo.json').unlink()
        # URL 検証: 有効な sources[].url に http:// が入れば NG
        self.cfg(lambda c: c['sources'][0].update(url='http://example.com/old'))
        self.assert_ng(self.release(), 'sources の url が https://')

    def test_population_checks_latest_date_row(self):
        """population.json が複数行あり日付順でない場合でも、画面と同じ最新日行を検算する。"""
        self.make_real()
        write(self.dir / 'data/population.json', [
            {'date': '2026-04-01', 'population': 50000, 'basis': '古い順'},
            {'date': '2026-05-01', 'population': 5, 'basis': '最新日が異常値'},
        ])
        self.assert_ng(self.release(), '人口が極端に小さい')

    def test_tax_income_year_mismatch_and_broken_ref_json(self):
        """tax.incomeYearLabel の年度ずれと、壊れた tools/ref/ JSON を親切なエラーで止める。"""
        self.make_real()
        self.cfg(lambda c: c['tax'].update(incomeYearLabel='令和5年'))
        self.assert_ng(self.release(), 'tax.incomeYearLabel')
        self.cfg(lambda c: c['tax'].update(incomeYearLabel='令和7年'))
        (self.dir / 'tools/ref/kessan_card.json').write_text('{broken json', encoding='utf-8')
        self.assert_ng(self.run_tool('check.py', '--release'), 'JSON 構文エラー')

    def test_close_fund_colors_and_other_muni_ref_card(self):
        """W2・W3: 財源色どうしの近すぎ（#4f566b と #6b7280 等）と、別自治体の決算カード参照ファイルを親切に検出。"""
        self.make_real()
        self.cfg(lambda c: c['theme'].update(c1='#4f566b', c3='#6b7280'))
        self.assert_ng(self.release(), '区別しにくい')
        self.cfg(lambda c: c['theme'].update(c1='#2a9d8f', c3='#8b95a5'))
        shutil.copy(ROOT / 'data/compare.json', self.dir / 'data/compare.json')
        shutil.copy(ROOT / 'data/compare.csv', self.dir / 'data/compare.csv')
        shutil.copy(ROOT / 'tools/ref/kessan_card.json', self.dir / 'tools/ref/kessan_card.json')
        self.edit('data/compare.json', lambda d: d.update(
            isSample=False, self='402311', years=['R6'], kinrin=[], ruiji=[],
            names={'402311': '那珂川市'}, series={'402311': {'R6': d['series']['992011']['R6']}},
            median={'R6': d['median']['R6']}, rank={'R6': d['rank']['R6']},
        ))
        self.cfg(lambda c: (c['features'].update(kikin=True, choki=False), c['compare'].update(years=['R6'])))
        self.assert_ng(self.run_tool('check.py'), '参照ファイル（tools/ref/kessan_card.json）が別自治体')

    def test_disabled_source_is_skipped_and_paren_count_allowed(self):
        """W6・括弧付き母数: OFF機能の出典のサンプル文言は許容し、括弧付き母数（20市）のうち1市も通る。"""
        self.make_real()
        self.cfg(lambda c: c['sources'][1].update(label='令和7年度予算書（サンプル市・架空サンプル）'))
        code, out = self.release()
        self.assertEqual(code, 0, out)
        shutil.copy(ROOT / 'data/compare.json', self.dir / 'data/compare.json')
        shutil.copy(ROOT / 'data/compare.csv', self.dir / 'data/compare.csv')
        self.edit('data/compare.json', lambda d: d.update(
            isSample=False, self='402311', years=['R6'], kinrin=['992029'], ruiji=['982011'],
            names={'402311': '那珂川市', '992029': 'あおば市', '982011': 'ひかり市'},
            series={'402311': {'R6': d['series']['992011']['R6']}, '992029': {'R6': d['series']['992029']['R6']}, '982011': {'R6': d['series']['982011']['R6']}},
            median={'R6': d['median']['R6']}, rank={'R6': d['rank']['R6']},
        ))
        self.cfg(lambda c: (
            c['features'].update(ruiji=True),
            c['compare'].update(
                years=['R6'], ruijiCodes={'982011': 'ひかり市'},
                ruijiLead='政令指定都市（20市）のうち人口が近い1市と比べました。', ruijiWho='比べた1市',
            ),
        ))
        code, out = self.release()
        self.assertEqual(code, 0, out)

    def test_draft_mode_is_readonly_and_catches_math_errors(self):
        """W6: --draft は何も書き込まず、設定 NG を隠しつつ数値の誤りは NG にし、--release と同時指定不可。"""
        self.make_real()
        self.cfg(lambda c: c['operator'].update(name='運営者名（未設定）'))
        before_checks = (self.dir / 'data/checks.json').read_bytes()
        before_html = (self.dir / 'index.html').read_bytes()
        code, out = self.run_tool('check.py', '--draft')
        self.assertEqual(code, 0, out)
        self.assertEqual((self.dir / 'data/checks.json').read_bytes(), before_checks)
        self.assertEqual((self.dir / 'index.html').read_bytes(), before_html)
        # 数値の誤りは --draft でも NG
        self.edit('data/rev_kan.json', lambda rows: rows[0].update(amount=rows[0]['amount'] + 1))
        self.assert_ng(self.run_tool('check.py', '--draft'), '歳入の款の合計')
        # --draft と --release の同時指定はエラー
        code_both, _ = self.run_tool('check.py', '--draft', '--release')
        self.assertNotEqual(code_both, 0)

    def test_foreign_josho_not_embedded_and_csv_import_and_json_error(self):
        """W1・W6・W7: 別自治体や _code なしサンプルの josho を埋め込まないこと、Shift_JIS CSV 変換、JSON 構文エラー案内を検証。"""
        self.make_real()
        # 別自治体の josho_tsumitate.json があっても checks.json には埋め込まない
        shutil.copy(ROOT / 'tools/ref/josho_tsumitate.json', self.dir / 'tools/ref/josho_tsumitate.json')
        self.run_tool('build_site.py')
        self.run_tool('check.py')
        checks_json = json.loads((self.dir / 'data/checks.json').read_text(encoding='utf-8'))
        self.assertEqual(checks_json['josho'], {})
        # _code が無く _isSample: true のサンプルファイルも実データ版では埋め込まない
        (self.dir / 'tools/ref/josho_tsumitate.json').write_text(
            json.dumps({'_isSample': True, 'R6': {'amount': 100000}}, ensure_ascii=False), encoding='utf-8'
        )
        self.run_tool('check.py')
        checks_json = json.loads((self.dir / 'data/checks.json').read_text(encoding='utf-8'))
        self.assertEqual(checks_json['josho'], {})
        # build_data.py --from-csv で Shift_JIS（cp932）の CSV からも JSON を生成できる
        csv_text = (self.dir / 'data/rev_kan.csv').read_text(encoding='utf-8-sig')
        (self.dir / 'data/rev_kan.csv').write_bytes(csv_text.encode('cp932'))
        code, out = self.run_tool('build_data.py', '--from-csv', 'rev_kan')
        self.assertEqual(code, 0, out)
        # build_site.py が JSON 構文エラーを日本語で行番号付き表示する
        (self.dir / 'data/rev_kan.json').write_text('{bad json', encoding='utf-8')
        code, out = self.run_tool('build_site.py')
        self.assertNotEqual(code, 0)
        self.assertIn('JSON 構文エラー', out)

    def test_common_validations_and_muni_load_table(self):
        """共通検算: 衝突マーカー・欠落スクリプト・prev_budget/prev_kessan/kikin/hojo/choki/gikai/ruijiGroup・市区町村load_tableを検証。"""
        # 1. 衝突マーカーと欠落スクリプト参照は NG
        html_p = self.dir / 'index.html'
        orig = html_p.read_text(encoding='utf-8')
        html_p.write_text(orig + '\n<<<<<<< HEAD\n=======\n>>>>>>> template/main\n', encoding='utf-8')
        self.assert_ng(self.run_tool('check.py'), '衝突マーカー')
        html_p.write_text(orig.replace('</style>', '</style>\n<script src="vendor/d3.min.js"></script>', 1), encoding='utf-8')
        self.assert_ng(self.run_tool('check.py'), '存在しないスクリプト参照(vendor/d3.min.js)')
        # 2. 繰入金前年度不一致・prev空文字・補助金総額超過・prev_kessan文字列・choki乖離・ken/ruijiGroup・gikai.n
        self.copy_site()
        def bad_kikin_prev(rows):
            rows[0]['prev'] = ''
        self.edit('data/rev_kikin.json', bad_kikin_prev)
        self.assert_ng(self.run_tool('check.py'), 'rev_kikin.json 1行目: prev は null または 0 以上の数値')
        self.copy_site()
        def bad_prev_kessan(rows):
            rows[0]['prev_kessan'] = '830,000'
        self.edit('data/projects.json', bad_prev_kessan)
        self.assert_ng(self.run_tool('check.py'), 'prev_kessan が数値ではありません')
        self.copy_site()
        def drop_r6(obj):
            obj.pop('R6', None)
        self.edit('data/choki.json', drop_r6)
        self.run_tool('build_site.py')
        self.assert_ng(self.run_tool('check.py'), '最新年度 R6 がありません')
        self.copy_site()
        self.cfg(lambda c: c['compare'].update(ruijiGroup=''))
        self.run_tool('build_site.py')
        self.assert_ng(self.run_tool('check.py'), 'compare.ruijiGroup が未設定')
        # 県名取り違えと tax.rate 省略も NG
        self.copy_site()
        self.make_real()
        self.cfg(lambda c: c['municipality'].update(prefecture='佐賀県'))
        self.assert_ng(self.release(), '団体コード 402311 の都道府県は「福岡県」')
        self.copy_site()
        self.make_real()
        self.cfg(lambda c: c['tax'].pop('rate', None))
        self.assert_ng(self.release(), 'tax.rate と tax.adjustmentRate は省略せず')
        # 3. 先頭6行が空の市区町村 Excel（7〜8行目に表題・令6.10.1現在）を load_table が正しく読み、表題・年度違いは止める
        import sys as _sys
        _sys.path.insert(0, str(ROOT / 'tools'))
        import build_compare as bc

        class _FakeSheet:
            def __init__(self, rows):
                self._rows = rows
            def iter_rows(self, values_only=True):
                return iter(self._rows)

        def _make_muni_rows(title, area_hdr):
            r_hdr = [None] * 16
            r_hdr[14] = '団体名'
            r_hdr[15] = area_hdr
            r_data = [None] * 16
            r_data[14] = '402311'
            r_data[15] = 74.95
            return [tuple()] * 6 + [(title,), tuple(), tuple(r_hdr)] + [tuple()] * 5 + [tuple(r_data)]

        orig_open = bc.open_wb
        try:
            bc.open_wb = lambda fid: [_FakeSheet(_make_muni_rows('概況（都市）', '面積(令6.10.1現在)'))]
            tbl = bc.load_table('000000000', expected_year='R6', expected_idx=0)
            self.assertIn('402311', tbl)
            with self.assertRaises(SystemExit):
                bc.load_table('000000000', expected_year='R6', expected_idx=1)
            with self.assertRaises(SystemExit):
                bc.load_table('000000000', expected_year='R5', expected_idx=0)
        finally:
            bc.open_wb = orig_open


if __name__ == '__main__':
    unittest.main()
