"""Build small sample documents programmatically (no binary fixtures in git)."""
import os


def make_docx(path):
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    doc = Document()
    doc.add_heading("Quarterly Report", level=1)
    p = doc.add_paragraph("The ")
    p.add_run("red").bold = True
    p.add_run(" car costs 1,250 dollars. See https://example.com for details.")
    # hyperlink run
    link = OxmlElement("w:hyperlink")
    link.set(qn("w:anchor"), "top")
    r = OxmlElement("w:r")
    t = OxmlElement("w:t")
    t.text = " Click here"
    r.append(t)
    link.append(r)
    p._p.append(link)
    doc.add_paragraph("First bullet point", style="List Bullet")
    table = doc.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "Revenue"
    table.rows[0].cells[1].text = "42"
    doc.sections[0].header.paragraphs[0].text = "Confidential draft"
    doc.add_heading("References", level=1)
    doc.add_paragraph("Smith, J. (2020). A study of things. Journal of Stuff.")
    doc.save(path)


def make_pptx(path):
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text = "Project Update"
    body = s.placeholders[1].text_frame
    body.text = "We shipped the new search"
    para = body.add_paragraph()
    run = para.add_run()
    run.text = "Latency improved by "
    run2 = para.add_run()
    run2.text = "35%"
    run2.font.bold = True
    s.notes_slide.notes_text_frame.text = "Mention the team effort."
    rows = s.shapes.add_table(2, 2, Inches(1), Inches(4), Inches(4), Inches(1)).table
    rows.cell(0, 0).text = "Metric"
    rows.cell(0, 1).text = "Value"
    prs.save(path)


def make_xlsx(path):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Budget"
    ws["A1"] = "Item"
    ws["B1"] = "Cost"
    ws["A2"] = "Office rent"
    ws["B2"] = 1200
    ws["A3"] = "Total"
    ws["B3"] = "=SUM(B2:B2)"
    wb.save(path)


MARKDOWN = """# Getting started with `doctr`

This is a paragraph with a [link](https://example.com) and `inline code`.

```python
print("do not translate")
```

- First item with **bold**
- Second item

| Name | Description |
|------|-------------|
| `x`  | The x value |
"""

SRT = """1
00:00:01,000 --> 00:00:03,000
Hello there!

2
00:00:04,000 --> 00:00:06,500
<i>How are you?</i>
"""

HTML = """<!DOCTYPE html><html lang="en"><head><title>My Page</title>
<meta name="description" content="A short description"></head>
<body><h1>Welcome to <em>our</em> site</h1>
<p>The <b>red</b> car. <a href="https://x.org" title="Example">Link text</a></p>
<p><img src="a.png" alt="A picture"></p><script>var x = "keep";</script></body></html>
"""


def make_pdf(path):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(path), pagesize=A4)
    w, h = A4
    for page in range(3):
        c.setFont("Helvetica", 8)
        c.drawString(72, h - 30, "Journal of Examples")  # running header
        c.drawString(w / 2, 30, str(page + 1))             # page number
        if page == 0:
            c.setFont("Helvetica-Bold", 18)
            c.drawString(72, h - 80, "A Study of Two Columns")
        c.setFont("Helvetica", 10)
        for col, x0 in ((0, 56), (1, w / 2 + 10)):
            y = h - 120
            for i in range(30):
                c.drawString(x0, y, f"Column {col + 1} line {i} of page {page + 1} text here.")
                y -= 13
        c.showPage()
    c.save()


def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path
