"""檢查英文對照表：每句的 {0}、HTML 標籤、跳脫字元都要跟中文一致，不能留中文。用法：python src/check_en.py [檔案…]"""
import json
import re
import sys
from collections import Counter

import i18n


def problems(zh: str, en: str) -> list[str]:
    zh = zh.split(".html|", 1)[-1]
    out = []
    if m := i18n.CJK.search(en):
        out.append(f"還有中文「{m[0]}」")
    for name, pat in (("{n}", r"\{\d+\}"), ("標籤", r"</?[a-zA-Z][\w-]*"), ("class/id/data", r"(?:class|id|data-[\w-]+|href|style|type|viewBox)=\"[^\"]*\""), ("跳脫", r"\\[^\"'`]"), ("雙引號", r"\"")):
        a, b = Counter(re.findall(pat, zh)), Counter(re.findall(pat, en))
        if a != b:
            out.append(f"{name} 不同：少 {list((a - b).elements())} 多 {list((b - a).elements())}")
    if not en.strip() and re.search(r"[\u3400-\u9fff]", zh) and len(zh.strip()) > 2:
        out.append("空的")
    return out


if __name__ == "__main__":
    bad = 0
    for f in sys.argv[1:] or [str(i18n.TABLE)]:
        table = json.loads(open(f, encoding="utf-8").read())
        for k, v in table.items():
            if k != "code" and (p := problems(k, v)):
                bad += 1
                print(repr(k[:90]), "→", repr(v[:90]), p)
        print(f, len(table), "句")
    sys.exit(bool(bad))
