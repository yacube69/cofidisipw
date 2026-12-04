"""The company of a statement read from its own pages, without the IČO of the file name (CIPW-73).

The layouts come from real statements: the header of the official form with the IČO below its label and the name
below "Obchodní firma nebo jiný název účetní jednotky" (a scan of an annual report, 2025), the IČO in the groups of
the form, the name of the company at the head of each page of an audited statement.
"""

from src.extraction.identity import company_identity, document_icos, find_ico, find_name, has_legal_form
from src.extraction.parser import _narrow, identify
from src.extraction.types import PageWords, Word
from src.line_items import load_dictionary


def _page(lines: list[list[tuple]], page: int = 1, source: str = "ocr") -> PageWords:
    """A page from lines of (text, x0) or (text, x0, conf); each line 14 pt below the one before."""
    words = []
    for i, line in enumerate(lines):
        y = 40 + 14 * i
        for item in line:
            text, x0 = item[0], item[1]
            conf = (item[2] if len(item) > 2 else 92.0) if source == "ocr" else None
            words.append(Word(text=text, x0=x0, y0=y, x1=x0 + 4.6 * len(text), y1=y + 8, conf=conf))
    return PageWords(file="x.pdf", page=page, source=source, width=595, height=842, words=words)


# the header of the form as OCR read a scanned annual report: the IČO below "IČ" in pairs, the name in the right
# column with two words of noise read at confidence 11 and 0
FORM_HEADER = [
    [("Zpracováno", 63), ("v", 102), ("souladu", 108)],
    [("VÝKAZ", 205), ("ZISKU", 250), ("A", 290), ("ZTRÁTY", 302),
     ("Šgzgífym", 434, 50), ("firma", 467), ("nebo", 484), ("jiný", 501), ("název", 514), ("účetní", 534)],
    [("ke", 236), ("dni", 250), ("31.12.2025", 269)],
    [("Nobilis", 435, 91), ("ě", 452, 11), ("Tilia", 466, 90), ("vpsny", 472, 0), ("s.r.o", 486, 91)],
    [("(v", 238), ("celých", 248), ("tisících", 275), ("Kč)", 305)],
    [("Sídlo,", 434), ("bydliště", 454), ("nebo", 480), ("místo", 497), ("podnikání", 516)],
    [("IC", 274), ("účetní", 434), ("jednotky", 454)],
    [("Vlčí", 432), ("hora", 452), ("147", 472)],
    [("25", 255), ("49", 267), ("70", 279), ("06", 292), ("Krásná", 435), ("Lípa", 465)],
    [("40", 434), ("747", 446)],
    [("Označení", 67), ("TEXT", 245), ("Číslo", 410), ("Skutečnost", 443)],
    [("I.", 70), ("Tržby", 100), ("z", 130), ("prodeje", 140), ("01", 410), ("14", 440), ("453", 452), ("192", 470)],
]  # fmt: skip


def test_the_header_of_the_form_gives_name_and_ico():
    assert company_identity([_page(FORM_HEADER)]) == ("Nobilis Tilia s.r.o", "25497006")


def test_the_ico_in_pairs_counts_also_when_ocr_lost_its_label():
    """On the balance sheet of the same report OCR read the label "IČ" as "j"."""
    lines = [line if line[0][0] != "IC" else [("j", 278)] + line[1:] for line in FORM_HEADER]
    assert find_ico([_page(lines)]) == "25497006"


def test_an_ico_below_its_label_next_to_year_and_month():
    lines = [
        [("ROZVAHA", 268)],
        [("Rok", 224), ("Měsíc", 267), ("IČ", 322), ("Česká", 398), ("Skalice", 425)],
        [("552", 398), ("03", 414)],
        [("2023", 222), ("12", 274), ("46504931", 307)],
        [("označ.", 68), ("AKTIVA", 164)],
    ]
    assert find_ico([_page(lines, source="text_layer")]) == "46504931"


def test_an_ico_in_groups_after_its_label():
    lines = [[("ROZVAHA", 103), ("Power", 458), ("Reality", 484), ("s.r.o.", 512)],
             [("plném", 109), ("rozsahu", 134), ("1Ččo", 472), ("084", 491), ("97", 506), ("222", 517)],
             [("Brutto", 335), ("Korekce", 386)]]  # fmt: skip
    assert company_identity([_page(lines)]) == ("Power Reality s.r.o", "08497222")


def test_no_ico_from_a_date_an_amount_or_a_wrong_check_digit():
    lines = [
        [("ROZVAHA", 33)],
        [("Sestaveno", 33), ("31122025", 90)],  # a date written without dots
        [("Kontakt", 33), ("25497007", 90)],  # 8 digits, wrong check digit, no label
        [("Označení", 38), ("AKTIVA", 169)],
        [("AKTIVA", 96), ("CELKEM", 122), ("001", 304), ("25", 340), ("49", 352), ("70", 364), ("06", 376)],
    ]
    assert find_ico([_page(lines)]) is None


def test_after_a_label_a_wrong_check_digit_still_counts_so_the_company_stage_can_warn():
    lines = [[("Identifikační", 73), ("číslo:", 108), ("25151516", 125)], [("Označení", 38)]]
    assert find_ico([_page(lines)]) == "25151516"


def test_a_valid_ico_wins_over_a_misread_one_after_its_label():
    first = _page([[("Identifikační", 73), ("číslo:", 108), ("25151516", 125)], [("Označení", 38)]], page=20)
    second = _page([[("ROZVAHA", 268)], [("IČ", 300)], [("26161516", 290)], [("Označení", 38)]], page=21)
    assert find_ico([first, second]) == "26161516"


def test_the_name_with_its_legal_form_on_the_next_line():
    lines = [
        [("Obchodní", 435), ("firma", 462), ("nebo", 478), ("jiný", 493), ("název", 504), ("účetní", 521)],
        [("ROZVAH", 219), ("A", 266), ("Workswell", 435, 89)],
        [("s.r.o.", 466, 60)],
        [("Sídlo", 435), ("nebo", 449), ("bydliště", 464)],
    ]
    assert find_name([_page(lines)]) == "Workswell s.r.o"


def test_an_address_below_the_label_is_not_the_name_but_the_head_of_the_next_page_is():
    """An audited statement: below "Obchodní firma a sídlo" OCR read the dotted lines and the country only."""
    first = _page([
        [("Obchodní", 390), ("firma", 428), ("a", 449), ("sídlo", 456)],
        [("„Mationí", 388, 9), ("1879", 419, 74), ("A", 439, 11), ("ieeeeeereeen", 463, 0)],
        [("„Česká", 388, 89), ("republika,", 415, 9)],
        [("Oenač.", 57, 18), ("AKTIVA", 196)],
    ], page=21)  # fmt: skip
    second = _page([[("Mattoni", 58, 85), ("1873", 98, 93), ("a.s.", 124, 91)], [("Rozvaha", 57)]], page=22)
    assert find_name([first]) is None
    assert find_name([first, second]) == "Mattoni 1873 a.s"


def test_the_name_at_the_head_of_the_page_before_the_date():
    lines = [[("Siemens,", 261), ("s.r.o.", 292), ("k", 309), ("30.9.2025", 315)], [("ROZVAHA", 55)]]
    assert find_name([_page(lines, source="text_layer")]) == "Siemens, s.r.o"


def test_a_label_with_a_colon_comes_first():
    lines = [[("Firma:", 69), ("Draslovka", 89), ("Holding", 119), ("a.s.", 143)],
             [("Siemens,", 261), ("s.r.o.", 292)]]  # fmt: skip
    assert find_name([_page(lines)]) == "Draslovka Holding a.s"


def test_noise_and_labels_are_no_name():
    lines = [
        [("Název", 330), ("a", 367), ("sídlo", 377), ("účetní", 406), ("jednotky", 442)],
        [("Šár'o'", 392, 50), ("Příbram", 430)],
        [("Sídl(o", 376, 52), ("jednotky", 455)],
        [("Označení", 38)],
    ]
    assert find_name([_page(lines)]) is None


def test_accruals_of_d_are_not_taken_into_receivables_by_a_tie():
    """"D.I." read for "D." on a form numbered 4 rows lower (074 for 078): both lines named "Časové rozlišení aktiv"
    tie, and the letter of the code decides (the scanned annual report of 2025)."""
    assets = load_dictionary().for_statement("balance_sheet", "assets")
    from src.extraction.parser import ParsedLine

    line = ParsedLine(page=14, kind="assets", code="D.I.", label="Časové rozlišení aktiv (ř. 75 až 77)", row="074")
    matches = identify(line, assets, row_offset=-4)
    ties = [m for m in matches if m.score >= matches[0].score - 2]
    assert {m.key for m in ties} >= {"accruals_assets", "accruals_in_receivables"}
    codes = {d.key: d.code for d in assets}
    assert [m.key for m in _narrow(ties, line, codes)] == ["accruals_assets"]
    c_line = ParsedLine(page=14, kind="assets", code="C.II.3.", label="Časové rozlišení aktiv", row="068")
    assert [m.key for m in _narrow(ties, c_line, codes)] == ["accruals_in_receivables"]
    no_code = ParsedLine(page=14, kind="assets", code="", label="Časové rozlišení aktiv", row="074")
    assert len(_narrow(ties, no_code, codes)) == len(ties)


def test_the_icos_after_their_label_anywhere_in_the_pdf_the_most_frequent_first():
    """CIPW-75: an annual report prints the IČOs of its parent, subsidiaries and auditor too."""
    texts = [
        "Výroční zpráva 2025",
        "Auditor: Deloitte Audit s.r.o., IČO: 49620592. DIČ: CZ26161516",
        "Obchodní firma: Mondi Štětí a.s., IČ 261 61 516; identifikační číslo 26161516",
        "Company ID No. 24729035, tel. 26161517, IČO 26161517 (wrong check digit), datum 31122025",
    ]
    assert document_icos(texts) == [("26161516", 3), ("49620592", 2), ("24729035", 4)]
    assert document_icos(texts, limit=1) == [("26161516", 3)]


def test_a_company_has_a_legal_form_a_person_or_a_ministry_none():
    assert has_legal_form("ČEZ, a. s.") and has_legal_form("Česká pošta, s.p.") and has_legal_form("Siemens, s.r.o.")
    assert not has_legal_form("Irena Tománková") and not has_legal_form("Ministerstvo financí")
    assert not has_legal_form(None)
