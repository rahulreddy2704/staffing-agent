"""Generate synthetic resume fixtures (30 PDF + 20 DOCX) with exact ground truth.

Run from apps/api: uv run python ../../scripts/generate_resume_fixtures.py
Writes tests/fixtures/resumes/: r01..r50, ground_truth.json (built from the same profile that
renders each file) and no_text.pdf (image-only, not in the ground truth), then re-extracts every
file with pypdf / python-docx and checks it against the ground truth. Reruns are byte-identical.
"""
import io
import json
import random
import re
import sys
import unicodedata
import zipfile
from collections import Counter
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.shared import Inches, Pt, RGBColor
from docx.table import Table as DocxTable
from PIL import Image, ImageDraw  # ships with reportlab
from pypdf import PdfReader
from reportlab import platypus as rl
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, Table, TableStyle

sys.path.insert(0, str(Path(__file__).resolve().parent))
import resume_fixture_data as D  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "apps" / "api" / "tests" / "fixtures" / "resumes"
NOW = 2026 * 12 + 8  # September 2026 as a month index (year * 12 + month - 1)
FIXED_TIME = (2026, 9, 27, 0, 0, 0)
SIDEBAR_BG = colors.HexColor("#EEF2F6")
CELLS = ((0, 0), (-1, -1))  # TableStyle range covering every cell
ALL = ("summary", "exp", "skills", "edu", "certs", "extra")
ROW = "{:32} {:5} {:19} {:>5} {:>6} {:>5} {:>6}  {}".format
# Date styles: 0 "Jan 2019 – Present", 1 "01/2019 - Present", 2 "March 2020 to Current",
# 3 "2015 - 2018" (year only), 4 "05/2018 – Current"
DATE_SEPS = [" – ", " - ", " to ", " - ", " – "]

def slug(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9-]", "", s)

def fmt_date(i, style):
    if i is None:
        return "Current" if style in (2, 4) else "Present"
    y, m = divmod(i, 12)
    mon = D.MONTHS[m]
    return [f"{mon[:3]} {y}", f"{m + 1:02d}/{y}", f"{mon} {y}", str(y), f"{m + 1:02d}/{y}"][style]

def gt_date(i, style):
    return None if i is None else str(i // 12) if style == 3 else f"{i // 12:04d}-{i % 12 + 1:02d}"

def build_roles(rng, spec, n, ds):
    """Most recent first, with gaps, occasional overlaps and same-company promotions."""
    ladder, comps = spec["ladder"], rng.sample(D.COMPANIES[spec["v"]], n)
    idx = min(len(ladder) - 1, max(0, n - 1 + rng.randint(-1, 1)))
    end = None if rng.random() < 0.8 else NOW - rng.randint(1, 12)
    min_dur, roles = (14 if ds == 3 else 6), []
    for k in range(n):
        start = (NOW if end is None else end) - rng.randint(min_dur, 40 if k == 0 else 54)
        roles.append(dict(title=ladder[idx], company=comps[k], start=start, end=end))
        promo, r = k + 1 < n and idx > 0 and rng.random() < 0.15, rng.random()
        if promo:  # promoted from the previous title at the same company
            comps[k + 1], end = comps[k], start - 1
        elif r < 0.1:
            end = start + rng.randint(2, 5)  # overlaps the newer role
        else:
            end = start - (rng.randint(7, 14) if r < 0.25 else rng.randint(1, 3))
        idx = max(0, idx - (1 if promo else rng.choice([0, 1, 1])))
    for ro in roles:
        picked = rng.sample(spec["bullets"], rng.randint(2, 4))
        ro["bullets"] = [b.format(n=rng.randint(3, 40), p=rng.randint(10, 45), m=rng.randint(2, 9))
                         for b in picked]
        ro["dates"] = fmt_date(ro["start"], ds) + DATE_SEPS[ds] + fmt_date(ro["end"], ds)
    return roles

def pick_skills(rng, spec):
    cats = list(spec["skills"].items())
    keys, (lo, hi) = [(c, s) for c, v in cats for s in v], D.SKILL_COUNTS[spec["v"]]
    ch = set(rng.sample(keys, rng.randint(lo, min(hi, len(keys)))))
    return [(c, ks) for c, v in cats if (ks := [s for s in v if (c, s) in ch])]

def build_edu(rng, spec, first_year):
    if spec["v"] == "li" and rng.random() < 0.3:
        return []
    year, picks = first_year - rng.choice([0, 0, 1, 2]), [rng.choice(spec["edu"])]
    if spec["masters"] and rng.random() < 0.35:
        picks.insert(0, rng.choice(spec["masters"]))
    out = []
    for k, (degree, field) in enumerate(picks):
        y = year if k == len(picks) - 1 else min(2026, year + rng.randint(2, 6))
        pool = (D.HIGH_SCHOOLS if "High School" in degree else D.COLLEGES
                if degree.startswith(("Assoc", "Cert", "Dipl", "GED")) else D.UNIVERSITIES)
        out.append(dict(institution=rng.choice(pool), degree=degree, field_of_study=field,
                        end_year=y if rng.random() < 0.85 else None,
                        month=rng.choice(["May", "December", "August"])))
    return out

def build_certs(rng, spec, first_year, bare):
    k = 0 if bare else min(len(spec["certs"]), rng.choice([0, 1, 1, 2, 2, 3]))
    style, out = rng.randint(0, 3), []
    for key in rng.sample(spec["certs"], k):
        name, issuer = D.CERTS[key]
        s = {0: 1, 2: 3}.get(style, style) if issuer is None else style
        year = rng.randint(min(max(first_year, 2008) + 1, 2026), 2026)
        out.append(dict(name=name, issuer=None if s % 2 else issuer, year=year if s < 2 else None,
                        line=D.CERT_FORMATS[s].format(name=name, issuer=issuer, year=year)))
    return out

def build_all(rng):
    """Returns (render profiles, ground truth), one per resume, in file order."""
    n = 50
    names, cities = rng.sample(D.NAMES, n), rng.sample(D.CITIES, len(D.CITIES))
    role_keys = rng.sample([k for k, c in D.ROLE_MIX.items() for _ in range(c)], n)
    fmts = rng.sample(["pdf"] * 30 + ["docx"] * 20, n)
    layouts = {"pdf": rng.sample(D.PDF_LAYOUTS, 30), "docx": rng.sample(D.DOCX_LAYOUTS, 20)}
    skill_fmts = rng.sample((["comma", "bullets", "categorized", "table"] * 13)[:n], n)
    date_styles, xx = rng.sample(list(range(5)) * 10, n), rng.sample(range(100), 100)
    alln = set(range(n))
    def pick(k, pool=alln):
        return set(rng.sample(sorted(pool), k))
    no_phone, two_emails, no_li, no_loc, bare = pick(5), pick(4), pick(10), pick(3), pick(5)
    two_phones, summary = pick(2, alln - no_phone), pick(24, alln - bare)  # bare: no summary/certs
    auth = {}
    sponsor_ok = [i for i in range(n) if D.ROLES[role_keys[i]]["v"] in ("it", "eng", "fin")]
    for code in D.AUTH_PLAN:
        pool = sponsor_ok if code in D.SPONSORED else range(n)
        auth[rng.choice([i for i in pool if i not in auth])] = code
    resumes, gts = [], []
    for i in range(n):
        (first, middle, last), spec = names[i], D.ROLES[role_keys[i]]
        fmt, ds, v, code = fmts[i], date_styles[i], spec["v"], auth.get(i)
        kn = {key: rng.choice(opts) for key, opts in D.KNOBS.items()}
        name, layout = " ".join(x for x in (first, middle, last) if x), layouts[fmt].pop()
        city, st, state, zipc, area = cities[i % len(cities)]
        roles = build_roles(rng, spec, rng.choices([1, 2, 3, 4, 5], [5, 12, 16, 11, 6])[0], ds)
        show_loc = rng.random() < 0.5
        for ro, c in zip(roles, rng.sample(D.CITIES, len(roles)), strict=True):
            ro["loc"] = f"{c[0]}, {c[1]}" if show_loc else None
        first_year, cur = roles[-1]["start"] // 12, roles[0]["title"]
        fs, ls = slug(first), slug(last)
        ids = dict(f=fs, l=ls, f0=fs[0], l0=ls[0], num=rng.randint(1, 99),
                   hex=f"{rng.randrange(65536):04x}")
        users = [f.format(**ids) for f in rng.sample(D.EMAIL_FORMATS, 2)]
        doms = rng.sample(["example.com", "example.net", "example.org"], 2)
        emails = [f"{u}@{d}" for u, d in zip(users, doms, strict=True)][: 1 + (i in two_emails)]
        lines = [xx.pop() for _ in range(0 if i in no_phone else 2 if i in two_phones else 1)]
        phones = [D.PHONE_FORMATS[kn["pstyle"]].format(a=area, n=f"01{x:02d}") for x in lines]
        li_slug = rng.choice(D.LINKEDIN_FORMATS).format(**ids)
        li_gt = None if i in no_li else f"linkedin.com/in/{li_slug}"
        prefix = "" if layout.startswith("sidebar") else kn["prefix"]  # short URLs in sidebars
        loc = D.LOCATION_FORMATS[kn["loc_fmt"]].format(city=city, st=st, state=state, zip=zipc)
        loc = None if i in no_loc else loc
        years = max(1, ((roles[0]["end"] or NOW) - roles[-1]["start"]) // 12)
        summ = D.SUMMARY[v].format(title=cur, y=years, area=spec["area"]) if i in summary else None
        titles = {key: rng.choice(opts) for key, opts in D.SECTION_TITLES.items()}
        if v == "it" and rng.random() < 0.4:
            titles["skills"] = "Technical Skills"
        r = dict(kn, file=f"r{i + 1:02d}_{fs}_{ls}.{fmt}", fmt=fmt, layout=layout, name=name,
                 vertical=v, emails=emails, phones=phones, li=li_gt and prefix + li_gt, loc=loc,
                 auth=rng.choice(D.AUTH[code]) if code else None, roles=roles, summary=summ,
                 headline=cur if kn["headline"] else None, titles=titles, skills_fmt=skill_fmts[i],
                 skill_cats=pick_skills(rng, spec), education=build_edu(rng, spec, first_year),
                 certs=build_certs(rng, spec, first_year, i in bare),
                 role_style="right" if layout == "compact" else kn["role_style"])
        wh = [dict(title=ro["title"], company=ro["company"], start=gt_date(ro["start"], ds),
                   end=gt_date(ro["end"], ds)) for ro in roles]
        gts.append(dict(
            file=r["file"], full_name=name, emails=emails,
            phones=[f"+1{area}55501{x:02d}" for x in lines], linkedin_url=li_gt, title=cur,
            city=loc and city, state=loc and st, country=loc and "US", work_authorization=code,
            skills=[s for _, vs in r["skill_cats"] for s in vs], work_history=wh,
            education=[{k: e[k] for k in ("institution", "degree", "field_of_study", "end_year")}
                       for e in r["education"]],
            certifications=[{k: c[k] for k in ("name", "issuer", "year")} for c in r["certs"]]))
        sanity(gts[-1])
        resumes.append(r)
    return resumes, gts

def sanity(g):
    wh, sk, f = g["work_history"], g["skills"], g["file"]
    assert 1 <= len(wh) <= 5 and 4 <= len(sk) <= 15 and len(set(sk)) == len(sk), f
    assert all(re.fullmatch(r"\+1\d{3}55501\d\d", p) for p in g["phones"]), f
    assert all(re.fullmatch(r"[\w.-]+@example\.(com|net|org)", e) for e in g["emails"]), f
    assert [w["start"] for w in wh] == sorted((w["start"] for w in wh), reverse=True), f
    assert all(w["end"] is None or w["start"] < w["end"] for w in wh), f

def contact_items(r):
    lab, ph = r["labels"], r["phones"]
    items = [r["loc"]] if r["loc"] else []
    items += [(("Mobile: ", "Home: ")[k] if len(ph) > 1 else "Phone: " * lab) + p
              for k, p in enumerate(ph)]
    items += [(("Email: ", "Alt email: ")[k] if lab else "") + e for k, e in enumerate(r["emails"])]
    items += ["LinkedIn: " * lab + r["li"]] if r["li"] else []
    return items + ([r["auth"]] if r["auth"] and r["auth_place"] == "contact" else [])

def edu_lines(e, style):
    d, f, inst, y = e["degree"], e["field_of_study"], e["institution"], e["end_year"]
    if style == 0:
        return (f"{d}, {f}" if f else d), inst + (f", {y}" if y else "")
    if style == 1:
        return inst, (f"{d} in {f}" if f else d) + (f", {y}" if y else "")
    return (f"{d} in {f}" if f else d), inst + (f" | Graduated {e['month']} {y}" if y else "")

def blocks(r, keys, caps):
    """Format-neutral content both renderers consume: ("h"|"p"|"bold"|"li", text),
    ("cat", category, text), ("grid", items), ("role", style, title, company, dates)."""
    have = dict(summary=r["summary"], exp=True, skills=True, edu=r["education"], certs=r["certs"],
                extra=r["auth"] and r["auth_place"] == "bottom")
    order = ["summary", "skills", "exp"] if r["skills_first"] else ["summary", "exp", "skills"]
    flat, out = [s for _, v in r["skill_cats"] for s in v], []
    for key in [k for k in order + ["edu", "certs", "extra"] if k in keys and have[k]]:
        out.append(("h", r["titles"][key].upper() if caps else r["titles"][key]))
        if key in ("summary", "extra"):
            out.append(("p", r["summary"] if key == "summary" else r["auth"]))
        elif key == "certs":
            out += [("li", c["line"]) for c in r["certs"]]
        elif key == "edu":
            lines = [edu_lines(e, r["edu_style"]) for e in r["education"]]
            out += [x for a, b in lines for x in (("bold", a), ("p", b))]
        elif key == "skills":
            opts = {"comma": [("p", r["skill_sep"].join(flat))], "table": [("grid", flat)],
                    "bullets": [("li", s) for s in flat],
                    "categorized": [("cat", c, ", ".join(v)) for c, v in r["skill_cats"]]}
            out += opts[r["skills_fmt"]]
        else:
            for ro in r["roles"]:
                comp = ro["company"] + (f", {ro['loc']}" if ro["loc"] else "")
                out += [("role", r["role_style"], ro["title"], comp, ro["dates"])]
                out += [("li", b) for b in ro["bullets"]]
    return out

def pdf_styles(accent, base=9.5):
    def mk(name, **kw):
        return ParagraphStyle(name, **{"fontName": "Helvetica", "fontSize": base,
                                       "leading": base * 1.3, **kw})
    grey = colors.HexColor("#555555")
    return dict(
        name=mk("name", fontName="Helvetica-Bold", fontSize=20, leading=24, textColor=accent),
        headline=mk("headline", fontSize=11, leading=15, textColor=grey),
        h=mk("h", fontName="Helvetica-Bold", fontSize=base + 1.5, leading=base * 1.6,
             textColor=accent, spaceBefore=8, spaceAfter=2),
        body=mk("body"), small=mk("small", fontSize=base - 1, leading=(base - 1) * 1.3),
        role=mk("role", spaceBefore=6), right=mk("right", alignment=TA_RIGHT),
        meta=mk("meta", fontName="Helvetica-Oblique", textColor=grey),
        bullet=mk("bullet", leftIndent=12, bulletIndent=3, bulletFontName="Symbol"))  # pypdf-safe

def aligned(style, alignment):
    return ParagraphStyle(f"{style.name}{alignment}", parent=style, alignment=alignment)

def grid(rows, widths, extra=(), **kw):
    t = Table(rows, colWidths=widths, **kw)
    t.setStyle(TableStyle([("VALIGN", *CELLS, "TOP"), ("LEFTPADDING", *CELLS, 0),
                           ("RIGHTPADDING", *CELLS, 0), *extra]))
    return t

def pdf_flow(bl, S, width, cols=3, rule=True):
    out = []
    for kind, *a in bl:
        txt = escape(a[-1]) if isinstance(a[-1], str) else ""
        if kind == "h":
            out.append(Paragraph(txt, S["h"]))
            if rule:
                out.append(rl.HRFlowable(width="100%", thickness=0.6, color=S["h"].textColor,
                                         spaceBefore=1, spaceAfter=4))
        elif kind in ("p", "bold", "cat"):
            pre = f"<b>{escape(a[0])}:</b> " if kind == "cat" else ""
            out.append(Paragraph(f"<b>{txt}</b>" if kind == "bold" else pre + txt, S["body"]))
        elif kind == "li":
            out.append(Paragraph(txt, S["bullet"], bulletText="•"))
        elif kind == "grid":
            rows = [a[0][j:j + cols] for j in range(0, len(a[0]), cols)]
            rows[-1] += [""] * (cols - len(rows[-1]))
            cells = [[Paragraph(escape(s), S["small"]) for s in row] for row in rows]
            out.append(grid(cells, [width / cols] * cols, [
                ("GRID", *CELLS, 0.4, colors.HexColor("#BBBBBB")), ("LEFTPADDING", *CELLS, 3),
                ("TOPPADDING", *CELLS, 2)]))
        else:  # role
            t, c, d = (escape(x) for x in a[1:])
            if a[0] == "right":
                row = [[Paragraph(f"<b>{c}</b>", S["body"]), Paragraph(d, S["right"])]]
                out += [grid(row, [width * 0.64, width * 0.36], [("TOPPADDING", *CELLS, 6)]),
                        Paragraph(t, S["meta"])]
            elif a[0] == "stack":
                out += [Paragraph(f"<b>{t}</b>", S["role"]), Paragraph(f"{c} | {d}", S["meta"])]
            else:
                out.append(Paragraph(f"<b>{t}</b> | {c} | {d}", S["role"]))
    return out

def render_pdf(r, path):
    layout, accent, (W, H) = r["layout"], colors.HexColor(r["accent"]), letter
    S, S2, kw = pdf_styles(accent), pdf_styles(accent, base=8.2), dict(pagesize=letter)
    al, items = TA_CENTER if layout == "classic" else TA_LEFT, contact_items(r)
    pairs = (("name", r["name"]), ("headline", r["headline"]))
    head = [Paragraph(escape(x), aligned(S[k], al)) for k, x in pairs if x]
    def side(width):  # contact, skills, education, certifications: caps headers, no rules
        bl = [("h", "CONTACT")] + [("p", x) for x in items]
        return pdf_flow(bl + blocks(r, ("skills", "edu", "certs"), True), S2, width, 2, False)
    def main(width):
        return pdf_flow(blocks(r, ("summary", "exp", "extra"), False), S, width)
    if layout == "sidebar_frames":  # sidebar frame (right) fills first; main overflows full-width
        m, sw, gap = 0.5 * inch, 2.45 * inch, 0.25 * inch
        mw = W - 2 * m - sw - gap
        def paint(c, _doc):
            c.saveState()
            c.setFillColor(SIDEBAR_BG)
            c.rect(W - m - sw, m, sw, H - 2 * m, stroke=0, fill=1)
            c.restoreState()
        doc = rl.BaseDocTemplate(str(path), invariant=1, **kw)
        frames = [rl.Frame(W - m - sw, m, sw, H - 2 * m, 8, 8, 8, 10),
                  rl.Frame(m, m, mw, H - 2 * m, 0, 0, 0, 6)]
        doc.addPageTemplates([rl.PageTemplate("first", frames, onPage=paint),
                              rl.PageTemplate("rest", [rl.Frame(m, m, W - 2 * m, H - 2 * m)])])
        doc.build(side(sw - 16) + [rl.FrameBreak(), rl.NextPageTemplate("rest")] + head + main(mw))
        return
    m, width = 0.6 * inch, W - 1.2 * inch
    doc = rl.SimpleDocTemplate(str(path), leftMargin=m, rightMargin=m, topMargin=0.55 * inch,
                               bottomMargin=0.55 * inch, invariant=1, **kw)
    if layout == "sidebar_table":  # name band, then one splittable row: [sidebar | main]
        sw = 2.35 * inch
        t = grid([[side(sw - 16), main(width - sw - 16)]], [sw, width - sw], [
            ("LEFTPADDING", *CELLS, 8), ("RIGHTPADDING", *CELLS, 8),
            ("BACKGROUND", (0, 0), (0, -1), SIDEBAR_BG)], splitInRow=1)
        story = head + [rl.Spacer(1, 8), t]
    elif layout == "classic":
        story = head + [Paragraph(escape("  |  ".join(items)), aligned(S["small"], TA_CENTER))]
    elif layout == "caps":
        story = head + [Paragraph(escape(x), S["small"]) for x in items]
    else:  # compact: name left, contact right
        right = [Paragraph(escape(x), aligned(S["small"], TA_RIGHT)) for x in items]
        story = [grid([[head, right]], [width / 2] * 2)]
    if layout != "sidebar_table":
        story += pdf_flow(blocks(r, ALL, layout == "caps"), S, width)
    doc.build(story)

def render_no_text(path):
    """A 'scanned' page: a raster image of fake text lines plus vector shapes, no text objects."""
    rng, img, (W, H) = random.Random(7), Image.new("L", (850, 1100), 246), letter
    dr, y = ImageDraw.Draw(img), 130
    dr.rectangle((70, 60, 380, 92), fill=40)  # the "name"
    while y < 1020:
        hd = rng.random() < 0.12  # a "section heading" bar, else a "text line"
        dr.rectangle((70, y, 260 if hd else rng.randint(490, 770), y + (12 if hd else 7)),
                     fill=70 if hd else rng.randint(90, 140))
        y += 30 if hd else 17
    for _ in range(4000):  # scanner speckle
        dr.point((rng.randrange(850), rng.randrange(1100)), fill=rng.randint(150, 220))
    c = canvas.Canvas(str(path), pagesize=letter, invariant=1)
    c.drawImage(ImageReader(img), 0, 0, W, H)
    c.rect(36, 36, W - 72, H - 72, stroke=1, fill=0)
    c.circle(W - 110, H - 100, 38, stroke=1, fill=0)
    c.showPage()
    c.save()

def add_run(p, text, bold=False, italic=False, size=None, color=None):
    run = p.add_run(text)
    run.bold, run.italic = bold, italic
    if size:
        run.font.size, run.font.color.rgb = Pt(size), color

def docx_flow(doc, bl, r, accent):
    for kind, *a in bl:
        if kind == "h" and r["docx_h"] == "heading":
            doc.add_heading(a[0], level=2)
        elif kind == "h":
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(10)
            add_run(p, a[0], bold=True, size=11, color=accent)
        elif kind in ("p", "li"):
            doc.add_paragraph(a[0], style="List Bullet" if kind == "li" else None)
        elif kind in ("bold", "cat"):
            p = doc.add_paragraph()
            add_run(p, a[0] + (": " if kind == "cat" else ""), bold=True)
            if kind == "cat":
                p.add_run(a[1])
        elif kind == "grid":
            t = doc.add_table(rows=-(-len(a[0]) // 3), cols=3, style="Table Grid")
            for j, s in enumerate(a[0]):
                t.cell(j // 3, j % 3).text = s
        else:
            style, title, comp, dates = a
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(6)
            if style == "right":
                p.paragraph_format.tab_stops.add_tab_stop(Inches(6.5), WD_TAB_ALIGNMENT.RIGHT)
                add_run(p, comp, bold=True)
                p.add_run("\t" + dates)
                add_run(doc.add_paragraph(), title, italic=True)
            else:
                add_run(p, title, bold=True)
                if style == "stack":
                    add_run(doc.add_paragraph(), f"{comp} | {dates}", italic=True)
                else:
                    p.add_run(f" | {comp} | {dates}")

def render_docx(r, path):
    doc, items, layout = Document(), contact_items(r), r["layout"]
    accent, sec = RGBColor.from_string(r["accent"][1:]), doc.sections[0]  # default 1in margins
    doc.styles["Normal"].font.name, doc.styles["Normal"].font.size = r["font"], Pt(10.5)
    if layout == "docx_header":  # name and contact live in the page header, not the body
        add_run(sec.header.paragraphs[0], r["name"], bold=True, size=16, color=accent)
        for line in filter(None, [r["headline"], "  |  ".join(items)]):
            sec.header.add_paragraph(line)
    elif layout == "docx_table_contact":
        left, right = doc.add_table(rows=1, cols=2).rows[0].cells
        add_run(left.paragraphs[0], r["name"], bold=True, size=18, color=accent)
        if r["headline"]:
            left.add_paragraph(r["headline"])
        for k, x in enumerate(items):
            p = right.paragraphs[0] if k == 0 else right.add_paragraph()
            p.text, p.alignment = x, WD_ALIGN_PARAGRAPH.RIGHT
    else:
        add_run(doc.add_paragraph(), r["name"], bold=True, size=20, color=accent)
        h = (len(items) + 1) // 2  # contact over two lines
        for line in filter(None, [r["headline"], " | ".join(items[:h]), " | ".join(items[h:])]):
            doc.add_paragraph(line)
    docx_flow(doc, blocks(r, ALL, r["docx_h"] == "caps"), r, accent)
    cp, when = doc.core_properties, datetime(*FIXED_TIME)
    cp.author = cp.last_modified_by = "StaffPilot fixtures"
    cp.title, cp.revision, cp.created, cp.modified = "Resume", 1, when, when
    buf = io.BytesIO()
    doc.save(buf)
    with zipfile.ZipFile(buf) as zin, zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():  # fixed zip timestamps so reruns are byte-identical
            zi = zipfile.ZipInfo(info.filename, date_time=FIXED_TIME)
            zi.create_system, zi.external_attr = 0, 0
            zout.writestr(zi, zin.read(info.filename), compress_type=zipfile.ZIP_DEFLATED)

def docx_parts(container):
    """Paragraph texts in document order, descending into table cells."""
    out = []
    for item in container.iter_inner_content():
        if isinstance(item, DocxTable):
            out += [t for row in item.rows for cell in row.cells for t in docx_parts(cell)]
        else:
            out.append(item.text)
    return out

def extract(path):
    """Text as a parser would see it: pypdf per page; DOCX page header, then body in order."""
    if path.suffix == ".pdf":
        return "\n".join(p.extract_text() or "" for p in PdfReader(path).pages)
    d = Document(path)
    return "\n".join([t for s in d.sections for t in docx_parts(s.header)] + docx_parts(d))

def check(resumes, gts):
    """Every ground-truth string must be in the extracted text (case/whitespace-insensitive)."""
    def norm(s):
        return re.sub(r"\s+", "", s).lower()
    failures = []
    print(ROW("file", "fmt", "layout", "roles", "phone", "auth", "pages", "skills"))
    for r, g in zip(resumes, gts, strict=True):
        path, wh = OUT / g["file"], g["work_history"]
        wanted = [g["full_name"], *g["emails"], *r["phones"], *g["skills"],
                  *(x for w in wh for x in (w["company"], w["title"])),
                  *(ro["dates"] for ro in r["roles"]), *(e["institution"] for e in g["education"]),
                  *(c["name"] for c in g["certifications"]),
                  *filter(None, [g["linkedin_url"], r["loc"], r["auth"]])]
        text = extract(path)
        missing = [s for s in wanted if norm(s) not in norm(text)]
        banned = re.findall(r"date of birth|gender|marital|nationality|\bage:", text, re.I)
        for label, bad in (("missing", missing), ("protected-attribute text", banned)):
            failures += [f"{g['file']}: {label} {bad}"] if bad else []
        pages = len(PdfReader(path).pages) if r["fmt"] == "pdf" else "-"
        print(ROW(g["file"], r["fmt"], r["layout"], len(wh), ("no", "yes")[bool(g["phones"])],
                  ("no", "yes")[bool(g["work_authorization"])], pages, r["skills_fmt"]))
    if extract(OUT / "no_text.pdf").strip():
        failures.append("no_text.pdf: has extractable text")
    return failures

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("r[0-9][0-9]_*.*"):  # files from earlier runs (names depend on the data)
        old.unlink()
    resumes, gts = build_all(random.Random(20260927))
    for r in resumes:
        (render_pdf if r["fmt"] == "pdf" else render_docx)(r, OUT / r["file"])
    render_no_text(OUT / "no_text.pdf")
    text = json.dumps(gts, indent=2, ensure_ascii=False) + "\n"
    (OUT / "ground_truth.json").write_text(text, encoding="utf-8", newline="\n")  # repo is eol=lf
    failures = check(resumes, gts)
    for key in ("fmt", "layout", "skills_fmt", "role_style", "vertical"):
        print(f"{key}: {dict(sorted(Counter(r[key] for r in resumes).items()))}")
    print("\n".join(f"FAIL {f}" for f in failures) or f"OK: {len(gts)} resumes + no_text.pdf pass")
    sys.exit(1 if failures else 0)

if __name__ == "__main__":
    main()
