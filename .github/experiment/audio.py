"""Temporary (CIPW-64): how the parser sees one page of a result: python audio.py <result.json> <page>"""

import sys
from pathlib import Path

ROOT = Path("/workspace") if Path("/workspace/src").exists() else Path.cwd()
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from src.extraction import parser as P  # noqa: E402
from src.extraction.layout import group_lines, straighten  # noqa: E402
from src.extraction.numbers import detect_columns  # noqa: E402
from src.line_items import load_dictionary  # noqa: E402
from src.result import Result  # noqa: E402

result = Result.model_validate_json(Path(sys.argv[1]).read_text(encoding="utf-8"))
page = int(sys.argv[2])
log = P.ParseLog()
P.parse_statements(result.page_words, result.pages, log=log)
for p, key, label, score in log.matched:
    if p == page:
        print("matched", key, score, label[:50])
for p, label, keys in log.ambiguous:
    if p == page:
        print("ambiguous", label[:50], keys)
for p, code, label, row in log.unmatched:
    if p == page:
        print("unmatched", repr(code), repr(row), label[:50])

pw = next(w for w in result.page_words if w.page == page)
lines = group_lines(straighten(pw))
columns = detect_columns(lines, "liabilities")
print("columns", [(c.name, round(c.x0), round(c.x1)) for c in columns])
print("header end", round(P._header_end(lines, columns)))
candidates = load_dictionary().for_statement("balance_sheet", "liabilities")
parsed = [P.split_line(line, columns, page, "liabilities") for line in lines]
offsets = P.row_offsets(parsed, candidates)
for line, p, off in zip(lines, parsed, offsets, strict=True):
    top = P.identify(p, candidates, None, off)[:2]
    print(round(line.cy), repr(p.code), repr(p.row), off, repr(p.label[:40]),
          {k: [t.text for t in v] for k, v in p.values.items()},
          [(m.key, round(m.score), round(m.label_score), m.row_score) for m in top])  # fmt: skip
    if "závazky" in p.label.lower() and "rátkodob" in p.label:
        print("   words", [(w.text, round(w.bbox.x0), round(w.bbox.x1), round(w.bbox.y0), round(w.bbox.y1))
                           for w in line.words])  # fmt: skip
