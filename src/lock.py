"""Python 套件的鎖定檔：每個套件（含間接用到的）固定版本，並列出 PyPI 上每個檔案的 SHA-256，pip 安裝時會逐一核對。

  python src/lock.py           requirements-dev.txt、requirements-e2e.txt → 同名的 .lock（改了 requirements*.txt 之後跑，要連網）
  python src/lock.py --audit   查鎖定的版本在 PyPI 有沒有已知漏洞，有就用代碼 1 結束（CI 會跑）

安裝：pip install --require-hashes -r requirements-dev.lock。只用標準函式庫，CI 不必為了檢查再裝別的套件。
要在 Windows 上產生：這樣才會包含 Windows 才需要的 colorama 等套件，它們在 Linux 上裝了也沒有影響。
"""
import json
import re
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from paths import ROOT

NAMES = ("requirements-dev", "requirements-e2e")
PIN = re.compile(r"^([\w.-]+)==([\w.!+-]+)", re.M)

# 看過、確定影響不到這個專案的漏洞。只在還沒有修正版的時候放行；有修正版了就要更新，這裡的也要拿掉。
ALLOW = {"GHSA-rr9w-vmjp-9cg9": "pillow 的 ImageMath 整數除法會當掉；pillow 是 matplotlib 帶進來的，這裡沒有用 ImageMath"}


def pypi(name: str, version: str) -> dict:
    for wait in (2, 5, None):
        try:
            with urllib.request.urlopen(f"https://pypi.org/pypi/{name}/{version}/json", timeout=30) as r:
                return json.load(r)
        except OSError:
            if wait is None:
                raise
            time.sleep(wait)
    raise AssertionError


def resolve(name: str) -> list[tuple[str, str]]:
    """讓 pip 算出全部要裝的套件與版本，不真的安裝。"""
    out = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--dry-run", "--ignore-installed", "--only-binary=:all:", "--report", "-", "-r", str(ROOT / f"{name}.txt")], check=True, stdout=subprocess.PIPE, encoding="utf-8").stdout
    return sorted((re.sub(r"[-_.]+", "-", i["metadata"]["name"]).lower(), i["metadata"]["version"]) for i in json.loads(out)["install"])


def lock() -> None:
    for name in NAMES:
        pins = resolve(name)
        with ThreadPoolExecutor(8) as pool:
            info = list(pool.map(lambda p: pypi(*p), pins))
        text = f"# 由 src/lock.py 從 {name}.txt 產生，不要手改\n"
        for (n, v), x in zip(pins, info):
            text += f"{n}=={v}" + "".join(f" \\\n    --hash=sha256:{h}" for h in sorted({u["digests"]["sha256"] for u in x["urls"] if not u["yanked"]})) + "\n"
        (ROOT / f"{name}.lock").write_text(text, encoding="utf-8", newline="\n")
        print(f"{name}.lock：{len(pins)} 個套件")


def audit() -> int:
    pins = sorted({p for name in NAMES for p in PIN.findall((ROOT / f"{name}.lock").read_text(encoding="utf-8"))})
    with ThreadPoolExecutor(8) as pool:
        info = list(pool.map(lambda p: pypi(*p), pins))
    bad = 0
    for (n, v), x in zip(pins, info):
        for q in x["vulnerabilities"]:
            if q.get("withdrawn"):
                continue
            why = None if q["fixed_in"] else ALLOW.get(q["id"])
            bad += not why
            print(f"{'放行' if why else '要處理'}　{n} {v}：{'、'.join([q['id'], *q['aliases']])}，修正版本 {'、'.join(q['fixed_in']) or '還沒有'}" + (f"。{why}" if why else ""))
    print(f"查了 {len(pins)} 個套件，{bad} 個漏洞要處理")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(audit() if "--audit" in sys.argv[1:] else lock())
