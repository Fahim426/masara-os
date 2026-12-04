"""Branded A4 document renderer (quotations, invoices, receipts and credit notes).

``render_html`` turns a snapshot dict into a self-contained HTML page: the
single source of truth for the live preview and the PDF. ``render_pdf`` prints that
HTML with the local Microsoft Edge (Chromium) engine in headless mode; no network and
no paid service is used. The renderer holds no database access and no authority to post.

Fonts: DM Sans (SIL Open Font License; Regular 400, Medium 500, SemiBold 600, Bold 700) is
stored in ``backend/assets/fonts/dm-sans`` with its licence and embedded as the document
typeface, since no licensed Masara brand font is available. Chromium subsets and embeds every
font it uses in the PDF.
"""

import base64
import json
import html
import shutil
import os
import subprocess
import tempfile
import threading
from pathlib import Path
from fastapi import HTTPException

ROOT = Path(__file__).resolve().parents[1]
FONTS = Path(__file__).parent / "assets" / "fonts"
LOGO = ROOT / "frontend" / "public" / "brand" / "logo-compact-forest.png"
_slots = threading.BoundedSemaphore(2)
_cache: dict = {}


def e(value) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _data_uri(path: Path, mime: str) -> str:
    key = (str(path), path.stat().st_mtime_ns)
    if key not in _cache:
        _cache[key] = f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()
    return _cache[key]


def _font_css() -> str:
    """DM Sans 400/500/600/700 (SIL OFL), latin and latin-ext subsets, embedded as data URIs."""
    ranges = json.loads((FONTS / "dm-sans" / "unicode-ranges.json").read_text())
    faces = []
    for weight in (400, 500, 600, 700):
        for subset in ("latin-ext", "latin"):
            uri = _data_uri(FONTS / "dm-sans" / f"dm-sans-{subset}-{weight}-normal.woff2", "font/woff2")
            faces.append(
                f"@font-face{{font-family:'DM Sans';font-weight:{weight};font-style:normal;"
                f"src:url({uri}) format('woff2');unicode-range:{ranges[subset]};}}"
            )
    return "".join(faces)


CSS = """
@page { size: A4; margin: 0; }
table.flow { width: 100%; border-collapse: collapse; }
table.flow > thead { display: table-header-group; }
table.flow > tfoot { display: table-footer-group; }
table.flow > * > tr > td { padding: 0; }
.sp-top { height: 12mm; }
.sp-bot { height: 26mm; }
* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; }
body { font-family: 'DM Sans', 'Segoe UI', 'Liberation Sans', Arial, sans-serif; color: #0F2E23; font-size: 9.4pt; line-height: 1.38; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
.sheet { padding: 0 16mm; position: relative; }
.top { display: flex; justify-content: space-between; align-items: flex-start; }
.top img { height: 15mm; width: auto; display: block; }
.co { text-align: right; font-size: 8.2pt; color: #5b6f66; line-height: 1.5; }
.co b { display: block; color: #0F2E23; font-size: 8.8pt; font-weight: 600; }
.rule { height: 0; border-top: 0.35mm solid #A8773B; margin: 6mm -16mm 0 0; position: relative; }
.rule i { position: absolute; right: 0; top: -0.2mm; width: 14mm; height: 1.2mm; background: #A8773B; }
.titlebar { display: flex; justify-content: space-between; align-items: flex-end; margin-top: 6mm; }
h1 { margin: 0; font-size: 22pt; font-weight: 600; letter-spacing: -0.01em; color: #0F2E23; }
dl.meta { margin: 0; display: grid; grid-template-columns: auto auto; column-gap: 8mm; row-gap: 1mm; font-size: 8.4pt; }
dl.meta dt { color: #6b7d74; text-align: left; }
dl.meta dd { margin: 0; font-weight: 500; text-align: left; min-width: 24mm; }
.label { font-size: 6.9pt; letter-spacing: 0.17em; text-transform: uppercase; color: #7A5420; font-weight: 600; margin: 0 0 1.6mm; }
.bill { margin-top: 7mm; }
.bill b { font-size: 11pt; font-weight: 600; display: block; }
.bill span { display: block; font-size: 8.8pt; }
table.items { width: 100%; border-collapse: collapse; margin-top: 7mm; }
table.items thead { display: table-header-group; }
table.items th { font-size: 6.9pt; letter-spacing: 0.1em; text-transform: uppercase; color: #5b6f66; font-weight: 500; text-align: right; padding: 0 0 2mm 2mm; border-bottom: 0.3mm solid #0F2E23; white-space: nowrap; }
table.items th.l, table.items td.l { text-align: left; padding-left: 0; }
table.items th.n, table.items td.n { width: 6mm; text-align: left; padding-left: 0; }
table.items td { vertical-align: top; padding: 2.6mm 0 2.6mm 2mm; text-align: right; border-bottom: 0.2mm solid #e3e9e5; font-variant-numeric: tabular-nums; }
table.items td.l b { font-weight: 600; display: block; font-size: 9.2pt; }
table.items td.l .d { color: #4b6157; font-size: 8pt; line-height: 1.38; margin-top: 0.8mm; white-space: pre-wrap; overflow-wrap: anywhere; max-width: 92mm; }
table.items tr { break-inside: avoid; }
.pill { display: inline-block; margin-top: 1.8mm; border: 0.25mm solid #A8773B; color: #7A5420; border-radius: 99px; padding: 0.3mm 2.6mm; font-size: 6.3pt; letter-spacing: 0.14em; text-transform: uppercase; font-weight: 600; }
.struck { text-decoration: line-through; color: #6b7d74; display: block; font-size: 8pt; }
td.col-qty { width: 14mm; } td.col-rate { width: 22mm; } td.col-disc { width: 20mm; } td.col-amt { width: 27mm; font-weight: 500; }
.summary { display: flex; justify-content: space-between; gap: 10mm; margin-top: 6mm; break-inside: avoid; }
.words { flex: 1; padding-top: 2mm; }
.words b { font-weight: 600; font-size: 8.8pt; display: block; max-width: 80mm; }
.totals { width: 72mm; }
.totals .r { display: flex; justify-content: space-between; padding: 1.1mm 0; font-size: 8.8pt; font-variant-numeric: tabular-nums; }
.totals .r span:first-child { color: #4b6157; }
.totals .grand { border-top: 0.3mm solid #0F2E23; margin-top: 1.6mm; padding-top: 2.4mm; font-size: 12pt; font-weight: 700; color: #0F2E23; }
.totals .grand span:first-child { color: #0F2E23; }
.totals .strong { font-weight: 600; }
.block { margin-top: 8mm; break-inside: avoid; }
ol.terms { margin: 0; padding-left: 4.6mm; font-size: 8.3pt; line-height: 1.5; }
ol.terms li { padding-left: 0.6mm; }
.notes { font-size: 8.3pt; white-space: pre-wrap; margin: 0; }
.two { display: flex; gap: 12mm; margin-top: 8mm; break-inside: avoid; }
.two > div { flex: 1; }
table.kv { border-collapse: collapse; font-size: 8.4pt; }
table.kv td { padding: 0.7mm 6mm 0.7mm 0; vertical-align: top; }
table.kv td:first-child { color: #4b6157; white-space: nowrap; }
table.kv td:last-child { font-weight: 500; overflow-wrap: anywhere; }
.kv2 { display: flex; gap: 10mm; }
.sign { margin-top: 13mm; border-top: 0.25mm solid #b9c5bd; padding-top: 1.6mm; font-size: 7.4pt; color: #5b6f66; }
.stamp { margin-top: 1mm; font-size: 8.4pt; font-weight: 500; }
.apply { width: 100%; border-collapse: collapse; margin-top: 5mm; font-size: 8.8pt; }
.apply th { font-size: 6.9pt; letter-spacing: 0.1em; text-transform: uppercase; color: #5b6f66; text-align: left; font-weight: 500; padding-bottom: 2mm; border-bottom: 0.3mm solid #0F2E23; }
.apply td { padding: 2mm 0; border-bottom: 0.2mm solid #e3e9e5; font-variant-numeric: tabular-nums; }
.apply .r { text-align: right; }
.paid { display: inline-block; border: 0.5mm solid #1D5640; color: #1D5640; font-weight: 700; letter-spacing: 0.2em; padding: 1mm 4mm; border-radius: 1.5mm; font-size: 10pt; transform: rotate(-4deg); }
.draft-mark { position: fixed; top: 105mm; left: 0; right: 0; text-align: center; font-size: 96pt; font-weight: 700; letter-spacing: 0.1em; color: rgba(15,46,35,0.06); transform: rotate(-24deg); pointer-events: none; z-index: 0; }
.foot { position: fixed; left: 0; right: 0; bottom: 0; height: 11mm; background: #0F2E23; border-top-right-radius: 9mm; display: flex; justify-content: space-between; align-items: center; padding: 0 16mm; }
.foot span:first-child { color: #A8773B; font-size: 6.9pt; letter-spacing: 0.2em; text-transform: uppercase; font-weight: 600; }
.foot span:last-child { color: #F6F2EA; font-size: 8pt; letter-spacing: 0.03em; }
.page-pad { height: 1px; }
@media screen { .sp-top, .sp-bot { display: none; } body { background: #e9ece9; } .sheet { background: #fff; width: 210mm; min-height: 297mm; margin: 0 auto; padding-bottom: 30mm; box-shadow: 0 2px 14px rgba(0,0,0,.18); } .foot { position: static; margin: 0 auto; width: 210mm; } .draft-mark { position: absolute; } }
"""


def money(v) -> str:
    from decimal import Decimal

    return f"{Decimal(str(v)):,.2f}"


def render_html(s: dict, embed: bool = True) -> str:
    co = s.get("company", {})
    contact = " · ".join(x for x in (co.get("phone"), co.get("email")) if x)
    place = ", ".join(x for x in (co.get("city"), co.get("country")) if x)
    legal = co.get("legal_name") or co.get("trade_name") or ""
    logo = _data_uri(LOGO, "image/png") if embed else ""
    meta = "".join(f"<dt>{e(k)}</dt><dd>{e(v)}</dd>" for k, v in s.get("meta", []) if v)
    bill = s.get("bill_to") or {}
    bill_html = ""
    if bill:
        extra = "".join(f"<span>{e(x)}</span>" for x in bill.get("lines", []) if x)
        bill_html = (
            f'<div class="bill"><p class="label">{e(bill.get("label", "Bill to"))}</p><b>{e(bill.get("name"))}</b>{extra}</div>'
        )
    rows = ""
    for ln in s.get("lines", []):
        comp = ln.get("complimentary")
        disc = ln.get("discount_label", "")
        amount = (
            f'<span class="struck">{money(ln["gross"])}</span>{money(ln["amount"])}'
            if (comp or ln.get("discount_kind") not in (None, "none") and ln.get("gross") != ln.get("amount"))
            else money(ln["amount"])
        )
        desc = f'<div class="d">{e(ln.get("description"))}</div>' if ln.get("description") else ""
        rows += (
            f'<tr><td class="n">{ln["n"]}</td><td class="l"><b>{e(ln["title"])}</b>{desc}</td>'
            f'<td class="col-qty">{e(ln["qty"])}</td><td class="col-rate">{money(ln["rate"])}</td>'
            f'<td class="col-disc">{e(disc)}</td><td class="col-amt">{amount}</td></tr>'
        )
    table = ""
    if s.get("lines"):
        table = (
            '<table class="items"><thead><tr><th class="n">#</th><th class="l">Description</th><th>Qty</th>'
            '<th>Rate</th><th>Discount</th><th>Amount (AED)</th></tr></thead><tbody>' + rows + "</tbody></table>"
        )
    apply = ""
    if s.get("applied"):
        body = "".join(
            f'<tr><td>{e(a["number"])}</td><td>{e(a.get("title", ""))}</td><td class="r">{money(a["amount"])}</td></tr>'
            for a in s["applied"]
        )
        apply = (
            f'<p class="label" style="margin-top:7mm">{e(s.get("applied_label", "Applied to"))}</p>'
            f'<table class="apply"><thead><tr><th>Document</th><th>Description</th><th class="r">Amount (AED)</th></tr></thead><tbody>{body}</tbody></table>'
        )
    totals = "".join(
        f'<div class="r{" strong" if t.get("strong") else ""}"><span>{e(t["label"])}</span><span>{e(t["value"])}</span></div>'
        for t in s.get("totals", [])
    )
    grand = s.get("grand")
    grand_html = f'<div class="r grand"><span>{e(grand["label"])}</span><span>{e(grand["value"])}</span></div>' if grand else ""
    words = (
        f'<div class="words"><p class="label">{e(s.get("words_label", "Total in words"))}</p><b>{e(s.get("words"))}</b></div>'
        if s.get("words")
        else '<div class="words"></div>'
    )
    summary = f'<div class="summary">{words}<div class="totals">{totals}{grand_html}</div></div>' if (totals or grand) else ""
    notes = f'<div class="block"><p class="label">Notes</p><p class="notes">{e(s["notes"])}</p></div>' if s.get("notes") else ""
    terms = ""
    if s.get("terms"):
        items = "".join(f"<li>{e(t)}</li>" for t in s["terms"])
        terms = f'<div class="block"><p class="label">Terms</p><ol class="terms">{items}</ol></div>'
    bank = s.get("bank") or []
    bank_html = ""
    if bank:
        def kv_table(rows):
            return '<table class="kv">' + "".join(f"<tr><td>{e(k)}</td><td>{e(v)}</td></tr>" for k, v in rows) + "</table>"

        if s.get("show_acceptance"):
            bank_html = f'<div><p class="label">Bank details</p>{kv_table(bank)}</div>'
        else:  # no signature block beside it: two columns keep invoices and receipts on one page
            half = (len(bank) + 1) // 2
            bank_html = f'<div><p class="label">Bank details</p><div class="kv2">{kv_table(bank[:half])}{kv_table(bank[half:])}</div></div>'
    accept = ""
    if s.get("show_acceptance"):
        stamp = f'<div class="stamp">{e(s["accepted_text"])}</div>' if s.get("accepted_text") else ""
        accept = (
            '<div><p class="label">Accepted by</p>' + stamp +
            '<div class="sign">Name, signature &amp; company stamp · Date</div></div>'
        )
    paid = f'<div style="margin-top:4mm"><span class="paid">{e(s["stamp"])}</span></div>' if s.get("stamp") else ""
    two = f'<div class="two">{bank_html}{accept}</div>' if (bank_html or accept) else ""
    draft = '<div class="draft-mark">DRAFT</div>' if s.get("draft") else ""
    footer = e(co.get("footer") or place or "")
    site = e(co.get("website") or "")
    co_lines = f"<b>{e(legal)}</b>" + (f"{e(place)}<br>" if place else "") + (e(contact) if contact else "")
    if co.get("address"):
        co_lines = f"<b>{e(legal)}</b>{e(co['address'])}<br>" + (f"{e(place)}<br>" if place else "") + (e(contact) if contact else "")
    tax = f'<br>Tax registration no. {e(co["tax_number"])}' if co.get("tax_number") else ""
    return (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{e(s.get("title"))} {e(s.get("number"))}</title>'
        f"<style>{_font_css() if embed else ''}{CSS}</style></head><body>{draft}"
        f'<table class="flow"><thead><tr><td><div class="sp-top"></div></td></tr></thead><tbody><tr><td><div class="sheet"><div class="top"><img src="{logo}" alt="Masara AI"><div class="co">{co_lines}{tax}</div></div>'
        f'<div class="rule"><i></i></div>'
        f'<div class="titlebar"><h1>{e(s.get("title"))}</h1><dl class="meta">{meta}</dl></div>'
        f"{bill_html}{table}{apply}{summary}{paid}{notes}{terms}{two}</div></td></tr></tbody><tfoot><tr><td><div class=\"sp-bot\"></div></td></tr></tfoot></table>"
        f'<div class="foot"><span>{footer}</span><span>{site}</span></div></body></html>'
    )


REPORT_CSS = """
table.rep { width: 100%; border-collapse: collapse; margin-top: 3mm; font-size: 8pt; }
table.rep thead { display: table-header-group; }
table.rep th { font-size: 6.6pt; letter-spacing: 0.08em; text-transform: uppercase; color: #5b6f66; font-weight: 500; text-align: left; padding: 0 1.5mm 1.6mm 0; border-bottom: 0.3mm solid #0F2E23; }
table.rep td { padding: 1.5mm 1.5mm 1.5mm 0; border-bottom: 0.2mm solid #e3e9e5; vertical-align: top; overflow-wrap: anywhere; }
table.rep tr { break-inside: avoid; }
table.rep .n { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.cards { display: grid; grid-template-columns: repeat(4, 1fr); gap: 3mm; margin-top: 6mm; }
.cards > div { border: 0.2mm solid #d6dfd9; border-radius: 2mm; padding: 2.4mm 3mm; break-inside: avoid; }
.cards small { display: block; font-size: 6.6pt; letter-spacing: 0.08em; text-transform: uppercase; color: #5b6f66; }
.cards b { font-size: 11pt; font-weight: 600; font-variant-numeric: tabular-nums; }
.cards i { display: block; font-style: normal; font-size: 6.6pt; color: #7A5420; margin-top: 0.4mm; }
.rep-h { margin: 7mm 0 0; font-size: 10pt; font-weight: 600; }
.rep-notes { margin: 6mm 0 0; padding-left: 4mm; font-size: 7.6pt; color: #4b6157; }
.period { font-size: 8.4pt; color: #4b6157; margin-top: 1.4mm; }
"""


def render_report_html(rep: dict, company: dict) -> str:
    """Branded PDF layout for any report: summary cards, tables with repeating headers and notes."""
    wide = max((len(sec["header"]) for sec in rep["sections"]), default=0) > 6
    page = "@page { size: A4 landscape; margin: 0; }" if wide else ""
    logo = _data_uri(LOGO, "image/png")
    period = rep.get("period", {})
    span = f'{period.get("start", "")} to {period.get("end", "")}' if period.get("start") != period.get("end") else period.get("end", "")
    if rep.get("needs") == "as_of":
        span = "As of " + str(period.get("as_of", period.get("end", "")))
    cards = "".join(
        f'<div><small>{e(c["label"])}</small><b>{e(_fmt_card(c))}</b>' + (f'<i>{e(c["note"])}</i>' if c.get("note") else "") + "</div>"
        for c in rep.get("summary", [])
    )
    body = ""
    for sec in rep["sections"]:
        num = set(sec.get("numeric", []))
        head = "".join(f'<th class="{"n" if i in num else ""}">{e(h)}</th>' for i, h in enumerate(sec["header"]))
        rows = "".join("<tr>" + "".join(f'<td class="{"n" if i in num else ""}">{e(_fmt_cell(c, i in num))}</td>' for i, c in enumerate(r)) + "</tr>" for r in sec["rows"])
        body += f'<h3 class="rep-h">{e(sec["title"])}</h3><table class="rep"><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table>'
    notes = "".join(f"<li>{e(n)}</li>" for n in rep.get("notes", []))
    name = e(company.get("legal_name") or company.get("trade_name") or "")
    css = _font_css() + CSS + REPORT_CSS + page + ".sp-top{height:10mm}.sp-bot{height:22mm}"
    return (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{e(rep["title"])}</title><style>{css}</style></head><body>'
        f'<table class="flow"><thead><tr><td><div class="sp-top"></div></td></tr></thead><tbody><tr><td><div class="sheet">'
        f'<div class="top"><img src="{logo}" alt="Masara AI"><div class="co"><b>{name}</b>{e(rep.get("group", ""))} report</div></div><div class="rule"><i></i></div>'
        f'<div class="titlebar"><div><h1>{e(rep["title"])}</h1><div class="period">{e(span)} · AED · Asia/Dubai · generated {e(rep.get("generated_at", "")[:10])}</div></div></div>'
        f'<div class="cards">{cards}</div>{body}<ul class="rep-notes">{notes}</ul></div></td></tr></tbody>'
        f'<tfoot><tr><td><div class="sp-bot"></div></td></tr></tfoot></table>'
        f'<div class="foot"><span>{e(company.get("footer") or "")}</span><span>{e(company.get("website") or "")}</span></div></body></html>'
    )


def _fmt_cell(value, numeric: bool) -> str:
    if numeric and isinstance(value, str):
        try:
            from decimal import Decimal

            d = Decimal(value)
            return f"{d:,.2f}" if "." in value else f"{d:,}"
        except Exception:
            return value
    return value


def _fmt_card(c: dict) -> str:
    return _fmt_cell(c["value"], True) if c.get("kind") == "money" else c["value"]


SCRIPT = ROOT / "scripts" / "print_pdf.mjs"


def render_pdf(page_html: str) -> bytes:
    """Print HTML to PDF with Chromium through Playwright (Node). Works on Windows (Edge) and Linux (Chromium)."""
    node = shutil.which("node")
    installed = any((ROOT / d / "node_modules").exists() for d in ("tools/pdf", "frontend"))
    if not node or not SCRIPT.exists() or not installed:
        raise HTTPException(503, "The PDF renderer is not available (needs Node and Playwright with a Chromium browser)")
    # Bounded queue: wait at most 20 s for one of the render slots instead of piling up workers.
    if not _slots.acquire(timeout=20):
        raise HTTPException(503, "The PDF renderer is busy. Retry in a moment.")
    try:
        with tempfile.TemporaryDirectory(prefix="masara-pdf-") as tmp:
            src, out = Path(tmp) / "doc.html", Path(tmp) / "doc.pdf"
            src.write_text(page_html, encoding="utf-8")
            # The child gets no database or application secrets: only what it needs to start.
            keep = {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LOCALAPPDATA", "APPDATA", "USERPROFILE", "HOME",
                    "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432", "COMMONPROGRAMFILES", "PLAYWRIGHT_BROWSERS_PATH"}
            env = {k: v for k, v in os.environ.items() if k.upper() in keep or k.upper() in {"MASARA_PDF_BROWSER_PATH", "MASARA_PDF_CHANNEL", "MASARA_PDF_NO_SANDBOX", "MASARA_PDF_DRY_RUN"}}
            if os.environ.get("MASARA_ENV") == "production":
                # The Chromium sandbox cannot be switched off in production.
                env = {k: v for k, v in env.items() if k.upper() not in ("MASARA_PDF_NO_SANDBOX", "MASARA_PDF_DRY_RUN")}
            try:
                # Working directory is the private temporary folder, not the project.
                done = subprocess.run([node, str(SCRIPT), str(src), str(out)], capture_output=True, timeout=90, cwd=tmp, env=env)
            except subprocess.TimeoutExpired:
                raise HTTPException(503, "PDF rendering timed out")
            if done.returncode != 0 or not out.exists() or out.stat().st_size < 1000:
                raise HTTPException(503, "PDF rendering failed")
            return out.read_bytes()
    finally:
        _slots.release()
