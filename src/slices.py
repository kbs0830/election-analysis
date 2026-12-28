"""把 dist/election 的大檔切小，並算 SHA-256。原本的整包檔案不動，切片是另外多出來的：

  summary/<file>.json            資料集去掉鄉鎮部分（town、tname）：進頁面、看全台縣市只要這個
  by-county/<代碼>/<file>.json   一個縣市的鄉鎮資料 {town, tname}；geo-town 是 {vb, t}
  SHA256SUMS                     每個檔一行，`sha256sum -c SHA256SUMS` 可以直接核對

代碼＝內政部縣市代碼（63000 台北市…），對照表在 meta.json 的 counties。merge() 能把切片拼回整包，validate.py 每次都會核對。
export_json.py 會呼叫，不用單獨跑。
"""
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

from datasets import DATASETS
from paths import ROOT

COUNTY_CODE = {
    "台北市": "63000", "高雄市": "64000", "新北市": "65000", "台中市": "66000", "台南市": "67000", "桃園市": "68000", "宜蘭縣": "10002", "新竹縣": "10004",
    "苗栗縣": "10005", "彰化縣": "10007", "南投縣": "10008", "雲林縣": "10009", "嘉義縣": "10010", "屏東縣": "10013", "台東縣": "10014", "花蓮縣": "10015",
    "澎湖縣": "10016", "基隆市": "10017", "新竹市": "10018", "嘉義市": "10020", "連江縣": "09007", "金門縣": "09020",
}
FILES = [d["file"] for d in DATASETS]
OWNED = ("summary", "by-county")  # 這支程式自己產生的資料夾，每次重建


def dump(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode())


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def cut(x: dict) -> tuple[dict, dict[str, dict]]:
    """整包 → (摘要, {縣市: {town, tname}})。"""
    parts = {c: {"town": t, "tname": {k: v for k, v in x["tname"].items() if k.split("/")[0] == c}} for c, t in x["town"].items()}
    return {k: v for k, v in x.items() if k not in ("town", "tname")}, parts


def merge(summary: dict, parts: dict[str, dict]) -> dict:
    names: dict = {}
    for p in parts.values():
        names.update(p["tname"])
    return {**summary, "town": {c: p["town"] for c, p in parts.items()}, "tname": names}


def write_slices(dist: Path) -> None:
    for d in OWNED:
        shutil.rmtree(dist / d, ignore_errors=True)
    for name in FILES:
        summary, parts = cut(read(dist / f"{name}.json"))
        dump(dist / "summary" / f"{name}.json", summary)
        for county, p in parts.items():
            dump(dist / "by-county" / COUNTY_CODE[county] / f"{name}.json", p)
    for county, g in read(dist / "geo-town.json")["town"].items():
        dump(dist / "by-county" / COUNTY_CODE[county] / "geo-town.json", g)


def problems(dist: Path) -> list[str]:
    """切片拼回去要跟整包一樣；SHA256SUMS 要跟檔案一致、一個不漏。"""
    out = []
    for name in FILES:
        parts = {c: read(f) for c, code in COUNTY_CODE.items() if (f := dist / "by-county" / code / f"{name}.json").exists()}
        if merge(read(dist / "summary" / f"{name}.json"), parts) != read(dist / f"{name}.json"):
            out.append(f"{name}: 切片拼回去跟整包不同")
    geo = {c: read(dist / "by-county" / code / "geo-town.json") for c, code in COUNTY_CODE.items()}
    if geo != read(dist / "geo-town.json")["town"]:
        out.append("geo-town: 切片拼回去跟整包不同")
    listed = {n: h for h, n in (line.split("  ", 1) for line in (dist / "SHA256SUMS").read_text(encoding="utf-8").splitlines())}
    real = hashes(dist, with_meta=True)
    out += [f"SHA256SUMS 不符：{n}" for n in sorted(set(listed) | set(real)) if listed.get(n) != real.get(n)]
    return out


def hashes(dist: Path, with_meta: bool = False) -> dict[str, str]:
    files = sorted(p for p in dist.rglob("*.json") if with_meta or p != dist / "meta.json")
    return {p.relative_to(dist).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}


def write_sums(dist: Path) -> None:
    (dist / "SHA256SUMS").write_bytes("".join(f"{h}  {n}\n" for n, h in hashes(dist, with_meta=True).items()).encode())


def source() -> dict:
    """產生這批資料的程式版本；有還沒提交的修改就標出來。用 diff 比內容：git status 在 Windows 會把只差換行的檔案也算進去。"""
    def git(*a: str) -> str:
        return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()

    try:
        return {"sourceCommit": git("rev-parse", "HEAD"), "sourceDirty": bool(git("diff", "--name-only", "HEAD"))}
    except (OSError, subprocess.CalledProcessError):
        return {"sourceCommit": None, "sourceDirty": True}
