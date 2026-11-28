"""Split the full vbpl.vn text (<p class="prov-*">) into Chương (Chapter), Mục (Section), Điều (Article), Khoản (Clause) and Điểm (Point).
- Before the first Điều: the preamble. After the last prov-* paragraph: signature and recipients (stored in trailer, not in a Điều).
- The class prov-* is the main signal; regex on the text catches wrongly assigned classes.
- Paragraphs inside double quotes “...” (quoted text in amendments) are always content and do not create new Điều or Khoản.
- The id of a <p> is NOT unique -> stored for reference only.
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field
from bs4 import BeautifulSoup, Tag
from .textnorm import clean_text, one_line

PROV_PREFIX = "prov-"
_F = re.S | re.I
ARTICLE_RE = re.compile(r"^Điều\s+(\d+[a-zđ]?)\s*[.:]\s*(.*)$", _F)
ARTICLE_LOOSE_RE = re.compile(r"^Điều\s+(\d+[a-zđ]?)\b[\s.:]*(.*)$", _F)
CLAUSE_RE = re.compile(r"^(\d+[a-zđ]?)\.(?:\s+(.*))?$", re.S)
ITEM_RE = re.compile(r"^([a-zđ]\d*)\)(?:\s*(.*))?$", re.S)
PART_RE = re.compile(r"^Phần\s+(thứ\s+\S+|[IVXLCDM]+|\d+)\b\.?\s*(.*)$", _F)
CHAPTER_RE = re.compile(r"^Chương\s+([IVXLCDM]+|\d+)\b\.?\s*(.*)$", _F)
SECTION_RE = re.compile(r"^Mục\s+(\d+|[IVXLCDM]+)\b\.?\s*(.*)$", _F)
REPEALED_RE = re.compile(r"\(\s*(?:đã\s+)?(?:được\s+|bị\s+)?(?:bãi\s+bỏ|hết\s+hiệu\s+lực)\s*\)", re.I)
LEFT_QUOTE, RIGHT_QUOTE = "“", "”"
QUOTE_OPENERS = (LEFT_QUOTE, '"', "‘", "'", "„")
ITEM_LETTERS = "abcdđeghiklmnopqrstuvxy"

@dataclass
class Block:
    kind: str            # "p" | "table"
    cls: str | None
    prov_id: str | None
    text: str            # already clean_text; table: one line per row, cells joined by " | "

@dataclass
class Item:
    so: str
    text: str
    prov_id: str | None = None

@dataclass
class Clause:
    so: str
    prov_id: str | None
    lines: list[str] = field(default_factory=list)   # the first line is "1. ..."
    items: list[Item] = field(default_factory=list)
    @property
    def text(self) -> str: return "\n".join(self.lines)

@dataclass
class Article:
    dieu_so: str
    heading: str          # exact heading line, e.g. "Điều 8. Điều kiện kết hôn"
    tieu_de: str
    prov_id: str | None
    thu_tu: int
    phan: str | None = None
    chuong: str | None = None
    muc: str | None = None
    intro: list[str] = field(default_factory=list)
    clauses: list[Clause] = field(default_factory=list)
    lan_xuat_hien: int = 1
    co_bang: bool = False
    bi_bai_bo_trong_van_ban: bool = False
    @property
    def body_lines(self) -> list[str]:
        return [*self.intro, *(l for c in self.clauses for l in c.lines)]
    @property
    def text(self) -> str: return "\n".join([self.heading, *self.body_lines])

@dataclass
class ParsedDocument:
    preamble: list[str]
    articles: list[Article]
    warnings: list[str]
    trailer: list[str] = field(default_factory=list)

class _Heading:
    def __init__(self, label: str, title: str) -> None: self.label, self.title = label, title
    def append(self, more: str) -> None: self.title = f"{self.title} {one_line(more)}".strip()
    def render(self) -> str: return f"{self.label}. {self.title}" if self.title else self.label

def _is_prov(c) -> bool: return bool(c) and c.startswith(PROV_PREFIX)

def _prov_class(el: Tag) -> str | None:
    return next((c for c in (el.get("class") or []) if c.startswith(PROV_PREFIX)), None)

def _element_text(el: Tag) -> str:
    for br in el.find_all("br"):
        br.replace_with("\n")
    return clean_text(el.get_text())

def _table_text(table: Tag) -> str:
    lines = []
    for tr in table.find_all("tr"):
        cells = [one_line(_element_text(td)) for td in tr.find_all(["td", "th"], recursive=False)]
        cells = [c for c in cells if c]
        if cells: lines.append(" | ".join(cells))
    return "\n".join(lines)

def extract_blocks(content_html: str) -> tuple[list[Block], int]:
    """(blocks in document order, number of prov-* elements that contain text in the HTML)."""
    soup = BeautifulSoup(content_html, "lxml")
    prov_total = sum(1 for el in soup.find_all(class_=_is_prov) if el.get_text(strip=True))
    blocks: list[Block] = []
    opaque: set[int] = set()
    for el in soup.find_all(["p", "table"]):
        outer = el.find_parents("table")
        if el.name == "table":
            if outer: continue                                   # nested table: already merged into the outer table
            if el.find(class_=_is_prov) is not None: continue    # table containing prov-*: each <p> inside is handled separately
            opaque.add(id(el))
            text = _table_text(el)
            if text: blocks.append(Block("table", None, None, text))
            continue
        if outer and id(outer[-1]) in opaque: continue
        text = _element_text(el)
        if text: blocks.append(Block("p", _prov_class(el), el.get("id"), text))
    return blocks, prov_total

def _num(so: str) -> int:
    m = re.match(r"\d+", so); return int(m.group()) if m else -1

def _is_next_clause(a: Article, so: str) -> bool:
    return _num(so) == (1 if not a.clauses else _num(a.clauses[-1].so) + 1)

def _is_next_item(last: str | None, letter: str) -> bool:
    if letter not in ITEM_LETTERS: return False
    if last is None: return letter == "a"
    i = ITEM_LETTERS.find(last)
    return 0 <= i < len(ITEM_LETTERS) - 1 and ITEM_LETTERS[i + 1] == letter

def _classify(cls, text, quoted, cur, prev_kind, last_item) -> tuple[str, str | None]:
    if quoted: return "content", None
    first = text.split("\n", 1)[0]
    if cls == "prov-part" or (PART_RE.match(text) and (cls in ("prov-chapter", "prov-section") or first.isupper())):
        return "part", None
    if cls == "prov-chapter": return ("chapter", None) if CHAPTER_RE.match(text) else ("heading_cont", None)
    if cls == "prov-section": return ("section", None) if SECTION_RE.match(text) else ("heading_cont", None)
    m = CHAPTER_RE.match(text)
    if m and cls in (None, "prov-content") and (not m.group(2) or m.group(2).isupper()):
        return "chapter", f"đoạn class={cls} '{text[:30]}' được nhận là Chương"
    m = SECTION_RE.match(text)
    if m and cls in (None, "prov-content") and (not m.group(2) or m.group(2).isupper()):
        return "section", f"đoạn class={cls} '{text[:30]}' được nhận là Mục"
    if ARTICLE_RE.match(text):
        return "article", None if cls == "prov-article" else f"đoạn class={cls} '{text[:30]}' được nhận là Điều"
    if cls == "prov-article":
        if ARTICLE_LOOSE_RE.match(text): return "article", None
        if prev_kind == "article": return "article_title_cont", None
        return "content", f"prov-article không có dạng 'Điều N' '{text[:30]}', coi là nội dung"
    m = CLAUSE_RE.match(text)
    if m:
        if cls == "prov-clause": return "clause", None
        if cur is not None and _is_next_clause(cur, m.group(1)):
            return "clause", f"đoạn class={cls} '{text[:30]}' được nhận là Khoản"
    m = ITEM_RE.match(text)
    if m:
        if cls == "prov-item": return "item", None
        if cur is not None and _is_next_item(last_item, m.group(1)):
            return "item", f"đoạn class={cls} '{text[:30]}' được nhận là Điểm"
    if cls in ("prov-clause", "prov-item"):
        return "content", f"{cls} không đánh số '{text[:30]}', coi là nội dung"
    return "content", None

def build_document(blocks: list[Block]) -> ParsedDocument:
    warnings: list[str] = []
    prov_idx = [i for i, b in enumerate(blocks) if b.cls]
    if not prov_idx:
        return ParsedDocument([b.text for b in blocks], [], ["Không có đoạn prov-* nào: vbpl.vn chưa tách cấu trúc văn bản này"])
    last_prov = prov_idx[-1]
    preamble: list[str] = []
    articles: list[Article] = []
    headings: dict[str, _Heading | None] = {"part": None, "chapter": None, "section": None}
    cur: Article | None = None
    prev_kind: str | None = None
    last_item: str | None = None
    quote_depth = 0
    seen: dict[str, int] = {}

    def append_body(t: str) -> None:
        if cur is None: preamble.append(t)
        elif cur.clauses: cur.clauses[-1].lines.append(t)
        else: cur.intro.append(t)

    def render(key: str) -> str | None:
        h = headings[key]; return h.render() if h else None

    for i, b in enumerate(blocks[:last_prov + 1]):
        text = b.text
        if b.kind == "table":
            if cur is not None: cur.co_bang = True
            append_body(text); prev_kind = "body"; continue
        quoted = quote_depth > 0 or text.startswith(QUOTE_OPENERS)
        quote_depth = max(0, quote_depth + text.count(LEFT_QUOTE) - text.count(RIGHT_QUOTE))
        kind, warn = _classify(b.cls, text, quoted, cur, prev_kind, last_item)
        if warn: warnings.append(f"khối {i}: {warn}")

        if kind in ("part", "chapter", "section"):
            m = {"part": PART_RE, "chapter": CHAPTER_RE, "section": SECTION_RE}[kind].match(text)
            headings[kind] = (_Heading(one_line(text[:m.start(2)]).rstrip(" ."), one_line(m.group(2)))
                              if m else _Heading(one_line(text), ""))
            if kind == "part": headings["chapter"] = headings["section"] = None
            elif kind == "chapter": headings["section"] = None
            prev_kind = kind
        elif kind == "heading_cont":
            target = headings.get(prev_kind) if prev_kind in headings else None
            if target is None:
                warnings.append(f"khối {i}: đoạn tiêu đề lạc chỗ '{text[:30]}', coi là nội dung")
                append_body(text); prev_kind = "body"
            else:
                target.append(text)
        elif kind == "article":
            m = ARTICLE_RE.match(text) or ARTICLE_LOOSE_RE.match(text)
            so = m.group(1).lower()
            seen[so] = seen.get(so, 0) + 1
            if seen[so] > 1: warnings.append(f"khối {i}: Điều {so} xuất hiện lần thứ {seen[so]}")
            cur = Article(dieu_so=so, heading=one_line(text), tieu_de=one_line(m.group(2)), prov_id=b.prov_id,
                          thu_tu=len(articles) + 1, phan=render("part"), chuong=render("chapter"), muc=render("section"),
                          lan_xuat_hien=seen[so], bi_bai_bo_trong_van_ban=bool(REPEALED_RE.search(text)))
            articles.append(cur); prev_kind = "article"; last_item = None
        elif kind == "article_title_cont":
            cur.heading = f"{cur.heading} {one_line(text)}"
            cur.tieu_de = f"{cur.tieu_de} {one_line(text)}".strip()
            if REPEALED_RE.search(text): cur.bi_bai_bo_trong_van_ban = True
        elif kind == "clause":
            if cur is None:
                warnings.append(f"khối {i}: Khoản trước Điều đầu tiên"); preamble.append(text)
            else:
                cur.clauses.append(Clause(so=CLAUSE_RE.match(text).group(1).lower(), prov_id=b.prov_id, lines=[text]))
            prev_kind = "body"; last_item = None
        elif kind == "item":
            letter = ITEM_RE.match(text).group(1)
            if cur is not None and cur.clauses:
                cur.clauses[-1].items.append(Item(letter, text, b.prov_id))
            append_body(text); prev_kind = "body"; last_item = letter
        else:
            if cur is not None and not cur.body_lines and REPEALED_RE.search(text):
                cur.bi_bai_bo_trong_van_ban = True
            append_body(text); prev_kind = "body"

    prev = 0
    for a in articles:
        n = _num(a.dieu_so)
        if n not in (prev, prev + 1): warnings.append(f"Số Điều nhảy từ {prev} sang {a.dieu_so}")
        prev = n
        for j, c in enumerate(a.clauses, start=1):
            if _num(c.so) != j:
                warnings.append(f"Điều {a.dieu_so}: Khoản thứ {j} lại đánh số {c.so}"); break
    return ParsedDocument(preamble, articles, warnings, [b.text for b in blocks[last_prov + 1:]])

def parse_provisions(content_html: str) -> ParsedDocument:
    blocks, prov_total = extract_blocks(content_html)
    doc = build_document(blocks)
    read = sum(1 for b in blocks if b.cls)
    if read != prov_total:
        doc.warnings.append(f"HTML có {prov_total} phần tử prov-* có chữ nhưng chỉ đọc được {read} đoạn <p>")
    return doc
