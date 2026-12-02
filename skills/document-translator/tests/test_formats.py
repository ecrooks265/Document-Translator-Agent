import os

from docx import Document
from openpyxl import load_workbook
from pptx import Presentation

from conftest import translate_all
from doctr import formats, workfile
from fixtures import HTML, MARKDOWN, SRT, make_docx, make_pdf, make_pptx, make_xlsx, write


def roundtrip(src, out, target="fr", **kw):
    work = formats.extract(str(src))
    work["target_lang"] = target
    translate_all(work)
    notes = formats.rebuild(work, str(out), **kw)
    return work, notes


def test_docx_keeps_formatting_tables_headers(tmp):
    src, out = tmp / "a.docx", tmp / "a.fr.docx"
    make_docx(src)
    work, _ = roundtrip(src, out)
    kinds = {s["kind"] for s in work["segments"]}
    assert {"heading", "list_item", "table_cell", "header_footer"} <= kinds
    para = next(s for s in work["segments"] if "car costs" in s["text"])
    assert para["groups"] == 4 and "⟦0⟧" in para["text"]  # plain, bold, plain, hyperlink; URL protected

    doc = Document(str(out))
    texts = [p.text for p in doc.paragraphs]
    assert "QUARTERLY REPORT" in texts
    p = next(p for p in doc.paragraphs if "CAR COSTS" in p.text)
    assert [r.bold for r in p.runs if r.text.strip()][:2] == [None, True]
    assert any(r.text == "RED" and r.bold for r in p.runs)
    assert "https://example.com" in p.text            # URL restored untouched
    assert "CLICK HERE" in "".join(p._p.itertext())  # hyperlink text translated
    assert doc.tables[0].rows[0].cells[0].text == "REVENUE"
    assert doc.sections[0].header.paragraphs[0].text == "CONFIDENTIAL DRAFT"
    # bibliography is left alone
    assert any(t.startswith("Smith, J. (2020)") for t in texts)


def test_docx_bilingual_and_rtl(tmp):
    src, out = tmp / "a.docx", tmp / "a.ar.docx"
    make_docx(src)
    roundtrip(src, out, target="ar", bilingual=True)
    doc = Document(str(out))
    texts = [p.text for p in doc.paragraphs]
    i = texts.index("Quarterly Report")
    assert texts[i + 1] == "QUARTERLY REPORT"
    xml = doc.element.xml
    assert "<w:bidi/>" in xml and "<w:rtl/>" in xml


def test_pptx(tmp):
    src, out = tmp / "a.pptx", tmp / "a.de.pptx"
    make_pptx(src)
    work, _ = roundtrip(src, out, target="de")
    assert any(s["kind"] == "notes" for s in work["segments"])
    prs = Presentation(str(out))
    slide = prs.slides[0]
    assert slide.shapes.title.text == "PROJECT UPDATE"
    assert "MENTION THE TEAM EFFORT." in slide.notes_slide.notes_text_frame.text
    body = slide.placeholders[1].text_frame.paragraphs[1]
    assert [r.font.bold for r in body.runs] == [None, True]


def test_xlsx_formulas_untouched(tmp):
    src, out = tmp / "a.xlsx", tmp / "a.es.xlsx"
    make_xlsx(src)
    roundtrip(src, out, target="es")
    ws = load_workbook(str(out))["Budget"]
    assert ws["A2"].value == "OFFICE RENT"
    assert ws["B3"].value == "=SUM(B2:B2)"
    assert ws["B2"].value == 1200


def test_markdown_code_and_links_preserved(tmp):
    src = write(tmp / "a.md", MARKDOWN)
    out = tmp / "a.fr.md"
    roundtrip(src, out)
    text = out.read_text(encoding="utf-8")
    assert 'print("do not translate")' in text
    assert "(https://example.com)" in text and "`inline code`" in text
    assert "# GETTING STARTED WITH `doctr`" in text
    assert "| `x`  | THE X VALUE |" in text


def test_markdown_identity_roundtrip(tmp):
    src = write(tmp / "a.md", MARKDOWN)
    work = formats.extract(str(src))
    for s in work["segments"]:
        s["translation"] = s["text"]
    formats.rebuild(work, str(tmp / "same.md"))
    assert (tmp / "same.md").read_text(encoding="utf-8") == MARKDOWN


def test_srt_timing_and_tags(tmp):
    src = write(tmp / "a.srt", SRT)
    out = tmp / "a.es.srt"
    roundtrip(src, out, target="es")
    text = out.read_text(encoding="utf-8")
    assert "00:00:04,000 --> 00:00:06,500\n<i>HOW ARE YOU?</i>" in text


def test_html(tmp):
    src = write(tmp / "a.html", HTML)
    out = tmp / "a.fr.html"
    roundtrip(src, out)
    text = out.read_text(encoding="utf-8")
    assert "WELCOME TO <em>OUR</em> SITE" in text
    assert 'title="EXAMPLE"' in text and 'alt="A PICTURE"' in text
    assert 'content="A SHORT DESCRIPTION"' in text
    assert 'var x = "keep";' in text and 'lang="fr"' in text


def test_pdf_two_columns_and_running_headers(tmp):
    src, out = tmp / "a.pdf", tmp / "a.fr.md"
    make_pdf(src)
    work = formats.extract(str(src))
    texts = [s["text"] for s in work["segments"]]
    assert texts[0] == "A Study of Two Columns"
    assert not any("Journal of Examples" in t for t in texts)
    # column 1 of page 1 comes before column 2 of page 1
    joined = " ".join(texts)
    assert joined.index("Column 1 line 29 of page 1") < joined.index("Column 2 line 0 of page 1")
    assert work["pdf_info"]["two_column_pages"] == 3
    work["target_lang"] = "fr"
    translate_all(work)
    formats.rebuild(work, str(out))
    assert out.read_text(encoding="utf-8").startswith("# A STUDY OF TWO COLUMNS")


def test_pdf_to_pdf_and_docx_render(tmp):
    src = tmp / "a.pdf"
    make_pdf(src)
    work = formats.extract(str(src))
    work["target_lang"] = "ja"
    translate_all(work, lambda t: "日本語のテキスト")
    formats.rebuild(work, str(tmp / "o.pdf"))
    formats.rebuild(work, str(tmp / "o.docx"), bilingual=True)
    assert (tmp / "o.pdf").stat().st_size > 1000
    assert Document(str(tmp / "o.docx")).tables


def test_source_not_overwritten_and_hash(tmp):
    src = tmp / "a.docx"
    make_docx(src)
    work = formats.extract(str(src))
    assert work["source"]["sha256"] == workfile.sha256_file(str(src))


def test_reused_group_puts_formatting_mid_sentence(tmp):
    src, out = tmp / "a.pptx", tmp / "a.de.pptx"
    make_pptx(src)
    work = formats.extract(str(src))
    work["target_lang"] = "de"
    translate_all(work)
    seg = next(s for s in work["segments"] if s["text"].startswith("<g0>Latency"))
    seg["translation"] = "<g0>Die Latenz hat sich um </g0><g1>35 %</g1><g0> verbessert</g0>"
    formats.rebuild(work, str(out))
    para = Presentation(str(out)).slides[0].placeholders[1].text_frame.paragraphs[1]
    assert [(r.text, r.font.bold) for r in para.runs] == [
        ("Die Latenz hat sich um ", None), ("35 %", True), (" verbessert", None)]


def test_docx_reordered_groups(tmp):
    src, out = tmp / "a.docx", tmp / "a.es.docx"
    make_docx(src)
    work = formats.extract(str(src))
    work["target_lang"] = "es"
    translate_all(work)
    seg = next(s for s in work["segments"] if "car costs" in s["text"])
    seg["translation"] = ("<g0>El coche </g0><g1>rojo</g1><g2> cuesta 1.250 dólares. "
                          "Consulte ⟦0⟧.</g2><g3> Haga clic aquí</g3>")
    formats.rebuild(work, str(out))
    p = next(p for p in Document(str(out)).paragraphs if p.text.startswith("El coche"))
    assert [(r.text, r.bold) for r in p.runs][:2] == [("El coche ", None), ("rojo", True)]
