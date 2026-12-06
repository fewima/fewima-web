"""Download / print a finalised work request as PDF, DOCX, XLSX or PNG, plus spreadsheet helper for statistics."""
import io
import textwrap
from xml.sax.saxutils import escape

from django.http import HttpResponse

CONTENT_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "png": "image/png",
}


def _fmt(ts):
    return (ts or "").replace("T", " ")


def _data(req):
    """Plain-text tables shared by every format."""
    o = req.get("origin", {})
    summary = [("Reference", req["ref"]), ("Title", req["title"]), ("Type", req["type"]),
               ("Status", req["status"]), ("Priority", req["priority"]), ("Needed by", req.get("due_date") or "-"),
               ("Raised by", req["created_by_name"]), ("Originating unit", o.get("unit_name", "")),
               ("Raised on", _fmt(req["created_at"])), ("Completed on", _fmt(req.get("completed_at")) or "-")]
    route = [["#", "Unit", "Department", "Role", "Status", "Handled by", "Received", "Done", "Note"]]
    for i, s in enumerate(req["route"], 1):
        route.append([str(i), s["unit_name"], s["dept"], s["kind"].title(), s["status"].title(),
                      s.get("assignee_name") or "-", _fmt(s.get("activated_at")) or "-", _fmt(s.get("done_at")) or "-",
                      s.get("note", "")])
    history = [["When", "By", "Action", "Detail"]] + [[_fmt(h["at"]), h["by_name"], h["action"].title(), h.get("detail", "")]
                                                      for h in req["history"]]
    return summary, route, history


def file_response(data, fmt, filename):
    r = HttpResponse(data, content_type=CONTENT_TYPES[fmt])
    r["Content-Disposition"] = f'attachment; filename="{filename}.{fmt}"'
    return r


# ---------------------------------------------------------------- PDF
def make_pdf(req, org):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    summary, route, history = _data(req)
    st = getSampleStyleSheet()
    small = st["BodyText"].clone("small", fontSize=7.5, leading=9)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=16 * mm, bottomMargin=16 * mm,
                            title=req["ref"])
    P = lambda t, s=st["BodyText"]: Paragraph(escape(str(t)).replace("\n", "<br/>"), s)
    grid = TableStyle([("GRID", (0, 0), (-1, -1), .4, colors.HexColor("#c9d2dc")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                       ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f2a43")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white)])
    story = [P(org.upper(), st["Heading4"]), P(f"{req['type']}: {req['title']}", st["Title"]), Spacer(1, 4)]
    t = Table([[P(k, small), P(v, small)] for k, v in summary], colWidths=[38 * mm, 138 * mm])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), .4, colors.HexColor("#c9d2dc")),
                           ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#eef2f6"))]))
    story += [t, Spacer(1, 8), P("Description", st["Heading3"]), P(req["description"]), Spacer(1, 8), P("Approval route", st["Heading3"])]
    rt = Table([[P(c, small) for c in row] for row in route], repeatRows=1,
               colWidths=[7 * mm, 36 * mm, 18 * mm, 16 * mm, 16 * mm, 24 * mm, 20 * mm, 20 * mm, 19 * mm])
    rt.setStyle(grid)
    story += [rt, Spacer(1, 8), P("Activity log", st["Heading3"])]
    ht = Table([[P(c, small) for c in row] for row in history], repeatRows=1, colWidths=[30 * mm, 34 * mm, 24 * mm, 88 * mm])
    ht.setStyle(grid)
    story.append(ht)
    doc.build(story)
    return buf.getvalue()


# ---------------------------------------------------------------- DOCX
def make_docx(req, org):
    from docx import Document

    summary, route, history = _data(req)
    d = Document()
    d.add_paragraph(org.upper())
    d.add_heading(f"{req['type']}: {req['title']}", 1)
    t = d.add_table(rows=0, cols=2)
    t.style = "Table Grid"
    for k, v in summary:
        cells = t.add_row().cells
        cells[0].text, cells[1].text = k, str(v)
    d.add_heading("Description", 2)
    d.add_paragraph(req["description"])
    for title, rows in (("Approval route", route), ("Activity log", history)):
        d.add_heading(title, 2)
        tb = d.add_table(rows=0, cols=len(rows[0]))
        tb.style = "Table Grid"
        for n, row in enumerate(rows):
            cells = tb.add_row().cells
            for c, val in zip(cells, row):
                c.text = str(val)
                if n == 0:
                    for run in c.paragraphs[0].runs:
                        run.bold = True
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------- XLSX
def _safe(v):
    return v


def _style_sheet(ws):
    from openpyxl.styles import Font
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for row in ws.iter_rows():
        for cell in row:
            if isinstance(cell.value, str) and cell.value[:1] in "=+-@":
                cell.data_type = "s"                      # user text must never become a formula
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = min(60, max(len(str(c.value or "")) for c in col) + 2)


def make_xlsx(req, org):
    from openpyxl import Workbook
    summary, route, history = _data(req)
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws.append(["Field", "Value"])
    for k, v in summary + [("Description", req["description"])]:
        ws.append([k, str(v)])
    _style_sheet(ws)
    for title, rows in (("Route", route), ("History", history)):
        s = wb.create_sheet(title)
        for r in rows:
            s.append(r)
        _style_sheet(s)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def xlsx_response(filename, headers, rows, title="Report"):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = title[:30]
    ws.append(headers)
    for r in rows:
        ws.append(r)
    _style_sheet(ws)
    resp = HttpResponse(content_type=CONTENT_TYPES["xlsx"])
    resp["Content-Disposition"] = f'attachment; filename="{filename}"'
    wb.save(resp)
    return resp


# ---------------------------------------------------------------- PNG
def make_png(req, org):
    from PIL import Image, ImageDraw, ImageFont

    def font(size, bold=False):
        for name in (("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"), "Arial.ttf"):
            try:
                return ImageFont.truetype(name, size)
            except Exception:
                continue
        return ImageFont.load_default()

    summary, route, history = _data(req)
    f, fb, fh = font(18), font(18, True), font(30, True)
    lines = [("h", f"{req['type']}: {req['title']}")]
    lines += [("kv", (k, str(v))) for k, v in summary[3:]]
    lines += [("sec", "Description")] + [("t", ln) for p in req["description"].splitlines() or [""] for ln in textwrap.wrap(p, 78) or [""]]
    lines += [("sec", "Approval route")]
    for r in route[1:]:
        lines.append(("t", f"{r[0]}. {r[1]} ({r[2]}) - {r[3]} - {r[4]}" + (f" - {r[5]}" if r[5] != "-" else "")))
        if r[8]:
            lines += [("note", ln) for ln in textwrap.wrap("Note: " + r[8], 74)]
    W, pad, lh = 1100, 48, 30
    H = 150 + len(lines) * lh + 90
    img = Image.new("RGB", (W, H), "white")
    dr = ImageDraw.Draw(img)
    dr.rectangle([0, 0, W, 96], fill="#0f2a43")
    dr.text((pad, 20), org.upper(), fill="#9fc3e4", font=f)
    dr.text((pad, 50), f"{req['ref']}  |  {req['status'].upper()}", fill="white", font=fb)
    y = 120
    for kind, val in lines:
        if kind == "h":
            for ln in textwrap.wrap(val, 48):
                dr.text((pad, y), ln, fill="#0f2a43", font=fh); y += 40
            y += 4
        elif kind == "kv":
            dr.text((pad, y), val[0] + ":", fill="#5d6b7e", font=f)
            dr.text((pad + 230, y), val[1][:60], fill="#14202e", font=f); y += lh
        elif kind == "sec":
            y += 10
            dr.text((pad, y), val.upper(), fill="#0f7a5a", font=fb); y += lh
        elif kind == "note":
            dr.text((pad + 28, y), val, fill="#5d6b7e", font=f); y += lh
        else:
            dr.text((pad, y), val, fill="#14202e", font=f); y += lh
    dr.line([pad, H - 60, W - pad, H - 60], fill="#dfe3e9", width=2)
    dr.text((pad, H - 46), f"Generated by {org} | Completed: {_fmt(req.get('completed_at')) or 'not yet'}", fill="#5d6b7e", font=font(15))
    img = img.crop((0, 0, W, min(H, y + 90)))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


BUILDERS = {"pdf": make_pdf, "docx": make_docx, "xlsx": make_xlsx, "png": make_png}
