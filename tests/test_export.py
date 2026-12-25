"""下載資料（site/export.js）：CSV 跳脫、公式防呆、欄位數。圖卡與按鈕在 tests/e2e。"""
import csv
import io
import json
import shutil
import subprocess

import pytest

from paths import ROOT

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="沒有 node")


def run(expr: str, table=None) -> str:
    code = "globalThis.window={};" + (ROOT / "site" / "export.js").read_text(encoding="utf-8") + f"\nconst t={json.dumps(table)};process.stdout.write(JSON.stringify({expr}))"
    return json.loads(subprocess.run(["node", "-"], input=code.encode(), capture_output=True, check=True).stdout)


def test_csv_round_trip():
    """逗號、引號、換行、中文、空白、0、負數，讀回來都一樣；每列欄位數相同。"""
    rows = [["台北市", 'A"B', "一,二", "上\r\n下", 0, -3.5, None], ["連江縣", "", "Lahuy．Ipin", "x\ny", 12345, 1e-3, None]]
    text = run("window.EXPORT.csv(t,'中選會。授權說明')", {"cols": [[f"欄{i}", ""] for i in range(7)], "rows": rows})
    assert text.startswith("\ufeff") and text.endswith("\r\n")
    got = list(csv.reader(io.StringIO(text[1:], newline=""), strict=True))
    assert got[0] == [f"欄{i}" for i in range(7)] + ["資料來源"]
    assert [r[:7] for r in got[1:]] == [["" if v is None else str(v) for v in r] for r in rows]
    assert {len(r) for r in got} == {8} and "中選會" in got[1][7] and "election.kbs0830.com" in got[1][7]


@pytest.mark.parametrize("bad", ["=1+1", "+1", "-1", "@SUM(A1)", "\t=1", "\r=1", '=HYPERLINK("http://x","y")'])
def test_formula_is_defused(bad):
    assert next(csv.reader([run("window.EXPORT.cell(t)", bad)], strict=True), [""])[0].startswith("'") or "\r" in bad
    assert run("window.EXPORT.cell(t)", bad).lstrip('"').startswith("'")


def test_numbers_are_not_quoted():
    assert [run("window.EXPORT.cell(t)", v) for v in (-14.7, 0, 1000000)] == ["-14.7", "0", "1000000"]
    assert run("[NaN,Infinity,undefined,null].map(window.EXPORT.cell)") == ["", "", "", ""]


def test_uneven_rows_are_refused():
    assert run("(()=>{try{window.EXPORT.csv(t,'x');return'過'}catch(e){return e.message}})()", {"cols": [["a", ""], ["b", ""]], "rows": [["1", "2"], ["只有一欄"]]}).startswith("欄位數不一致")


def test_json_has_fields_and_license():
    x = json.loads(run("window.EXPORT.json({title:'標題',note:'說明',source:'來源',table:t},'https://election.kbs0830.com/#a')", {"cols": [["縣市", "名稱"], ["率", "百分比"]], "rows": [["台北市", None]]}))
    assert x["rows"] == [{"縣市": "台北市", "率": None}] and x["fields"][1] == {"name": "率", "description": "百分比"}
    assert x["license"] == "https://data.gov.tw/license" and x["url"].startswith("https://election.kbs0830.com/")
