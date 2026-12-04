r"""Render synthetic sample documents (no database, fictional client and bank data) for visual review.

Usage: .venv\Scripts\python.exe scripts/sample_documents.py [output-folder]
The samples use the same renderer as production PDFs. Nothing here touches MySQL.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend import docrender  # noqa: E402
from backend.numwords import dirhams_in_words  # noqa: E402

COMPANY = dict(
    legal_name="Masara AI (sample profile)", trade_name="Masara AI", tagline="", city="Dubai", country="United Arab Emirates", address="",
    phone="+971 00 000 0000", email="hello@example.test", website="masaraai.com", footer="Dubai · United Arab Emirates", tax_number="",
)
BANK = [["Account name", "Sample Holder"], ["Bank", "Sample Bank"], ["Account no.", "0000000000000"], ["IBAN", "AE000000000000000000000"], ["SWIFT code", "SAMPLEAE"], ["Routing no.", "000000000"]]
BILL = dict(label="Bill to", name="Sample Client LLC", lines=["Attn: Sample Contact", "Dubai, United Arab Emirates", "client@example.test"])
TERMS = [
    "Prices are in UAE Dirhams (AED). This quotation is valid until the date shown.",
    "Payment: 20% advance to begin work, balance on website launch.",
    "The price covers the scope above. Additional pages or features are quoted separately.",
    "Domain charges are billed at actual cost. The client provides content (text, photos, logo) on time.",
    "The website and its content belong to the client once paid in full.",
]


def line(n, title, desc, qty, rate, gross, amount, label="0 %", kind="none", comp=False):
    return dict(n=n, title=title, description=desc, qty=qty, rate=rate, gross=gross, amount=amount, discount_label=label, discount_kind=kind, complimentary=comp)


LINES = [
    line(1, "Website design & development", "Custom, mobile-friendly website designed to attract potential customers and turn visitors into enquiries. Showcases services with clear photos and details, with easy WhatsApp and enquiry contact. Includes design, development and launch.", "1", "2000.00", "2000.00", "2000.00"),
    line(2, "Basic SEO setup", "Page titles, meta descriptions and site indexing with Google.", "1", "1000.00", "1000.00", "0.00", "100 %", "percent", True),
    line(3, "Domain registration (1 year)", "Registered in the client's name. Billed at actual cost.", "1", "83.00", "83.00", "83.00"),
]
BASE = dict(company=COMPANY, bill_to=BILL, lines=LINES, currency="AED", draft=False, notes="", terms=TERMS, bank=BANK)


def quotation():
    return dict(BASE, kind="quotation", title="Quotation", number="MAS-Q-2026-001",
        meta=[["Quote no.", "MAS-Q-2026-001"], ["Date", "01 Dec 2026"], ["Valid until", "15 Dec 2026"]],
        totals=[dict(label="Sub total", value="3,083.00"), dict(label="Discount", value="– 1,000.00")],
        grand=dict(label="Total", value="AED 2,083.00"), words=dirhams_in_words("2083"), show_acceptance=True)


def invoice():
    return dict(BASE, kind="invoice", title="Invoice", number="MAS-INV-2026-002",
        meta=[["Invoice no.", "MAS-INV-2026-002"], ["Date", "10 Dec 2026"], ["Due date", "24 Dec 2026"], ["Type", "Final"], ["Quotation", "MAS-Q-2026-001"]],
        totals=[dict(label="Sub total", value="3,083.00"), dict(label="Discount", value="– 1,000.00"), dict(label="Invoice total", value="2,083.00", strong=True), dict(label="Less: advance applied", value="– 416.60")],
        grand=dict(label="Amount due", value="AED 1,666.40"), words=dirhams_in_words("1666.40"), terms=TERMS[:3])


def receipt():
    return dict(BASE, kind="receipt", title="Payment receipt", number="MAS-RC-2026-001", lines=[], terms=[], bank=[], stamp="Received",
        bill_to=dict(BILL, label="Received from"),
        meta=[["Receipt no.", "MAS-RC-2026-001"], ["Date", "12 Dec 2026"], ["Method", "Bank"], ["Reference", "TRX-SAMPLE-1"]],
        applied=[dict(number="MAS-INV-2026-002", title="Website design and development", amount="1666.40")], applied_label="Applied to", totals=[],
        grand=dict(label="Amount received", value="AED 1,666.40"), words=dirhams_in_words("1666.40"), words_label="Amount in words")


def credit_note():
    return dict(BASE, kind="credit_note", title="Credit note", number="MAS-CN-2026-001", terms=[], bank=[],
        bill_to=dict(BILL, label="Credit to"), lines=[line(1, "Goodwill credit: delayed launch", "", "1", "150.00", "150.00", "150.00")],
        meta=[["Credit note no.", "MAS-CN-2026-001"], ["Date", "14 Dec 2026"], ["Against invoice", "MAS-INV-2026-002"]],
        totals=[dict(label="Sub total", value="150.00")], grand=dict(label="Total credit", value="AED 150.00"), words=dirhams_in_words("150"),
        notes="Reason: goodwill credit for the delayed launch")


def long_quotation():
    rows = [line(i, f"Content page {i}: service overview and photography brief", "Long description that wraps over several lines to prove that table rows split cleanly across pages and that headers repeat. " * 3, "1", "450.00", "450.00", "450.00") for i in range(1, 19)]
    q = quotation()
    q.update(lines=rows, number="MAS-Q-2026-099", totals=[dict(label="Sub total", value="8100.00")], grand=dict(label="Total", value="AED 8,100.00"), words=dirhams_in_words("8100"))
    return q


def report():
    return dict(key="sample", title="Invoiced, recognized revenue and cash", group="Financial", currency="AED", period=dict(start="2026-12-01", end="2026-12-31"),
        summary=[dict(label="Invoiced", value="2499.60", kind="money", note=""), dict(label="Recognized revenue", value="2,083.00", kind="money", note=""), dict(label="Cash inflows", value="1416.60", kind="money", note="")],
        sections=[dict(title="By month", header=["Month", "Invoiced", "Recognized", "Cash"], rows=[["Dec 2026", "2499.60", "2083.00", "1416.60"], ["Total", "2499.60", "2083.00", "1416.60"]], numeric=[1, 2, 3])],
        notes=["Sample data. Invoiced, recognized and cash figures are different measures."])


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / ".local" / "sample-pdfs"
    out.mkdir(parents=True, exist_ok=True)
    for name, snap in [("quotation", quotation()), ("invoice", invoice()), ("receipt", receipt()), ("credit-note", credit_note()), ("long-quotation", long_quotation())]:
        html = docrender.render_html(snap)
        (out / f"{name}.pdf").write_bytes(docrender.render_pdf(html))
        print("wrote", name)
    html = docrender.render_report_html(report(), dict(COMPANY))
    (out / "report.pdf").write_bytes(docrender.render_pdf(html))
    print("wrote report")


if __name__ == "__main__":
    main()
