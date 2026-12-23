"""CSV（表計算ソフトで作成した表）から data/*.json を生成するツール。

使い方:
    # data/*.csv（Excel や Google スプレッドシートで編集・UTF-8 CSV 保存）から data/*.json を生成
    python3 tools/build_data.py --from-csv

    # 特定のファイルだけ変換する場合
    python3 tools/build_data.py --from-csv rev_kan exp_kan

対象ファイル（data/<名前>.csv → data/<名前>.json）:
    rev_kan, rev_kou, rev_kikin, exp_kan, exp_kou, projects, population, hojo

変換後は次を実行して index.html への反映と検算を行ってください:
    python3 tools/build_site.py
    python3 tools/check.py --draft
"""
import argparse
import csv
import io
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / 'data'

# 各テーブルの数値列（カンマ区切り文字列も整数に変換。空欄は省略または None）
INT_FIELDS = {
    'rev_kan': {'no', 'amount', 'prev'},
    'rev_kou': {'amount'},
    'rev_kikin': {'amount', 'prev', 'ippan'},
    'exp_kan': {'no', 'amount', 'prev', 'kenkoku', 'chihousai', 'sonota', 'ippan'},
    'exp_kou': {'amount'},
    'projects': {'amount', 'page', 'prev_budget', 'prev_kessan', 'prev_page'},
    'population': {'population'},
    'hojo': {'amount', 'page'},
}
OPTIONAL_EMPTY_FIELDS = {'prev_budget', 'prev_kessan', 'prev_page', 'page', 'ippan', 'type', 'basis'}
OPTIONAL_EMPTY_BY_TABLE = {'rev_kikin': {'prev'}}


def parse_int(val, fname, row_no, col):
    s = str(val).strip().replace(',', '').replace('，', '').replace('−', '-').replace('－', '-')
    if s.startswith(('△', '▲')):
        s = '-' + s[1:].strip()
    if s == '':
        return None
    try:
        f = float(s)
    except ValueError:
        raise SystemExit(f'{fname} {row_no}行目 列 "{col}": 数値として読めません（{val!r}）')
    if f != int(f):
        raise SystemExit(f'{fname} {row_no}行目 列 "{col}": 整数（千円・人など）で入力してください（{val!r}）')
    return int(f)


def read_csv_text(csv_path):
    """UTF-8（BOM 付き可）で読み込み、日本語版 Excel の既定 Shift_JIS（cp932）にも対応する。"""
    raw_bytes = csv_path.read_bytes()
    for enc in ('utf-8-sig', 'cp932'):
        try:
            return raw_bytes.decode(enc)
        except UnicodeDecodeError:
            continue
    raise SystemExit(
        f'{csv_path.relative_to(ROOT)} の文字コードを読み込めませんでした。\n'
        'Excel で「CSV UTF-8（コンマ区切り）」形式で保存し直してください。'
    )


def parse_csv_table(name, allow_empty=False):
    csv_path = DATA_DIR / f'{name}.csv'
    json_path = DATA_DIR / f'{name}.json'
    if not csv_path.exists():
        return None
    int_cols = INT_FIELDS[name]
    opt_cols = OPTIONAL_EMPTY_FIELDS | OPTIONAL_EMPTY_BY_TABLE.get(name, set())
    rows = []
    text = read_csv_text(csv_path)
    reader = csv.DictReader(io.StringIO(text, newline=''))
    if not reader.fieldnames:
        raise SystemExit(f'{csv_path.relative_to(ROOT)}: 見出し行が空です。')
    for row_no, raw in enumerate(reader, start=2):
        if not any((v or '').strip() for v in raw.values()):
            continue
        item = {}
        for k, v in raw.items():
            if not k or k.strip() == 'isSample':
                continue
            col = k.strip()
            txt = (v or '').strip()
            if col in int_cols:
                num = parse_int(txt, csv_path.name, row_no, col)
                if num is None:
                    if col in opt_cols:
                        continue
                    raise SystemExit(f'{csv_path.name} {row_no}行目 列 "{col}": 必須の数値が空欄です。')
                item[col] = num
            else:
                if txt == '' and col in opt_cols:
                    continue
                item[col] = txt
        rows.append(item)
    if not rows and not allow_empty:
        raise SystemExit(
            f'{csv_path.relative_to(ROOT)} にデータ行がありません（0件のため {json_path.name} は上書きしませんでした）。\n'
            '空配列で上書きしたい場合のみ --allow-empty を付けて実行してください。'
        )
    return (json_path, rows)


def main():
    ap = argparse.ArgumentParser(description='CSV から data/*.json を生成する補助スクリプト')
    ap.add_argument('--from-csv', action='store_true', help='data/*.csv を読み込んで data/*.json を生成する')
    ap.add_argument('--allow-empty', action='store_true', help='データ行が 0 件の CSV でも空配列として上書きを許可する')
    ap.add_argument('tables', nargs='*', help='変換するテーブル名（省略時は存在する対象 CSV をすべて変換）')
    args = ap.parse_args()

    if not args.from_csv:
        print('表計算ソフト（Excel / Google スプレッドシート）で作った CSV から data/*.json を生成できます。')
        print('使い方: python3 tools/build_data.py --from-csv [テーブル名 ...]')
        print('対象テーブル: ' + ', '.join(INT_FIELDS))
        print('データ形式の詳細は docs/fork-guide.md を参照してください。')
        return

    targets = args.tables or list(INT_FIELDS)
    unknown = [t for t in targets if t not in INT_FIELDS]
    if unknown:
        raise SystemExit(f'未知のテーブル名です: {", ".join(unknown)}\n指定可能: {", ".join(INT_FIELDS)}')

    # まず全対象テーブルの読み込み・検証を済ませてから一括書き込み（途中失敗で部分上書きしない）
    parsed = []
    for name in targets:
        res = parse_csv_table(name, allow_empty=args.allow_empty)
        if res is not None:
            parsed.append((name, res[0], res[1]))
    if not parsed:
        raise SystemExit('変換対象の data/*.csv が見つかりませんでした。')
    done = []
    for name, json_path, rows in parsed:
        json_path.write_text(json.dumps(rows, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
        done.append(f'{name}.json（{len(rows)}件）')
    print('変換完了: ' + ' / '.join(done))
    print('次に python3 tools/build_site.py && python3 tools/check.py --draft を実行してください。')


if __name__ == '__main__':
    main()
