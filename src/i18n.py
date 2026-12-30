"""英文版：把頁面裡的中文句子換成 i18n/en.json 的英文，其餘程式一字不動。沒有翻到的句子會讓產生線上版停下來。

一個「句子」＝HTML 的一段文字、一個屬性，或 JS 的一個字串。樣板字串 `共 ${n} 個` 的鍵是「共 {0} 個」，英文可以調換 {0}、{1} 的順序。
地名、政黨、人名這些資料裡的字不在這裡翻（它們同時是程式的鍵），由 site/en.js 在畫面上換。
用法：python src/i18n.py            列出還沒翻的句子
"""
import json
import re
from dataclasses import dataclass, field

from paths import ROOT

TABLE, NAMES = ROOT / "i18n" / "en.json", ROOT / "i18n" / "names.json"
CJK = re.compile(r"[\u3400-\u9fff\uf900-\ufaff\u3001-\u303f\uff01-\uff5e]")
HAN = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")
ATTRS = "aria-label|title|content|placeholder|alt"


@dataclass
class Text:
    """JS 裡的一個字串：位置（含引號）、引號、文字與 ${} 交錯。parts[0] 文字、exprs[0]、parts[1]…"""
    start: int
    end: int
    quote: str
    parts: list[str]
    exprs: list[tuple[int, int]] = field(default_factory=list)

    @property
    def key(self) -> str:
        return "".join(p + (f"{{{i}}}" if i < len(self.exprs) else "") for i, p in enumerate(self.parts))


def regex_here(js: str, i: int) -> bool:
    """這個 / 是正規表示式的開頭，還是除號：看前面那個字。"""
    before = js[:i].rstrip()
    return not before or before[-1] in "(,=:[!&|?{};+-*%<>~^" or bool(re.search(r"\b(return|typeof|case|in|of)$", before[-8:]))


def strings(js: str) -> list[Text]:
    """JS 裡所有字串，包含 ${} 裡面的。"""
    out: list[Text] = []

    def code(i: int, stop: str) -> int:
        depth = 0
        while i < len(js):
            c = js[i]
            if c in "\"'":
                j = i + 1
                while js[j] != c:
                    j += 2 if js[j] == "\\" else 1
                out.append(Text(i, j + 1, c, [js[i + 1:j]]))
                i = j + 1
            elif c == "`":
                i = template(i)
            elif js.startswith("//", i):
                i = js.find("\n", i) if "\n" in js[i:] else len(js)
            elif js.startswith("/*", i):
                i = js.index("*/", i) + 2
            elif c == "/" and regex_here(js, i):
                j, cls = i + 1, False
                while js[j] != "/" or cls:
                    cls = js[j] == "[" or cls and js[j] != "]"
                    j += 2 if js[j] == "\\" else 1
                i = j + 1
            else:
                if c == "{":
                    depth += 1
                elif c == "}":
                    if not depth and stop:
                        return i
                    depth -= 1
                i += 1
        if stop:
            raise SystemExit("樣板字串沒有結尾")
        return i

    def template(i: int) -> int:
        t = Text(i, 0, "`", [])
        out.append(t)
        j = s = i + 1
        while js[j] != "`":
            if js[j] == "\\":
                j += 2
            elif js.startswith("${", j):
                t.parts.append(js[s:j])
                e = code(j + 2, "}")
                t.exprs.append((j + 2, e))
                j = s = e + 1
            else:
                j += 1
        t.parts.append(js[s:j])
        t.end = j + 1
        return j + 1

    code(0, "")
    return out


def html_texts(html: str) -> list[tuple[int, int, str]]:
    """HTML 裡（不含 script、style、註解）有中文的文字與屬性：[(開始, 結束, 內容)]"""
    h = html
    for pat in (r"<!--.*?-->", r"<style.*?</style>", r"<script\b(?![^>]*ld\+json).*?</script>"):
        h = re.sub(pat, lambda m: " " * len(m[0]), h, flags=re.S)
    out = [(m.start(1), m.end(1), m[1]) for m in re.finditer(rf'\s(?:{ATTRS})="([^"]*)"', h) if CJK.search(m[1])]
    for m in re.finditer(r">([^<]+)<", h):
        if CJK.search(m[1]):
            a = m.start(1) + len(m[1]) - len(m[1].lstrip())
            out.append((a, a + len(m[1].strip()), m[1].strip()))
    return sorted(out)


def scripts(html: str) -> list[tuple[int, int]]:
    return [(m.start(1), m.end(1)) for m in re.finditer(r"<script(?: id=\"[^\"]+\")?>(.*?)</script>", html, re.S)]


def collect(html: str) -> list[str]:
    """一頁裡所有要翻的句子，照出現順序，不重複。"""
    keys = [t for _, _, t in html_texts(html)]
    for a, b in scripts(html):
        keys += [t.key for t in strings(html[a:b]) if CJK.search("".join(t.parts))]
    return list(dict.fromkeys(keys))


class Table:
    """中文句子 → 英文。同一句在某一頁要不同說法時，鍵寫成「頁面.html|句子」。"""

    def __init__(self) -> None:
        self.en = json.loads(TABLE.read_text(encoding="utf-8"))
        names = json.loads(NAMES.read_text(encoding="utf-8"))
        # 這些字同時是資料的鍵：程式裡的保持中文，畫面上由 site/en.js 換
        self.data = set(self.en["code"]) | {k for part in names.values() for k in part}
        self.words = {k: v for part in ("word", "county") for k, v in names[part].items()}
        self.missing: dict[str, list[str]] = {}

    def get(self, key: str, page: str, js: bool = False) -> str | None:
        v = self.en.get(f"{page}|{key}")
        if v is None and js and key in self.data:
            return None
        v = self.en.get(key, None if js else self.words.get(key)) if v is None else v
        if v is None:
            self.missing.setdefault(key, []).append(page)
        return v


def translate_js(js: str, table: Table, page: str) -> str:
    out, at = [], 0
    for t in sorted(strings(js), key=lambda t: t.start):
        if t.start < at:  # 在前一個樣板字串的 ${} 裡，下面會遞迴處理
            continue
        exprs = [translate_js(js[a:b], table, page) for a, b in t.exprs]
        en = table.get(t.key, page, js=True) if CJK.search("".join(t.parts)) else None
        if en is None:
            body = "".join(p + ("${" + exprs[i] + "}" if i < len(exprs) else "") for i, p in enumerate(t.parts))
        else:
            en = re.sub(rf"(?<!\\\\){re.escape(t.quote)}", lambda m: "\\" + m[0], en)
            body = re.sub(r"\{(\d+)\}", lambda m: "${" + exprs[int(m[1])] + "}", en) if exprs else en
        out += [js[at:t.start], t.quote, body, t.quote]
        at = t.end
    return "".join(out) + js[at:]


def translate(html: str, table: Table, page: str) -> str:
    """整頁換成英文，再把資料檔與程式的相對路徑往上一層（英文版放在 en/）。"""
    spans = [(a, b, table.get(t, page) or t) for a, b, t in html_texts(html)]
    spans += [(a, b, translate_js(html[a:b], table, page)) for a, b in scripts(html)]
    for a, b, new in sorted(spans, reverse=True):
        html = html[:a] + new + html[b:]
    if html.count('<html lang="zh-Hant">') != 1:
        raise SystemExit(f"{page} 沒有 <html lang=\"zh-Hant\">")
    return html.replace('<html lang="zh-Hant">', '<html lang="en">')


if __name__ == "__main__":
    table = Table()
    for f in sorted((ROOT / "site").glob("*.html")):
        if f.name != "template.html":
            translate(f.read_text(encoding="utf-8"), table, f.name)
    for n in ("theme.js", "export.js", "search.js"):
        translate_js((ROOT / "site" / n).read_text(encoding="utf-8"), table, n)
    print("還沒翻", len(table.missing), "句", *(f"{v[0]}｜{k}" for k, v in table.missing.items()), sep="\n")
