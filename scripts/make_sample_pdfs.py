"""Generate sample leave/sick certificate PDFs (EN + AR) for the document agent.

Reads data/raw/samples/records.json, writes the PDFs to data/raw/samples/pdfs/
and a ground_truth.json next to them.

    python scripts/make_sample_pdfs.py
    python scripts/make_sample_pdfs.py --font /usr/share/fonts/truetype/dejavu/DejaVuSans.ttf
"""

import argparse
import io
import json
import random
from datetime import date, datetime
from pathlib import Path

import arabic_reshaper
from bidi.algorithm import get_display
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RECORDS = ROOT / "data/raw/samples/records.json"
DEFAULT_OUT = ROOT / "data/raw/samples/pdfs"

# One font draws the whole page, so it needs Latin as well as Arabic. Noto Naskh Arabic
# has no Latin letters, dashes or slashes and leaves them out without an error.
DEFAULT_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
DEFAULT_FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
MUST_DRAW = "AZaz09-/:.٠٩" + arabic_reshaper.reshape("شهادة إجازة")

AR_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")

TITLES = {
    ("en", "sick_leave_certificate"): "SICK LEAVE CERTIFICATE",
    ("en", "maternity_leave_certificate"): "MATERNITY LEAVE CERTIFICATE",
    ("ar", "sick_leave_certificate"): "شهادة إجازة مرضية",
    ("ar", "maternity_leave_certificate"): "شهادة إجازة وضع",
}

# (field, en label, ar label)
FIELD_LABELS = [
    ("certificate_no", "Certificate No.", "رقم الشهادة"),
    ("issue_date", "Date of issue", "تاريخ الإصدار"),
    ("patient_name", "Patient name", "اسم المريض"),
    ("employee_id", "Employee ID", "الرقم الوظيفي"),
    ("expected_delivery_date", "Expected delivery date", "التاريخ المتوقع للولادة"),
    ("start_date", "Leave from", "الإجازة من تاريخ"),
    ("end_date", "Leave to", "إلى تاريخ"),
    ("days", "Number of days", "عدد الأيام"),
    ("remarks", "Diagnosis / remarks", "التشخيص / ملاحظات"),
]

DATE_FIELDS = {"issue_date", "start_date", "end_date", "expected_delivery_date"}


def find_font(regular=None, bold=None):
    if not regular:
        regular, bold = DEFAULT_FONT, bold or DEFAULT_FONT_BOLD
    bold = bold or regular
    for path in (regular, bold):
        if not Path(path).exists():
            raise SystemExit(f"{path} not found. Install fonts-dejavu-core or pass --font.")
        glyphs = TTFont("check", path).face.charToGlyph
        missing = [ch for ch in MUST_DRAW if ord(ch) not in glyphs]
        if missing:
            raise SystemExit(f"{path} can't draw: {' '.join(missing)}")
    return regular, bold


def shape(text, lang):
    if lang != "ar":
        return text
    return get_display(arabic_reshaper.reshape(text))


def fmt_value(field, value, doc):
    if value is None:
        return ""
    if field in DATE_FIELDS:
        d = date.fromisoformat(value)
        default_fmt = "%d/%m/%Y" if doc["lang"] == "ar" else "%d %b %Y"
        value = d.strftime(doc.get("date_format", default_fmt))
    value = str(value)
    if doc.get("digits") == "arabic_indic" and field not in ("employee_id", "certificate_no"):
        value = value.translate(AR_DIGITS)
    return value


def build_lines(doc):
    """Label/value pairs in logical order; shape() them before drawing."""
    lang = doc["lang"]
    f = doc["fields"]
    rows = []
    for key, en, ar in FIELD_LABELS:
        if key not in f:
            continue
        rows.append((ar if lang == "ar" else en, fmt_value(key, f[key], doc)))
    return rows


def header_text(doc):
    lang = doc["lang"]
    f = doc["fields"]
    lic = "رقم الترخيص: " if lang == "ar" else "Licence No: "
    return (
        shape(f["facility_name"], lang),
        shape(lic + f["facility_license"], lang),
        shape(TITLES[(lang, doc["doc_type"])], lang),
    )


def footer_text(doc):
    lang = doc["lang"]
    f = doc["fields"]
    if lang == "ar":
        return shape("الطبيب المعالج: " + f["doctor_name"], lang), shape("التوقيع والختم", lang)
    return "Attending physician: " + f["doctor_name"], "Signature & stamp"


def draw_text_pdf(path, doc, font, font_bold):
    w, h = A4
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setTitle(f'{doc["doc_id"]} {doc["doc_type"]}')
    rtl = doc["lang"] == "ar"
    margin = 50

    facility, licence, title = header_text(doc)
    c.setFillColor(colors.HexColor("#1f4e79"))
    c.rect(0, h - 95, w, 95, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(font_bold, 18)
    if rtl:
        c.drawRightString(w - margin, h - 50, facility)
    else:
        c.drawString(margin, h - 50, facility)
    c.setFont(font, 10)
    if rtl:
        c.drawRightString(w - margin, h - 72, licence)
    else:
        c.drawString(margin, h - 72, licence)

    c.setFillColor(colors.black)
    c.setFont(font_bold, 16)
    c.drawCentredString(w / 2, h - 140, title)

    y = h - 190
    label_x = w - margin if rtl else margin
    value_x = w - margin - 180 if rtl else margin + 180
    value_width = w - 2 * margin - 180
    for label, value in build_lines(doc):
        c.setFont(font_bold, 11)
        if rtl:
            c.drawRightString(label_x, y, shape(label, "ar"))
        else:
            c.drawString(label_x, y, label)
        c.setFont(font, 11)
        # wrap before shaping, otherwise RTL lines come out in the wrong order
        parts = simpleSplit(value, font, 11, value_width) or [""]
        for i, part in enumerate(parts):
            if i:
                y -= 16
            if rtl:
                c.drawRightString(value_x, y, shape(part, "ar"))
            else:
                c.drawString(value_x, y, part)
        c.setStrokeColor(colors.HexColor("#cccccc"))
        c.line(margin, y - 8, w - margin, y - 8)
        y -= 32

    doctor, sig = footer_text(doc)
    c.setFont(font, 11)
    y -= 30
    if rtl:
        c.drawRightString(w - margin, y, doctor)
        c.drawString(margin, y, sig)
    else:
        c.drawString(margin, y, doctor)
        c.drawRightString(w - margin, y, sig)
    c.line(w - margin - 160 if not rtl else margin, y - 40, w - margin if not rtl else margin + 160, y - 40)

    # fake stamp
    sx = w - margin - 80 if not rtl else margin + 80
    c.setStrokeColor(colors.HexColor("#2e75b6"))
    c.setLineWidth(2)
    c.circle(sx, y - 100, 40, stroke=1, fill=0)
    c.setFont(font, 7)
    c.setFillColor(colors.HexColor("#2e75b6"))
    c.drawCentredString(sx, y - 102, doc["fields"]["facility_license"])

    c.setFillColor(colors.grey)
    c.setFont(font, 8)
    note = ("هذه الشهادة صادرة لأغراض العمل فقط" if rtl
            else "This certificate is issued for employment purposes only.")
    c.drawCentredString(w / 2, 40, shape(note, doc["lang"]))
    c.showPage()
    c.save()


def draw_scan_pdf(path, doc, font, font_bold, seed=7):
    """Render the certificate as a noisy, slightly rotated image with no text layer."""
    rng = random.Random(seed)
    dpi = 150
    pw, ph = int(8.27 * dpi), int(11.69 * dpi)
    img = Image.new("L", (pw, ph), 245)
    d = ImageDraw.Draw(img)
    f_reg = ImageFont.truetype(font, 24)
    f_bold = ImageFont.truetype(font_bold, 34)
    f_title = ImageFont.truetype(font_bold, 30)
    rtl = doc["lang"] == "ar"
    margin = 100

    facility, licence, title = header_text(doc)
    d.rectangle([0, 0, pw, 190], fill=70)

    def put(x, y, text, fnt, fill=0, anchor_right=False):
        if anchor_right:
            x -= d.textlength(text, font=fnt)
        d.text((x, y), text, font=fnt, fill=fill)

    put(pw - margin if rtl else margin, 60, facility, f_bold, 255, rtl)
    put(pw - margin if rtl else margin, 120, licence, f_reg, 230, rtl)
    put((pw - d.textlength(title, font=f_title)) / 2, 260, title, f_title)

    y = 380
    for label, value in build_lines(doc):
        put(pw - margin if rtl else margin, y, shape(label, doc["lang"]), f_reg, 20, rtl)
        put(pw - margin - 380 if rtl else margin + 380, y, shape(value, doc["lang"]), f_reg, 20, rtl)
        d.line([margin, y + 40, pw - margin, y + 40], fill=180, width=1)
        y += 65

    doctor, sig = footer_text(doc)
    put(margin, y + 60, doctor, f_reg)
    put(pw - margin, y + 60, sig, f_reg, anchor_right=True)
    # an empty circle isn't a stamp, so it carries the licence number as in the other PDFs
    d.ellipse([pw - margin - 200, y + 130, pw - margin - 40, y + 290], outline=90, width=4)
    d.text((pw - margin - 120, y + 210), doc["fields"]["facility_license"],
           font=ImageFont.truetype(font, 17), fill=90, anchor="mm")

    # speckle + blur + skew so it looks like it went through a scanner
    px = img.load()
    for _ in range(9000):
        px[rng.randrange(pw), rng.randrange(ph)] = rng.randint(90, 200)
    img = img.filter(ImageFilter.GaussianBlur(0.8))
    img = img.rotate(rng.uniform(-1.6, 1.6), expand=False, fillcolor=255)

    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=70)
    buf.seek(0)

    w, h = A4
    c = canvas.Canvas(str(path), pagesize=A4)
    c.drawImage(ImageReader(buf), 0, 0, width=w, height=h)
    c.showPage()
    c.save()


def ground_truth_entry(doc, filename):
    f = doc["fields"]
    return {
        "file": filename,
        "doc_id": doc["doc_id"],
        "lang": doc["lang"],
        "doc_type": doc["doc_type"],
        "has_text_layer": doc["render"] != "scan",
        "fields": {
            "certificate_no": f.get("certificate_no"),
            "facility_name": f.get("facility_name"),
            "facility_license": f.get("facility_license"),
            "patient_name": f.get("patient_name"),
            "employee_id": f.get("employee_id"),
            "issue_date": f.get("issue_date"),
            "expected_delivery_date": f.get("expected_delivery_date"),
            "start_date": f.get("start_date"),
            "end_date": f.get("end_date"),
            "days": f.get("days"),
            "doctor_name": f.get("doctor_name"),
        },
        "expected_valid": doc["expected"]["valid"],
        "expected_errors": doc["expected"]["errors"],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", type=Path, default=DEFAULT_RECORDS)
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--font", help="TTF with Arabic glyphs")
    ap.add_argument("--font-bold")
    args = ap.parse_args()

    reg_path, bold_path = find_font(args.font, args.font_bold)
    pdfmetrics.registerFont(TTFont("Body", reg_path))
    pdfmetrics.registerFont(TTFont("BodyBold", bold_path))

    data = json.loads(args.records.read_text(encoding="utf-8"))
    args.out_dir.mkdir(parents=True, exist_ok=True)

    truth = []
    for doc in data["documents"]:
        filename = f'{doc["doc_id"].lower().replace("-", "_")}_{doc["lang"]}.pdf'
        path = args.out_dir / filename
        if doc["render"] == "scan":
            draw_scan_pdf(path, doc, reg_path, bold_path)
        else:
            draw_text_pdf(path, doc, "Body", "BodyBold")
        truth.append(ground_truth_entry(doc, filename))
        print(f"wrote {path}")

    gt = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "source": str(args.records),
        "employees": data["employees"],
        "documents": truth,
    }
    gt_path = args.out_dir.parent / "ground_truth.json"
    gt_path.write_text(json.dumps(gt, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {gt_path} ({len(truth)} documents)")


if __name__ == "__main__":
    main()
