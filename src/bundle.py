"""把 dist/election 打包成一個 zip，給網站核對後使用：dist/election-<日期>-<commit 前 7 碼>.zip

打包前重驗切片與 SHA-256；資料是用還沒提交的程式產生的就不打包。用法：python src/bundle.py
"""
import json
import sys
import zipfile

import slices
from datasets import DIST


def main() -> int:
    meta = json.loads((DIST / "meta.json").read_text(encoding="utf-8"))
    bad = slices.problems(DIST)
    if meta["sourceDirty"]:
        bad.append("資料是用還沒提交的程式產生的：先 commit，再跑 python src/export_json.py")
    if bad:
        print("沒有打包：", *bad, sep="\n  ")
        return 1
    out = DIST.parent / f"election-{meta['generated']}-{meta['sourceCommit'][:7]}.zip"
    names = ["SHA256SUMS", *slices.hashes(DIST, with_meta=True)]
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for n in names:
            z.write(DIST / n, n)
    print(f"{out.name}：{len(names)} 個檔，{out.stat().st_size / 1024:.0f} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
