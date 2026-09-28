"""Generate 20 synthetic job-order fixtures with exact ground truth.

Run from apps/api: uv run python ../../scripts/generate_job_fixtures.py
Writes tests/fixtures/jobs/: j01-j12 .txt (pasted JDs), j13-j20 .json (SendGrid Inbound Parse form
fields; j19 attaches a PDF and j20 a DOCX, saved next to them) and ground_truth.json. The texts of
jobs 1-18 are in job_fixture_data.py; the attachments, envelopes and ground truth are below. It then
re-reads every file and checks it against the ground truth. Reruns are byte-identical.
Traps: job 3 names Tableau only in passing; job 7 requires "SQL" and prefers "SQL Server Reporting
Services". Tests replace the literal <TOKEN> in the inbound address.
"""
# ruff: noqa: E501
import io
import json
import random
import re
import sys
import zipfile
from collections import Counter
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime, parsedate_to_datetime
from pathlib import Path
from xml.sax.saxutils import escape

from docx import Document
from docx.shared import Pt
from docx.table import Table as DocxTable
from pypdf import PdfReader
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate

sys.path.insert(0, str(Path(__file__).resolve().parent))
import job_fixture_data as D  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "apps" / "api" / "tests" / "fixtures" / "jobs"
INBOUND = "jobs+<TOKEN>@inbound.staffpilot.test"
FIXED_TIME = (2026, 9, 28, 0, 0, 0)
FWD = "---------- Forwarded message ---------"
KV = re.compile(r"([A-Z][\w &/.-]{1,30}): (.+)")  # "Key: value" lines, rendered with a bold key
EMAIL = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")
SAFE_DOMAIN = re.compile(r"(\.example|(^|\.)example\.(com|net|org))$")
AUTH_CODES = {"us_citizen", "green_card", "gc_ead", "h1b", "h4_ead", "l2_ead", "opt_ead", "cpt", "tn"}
EMAIL_KEYS = ["from", "to", "subject", "text", "html", "headers", "envelope", "SPF", "dkim",
              "attachments", "attachment-info"]
ROW = "{:36} {:5} {:16} {:>5} {:>5}  {:7} {:17} {}".format

# Attachments (jobs 19-20) in a light markup: "# " title, "## " heading, "- " bullet,
# "| a | b |" table row, "Key: value" line, anything else a paragraph.
DOCS = {
19: """\
# Sonoran Grid Solutions
## Job Description
Job Title: Electrical Engineer
Department: Substation Engineering
Location: Phoenix, AZ
Work Arrangement: Hybrid - onsite Monday, Wednesday and Friday
Employment Type: Direct hire, full-time
Salary Range: $105,000 - $128,000 per year
Openings: 2
## Position Summary
Sonoran Grid Solutions designs and maintains transmission and distribution substations for utilities across the Southwest. We are adding two Electrical Engineers to our substation engineering group to prepare design packages for new substations and upgrades.
## Responsibilities
- Prepare physical and protection-and-control design packages for substation projects
- Develop one-line diagrams, three-line diagrams and wiring schematics
- Visit sites during construction and commissioning
- Coordinate with utility clients, drafters and construction teams
## Required Qualifications
- Minimum 5 years of post-degree work experience
- AutoCAD Electrical
- Substation design
- Protective relaying
- National Electrical Code (NEC)
## Preferred Qualifications
- PE license
- ETAP
- SEL relays
## Education
Bachelor of Science in Electrical Engineering from an ABET-accredited program.
## Work Authorization
U.S. citizenship is required for this position because of NERC CIP access requirements.
""",
20: """\
# Lakefront Consumer Brands
## Job Description
Job Title: Financial Analyst
Location: Chicago, IL
Work Arrangement: Hybrid - Tuesday through Thursday in our West Loop office
Engagement: Contract-to-hire (6-month contract, then conversion to full-time)
Bill Rate: $78/hr
Pay Rate: $52 - $58/hr
Work Authorization: USC/GC only
C2C: Not accepted
## Position Summary
Lakefront Consumer Brands makes snacks and beverages sold in 30,000 stores. The FP&A team is adding a Financial Analyst to support the North America sales organization through forecasting, budgeting and monthly reporting.
## Key Responsibilities
- Build the monthly forecast and the annual operating plan for North America sales
- Analyze trade spend and price, volume and mix drivers
- Prepare the monthly business review deck for the leadership team
- Partner with sales and supply chain leaders on what-if scenarios
## Qualifications
| Skill | Required or Preferred |
| Excel | Required |
| Financial modeling | Required |
| Variance analysis | Required |
| SAP | Required |
| Power BI | Preferred |
| Anaplan | Preferred |
Experience: 3+ years
Education: Bachelor's degree in Finance, Accounting or Economics
""",
}

NORTHSTAR = "Account Manager | Northstar Staffing"
# Email envelopes for jobs 13-20. sender is the From of the email SendGrid receives; date is its
# local time with UTC offset tz. fwd is the client email a recruiter forwarded (the outer subject
# becomes "Fwd: <subject>"). body replaces TEXT[n] as the client's text when the JD is attached.
EMAILS = {
    13: dict(sender=("Sam Rivera", "sam.rivera@northstarstaffing.example"), date=(2026, 9, 14, 9, 2), tz=-5,
             subject=".NET Developer - Columbus hybrid - contract to hire",
             fwd=dict(sender=("Megan Doyle", "megan.doyle@sciotovalleyins.example"), date=(2026, 9, 14, 8, 41),
                      note=f"Team - new contract-to-hire req from Scioto Valley below. Please start sourcing today.\n\nSam Rivera\n{NORTHSTAR}")),
    14: dict(sender=("ReqStream VMS", "notifications@reqstream.example"), date=(2026, 9, 15, 10, 30), tz=-7,
             subject="New Requisition Released: MS-30912 Registered Nurse - Med/Surg (Alder Crest Regional Hospital)"),
    15: dict(sender=("Priya Shah", "priya.shah@northstarstaffing.example"), date=(2026, 9, 16, 15, 40), tz=-5,
             subject="QA Automation Engineer - remote contract",
             fwd=dict(sender=("Marcus Bell", "mbell@tidewellpay.example"), date=(2026, 9, 16, 15, 12),
                      note=f"FYI - Tidewell opened another QA req. Fully remote and they're open to OPT. No rate yet, I'm confirming with the client.\n\nPriya Shah\n{NORTHSTAR}")),
    16: dict(sender=("Laura Chen", "lchen@aldergrovecap.example"), date=(2026, 9, 17, 11, 15), tz=-4,
             subject="Direct hire search - Executive Assistant (Boston)"),
    17: dict(sender=("Jordan Ellis", "jordan.ellis@northstarstaffing.example"), date=(2026, 9, 17, 8, 20), tz=-5,
             subject="need 10 warehouse associates - Reno",
             fwd=dict(sender=("Rick Alvarez", "ralvarez@ridgebackdist.example"), date=(2026, 9, 17, 8, 5),
                      note="Can we fill these by Monday?\n\nJordan")),
    18: dict(sender=("HireLedger VMS", "no-reply@hireledger.example"), date=(2026, 9, 18, 7, 45), tz=-6,
             subject="Requisition GFE-7753: Desktop Support Technician - Salt Lake City, UT"),
    19: dict(sender=("Sam Rivera", "sam.rivera@northstarstaffing.example"), date=(2026, 9, 21, 9, 14), tz=-5,
             subject="Electrical Engineer req - Phoenix hybrid",
             fwd=dict(sender=("Nora Castillo", "ncastillo@sonorangrid.example"), date=(2026, 9, 21, 8, 57),
                      note=f"Sonoran sent over their EE req, JD attached. Please start sourcing today.\n\nSam Rivera\n{NORTHSTAR}"),
             body="Hi Sam,\n\nPlease see the attached JD, need resumes by Friday.\n\nNora Castillo\nTalent Acquisition | Sonoran Grid Solutions\n",
             attach=("JD_Electrical_Engineer.pdf", "application/pdf")),
    20: dict(sender=("Owen Parker", "oparker@lakefrontbrands.example"), date=(2026, 9, 22, 13, 5), tz=-5,
             subject="Financial Analyst JD - Chicago hybrid C2H",
             body="Hi Northstar team,\n\nPlease see the attached JD, need resumes by Friday.\n\nThanks,\nOwen Parker\nFP&A Manager | Lakefront Consumer Brands\n",
             attach=("Financial_Analyst_JD.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")),
}

USC, GC, GC_EAD, H1B, H4, L2, OPT, CPT, TN = "us_citizen", "green_card", "gc_ead", "h1b", "h4_ead", "l2_ead", "opt_ead", "cpt", "tn"
# Ground truth per job, read from TEXT[n] (DOCS[n] for 19-20). v is the vertical (summary only).
# unit is the rate unit; bill is the client's bill rate; pmin/pmax the candidate's pay (or salary).
GT = {
    1: dict(slug="senior_java_developer", v="IT", title="Senior Java Developer", client="Pecanwood Financial",
            must=["Java", "Spring Boot", "PostgreSQL", "REST APIs", "JUnit"], nice=["Kafka", "AWS", "Kubernetes"],
            years=7, city="Dallas", state="TX", remote="hybrid", emp="contract", openings=2, unit="hour", bill=95, pmin=None, pmax=None, auth=[USC, GC], c2c=False),
    2: dict(slug="icu_registered_nurse", v="healthcare", title="ICU Registered Nurse", client="Magnolia Ridge Medical Center",
            must=["RN license", "ICU experience", "BLS certification", "ACLS certification"], nice=["CCRN certification", "Epic"],
            years=2, city="Atlanta", state="GA", remote="onsite", emp="contract", openings=1, unit="hour", bill=None, pmin=58, pmax=64, auth=[], c2c=None),
    3: dict(slug="senior_data_engineer", v="IT", title="Senior Data Engineer", client=None,
            must=["Python", "SQL", "Apache Spark", "Snowflake", "Apache Airflow"], nice=["dbt", "Kafka", "Terraform"],
            years=5, city=None, state=None, remote="remote", emp="contract", openings=1, unit="hour", bill=None, pmin=80, pmax=88, auth=[], c2c=None),
    4: dict(slug="forklift_operator", v="light_industrial", title="Forklift Operator", client="Halvorsen Freight Systems",
            must=["Forklift certification", "sit-down forklift", "Stand-up reach truck", "RF scanner"], nice=["Order picker", "Manhattan WMS"],
            years=1, city="Joliet", state="IL", remote="onsite", emp="contract_to_hire", openings=6, unit="hour", bill=None, pmin=20, pmax=22.5, auth=[], c2c=None),
    5: dict(slug="devops_engineer", v="IT", title="DevOps Engineer", client="Quillfeather Software",
            must=["AWS", "Terraform", "Kubernetes", "Python", "GitHub Actions"], nice=["Datadog", "Golang", "Argo CD"],
            years=6, city=None, state=None, remote="remote", emp="contract", openings=1, unit="hour", bill=110, pmin=None, pmax=None, auth=[USC, GC, GC_EAD, H1B], c2c=True),
    6: dict(slug="accounts_payable_clerk", v="office", title="Accounts Payable Clerk", client="Bristlecone Building Supply",
            must=["NetSuite", "3-way matching", "Excel", "10-key"], nice=["Concur", "Coupa"],
            years=2, city="Denver", state="CO", remote="onsite", emp="contract_to_hire", openings=1, unit=None, bill=None, pmin=None, pmax=None, auth=[], c2c=None),
    7: dict(slug="business_analyst", v="IT", title="Business Analyst", client="Piedmont Crescent Bank",
            must=["SQL", "Jira", "Confluence", "ACH payments"], nice=["SQL Server Reporting Services", "Visio", "CBAP certification"],
            years=5, city="Charlotte", state="NC", remote="hybrid", emp="contract", openings=1, unit="hour", bill=None, pmin=None, pmax=62, auth=[USC, GC], c2c=False),
    8: dict(slug="certified_nursing_assistant", v="healthcare", title="Certified Nursing Assistant", client="Heronwood Senior Living",
            must=["CNA certification", "BLS certification", "Hoyer lift"], nice=["PointClickCare", "Dementia care"],
            years=None, city="Tampa", state="FL", remote="onsite", emp="contract", openings=3, unit="hour", bill=31.5, pmin=21, pmax=23, auth=[], c2c=None),
    9: dict(slug="mechanical_design_engineer", v="engineering", title="Mechanical Design Engineer", client="Kestrel Motion Systems",
            must=["SolidWorks", "GD&T", "Tolerance stack-up analysis", "Weldment design"], nice=["FEA", "PE license", "Autodesk Inventor"],
            years=4, city="Grand Rapids", state="MI", remote="onsite", emp="direct_hire", openings=1, unit="year", bill=None, pmin=95000, pmax=115000, auth=[USC, GC, TN], c2c=None),
    10: dict(slug="salesforce_developer", v="IT", title="Salesforce Developer", client="Harborlight Nonprofit Network",
             must=["Apex", "Lightning Web Components", "SOQL", "Salesforce Platform Developer I certification"], nice=["Nonprofit Cloud", "MuleSoft", "Salesforce Platform Developer II certification"],
             years=4, city=None, state=None, remote="remote", emp="contract", openings=1, unit="hour", bill=None, pmin=65, pmax=72, auth=[USC, GC, GC_EAD, H1B, H4], c2c=True),
    11: dict(slug="medical_coder", v="healthcare", title="Medical Coder", client=None,
             must=["CPC certification", "ICD-10-CM", "CPT", "E/M coding"], nice=["Epic", "HCC risk adjustment"],
             years=3, city=None, state=None, remote="remote", emp="direct_hire", openings=1, unit="year", bill=None, pmin=58000, pmax=66000, auth=[], c2c=None),
    12: dict(slug="cnc_machinist", v="light_industrial", title="CNC Machinist", client="Ironquill Machining Co.",
             must=["CNC mill setup", "Blueprint reading", "GD&T", "Fanuc controls"], nice=["Mastercam", "5-axis machining"],
             years=3, city="Wichita", state="KS", remote="onsite", emp="contract_to_hire", openings=2, unit="hour", bill=None, pmin=27, pmax=None, auth=[], c2c=None),
    13: dict(slug="dotnet_developer", v="IT", title=".NET Developer", client="Scioto Valley Insurance Group",
             must=["C#", "ASP.NET Core", "SQL Server", "Entity Framework", "Azure DevOps"], nice=["Angular", "Azure Functions"],
             years=5, city="Columbus", state="OH", remote="hybrid", emp="contract_to_hire", openings=1, unit="hour", bill=88, pmin=None, pmax=None, auth=[USC, GC, GC_EAD], c2c=False),
    14: dict(slug="registered_nurse_med_surg", v="healthcare", title="Registered Nurse - Med/Surg", client="Alder Crest Regional Hospital",
             must=["RN license", "Med/Surg experience", "BLS", "ACLS", "NIHSS certification"], nice=["Epic", "Telemetry experience"],
             years=2, city="Sacramento", state="CA", remote="onsite", emp="contract", openings=2, unit="hour", bill=118, pmin=None, pmax=None, auth=[], c2c=None),
    15: dict(slug="qa_automation_engineer", v="IT", title="QA Automation Engineer", client="Tidewell Payments",
             must=["Selenium WebDriver", "Java", "TestNG", "REST Assured", "Jenkins"], nice=["Playwright", "Cucumber"],
             years=4, city=None, state=None, remote="remote", emp="contract", openings=2, unit=None, bill=None, pmin=None, pmax=None, auth=[USC, GC, GC_EAD, H4, L2, OPT, CPT], c2c=False),
    16: dict(slug="executive_assistant", v="office", title="Executive Assistant", client="Aldergrove Capital Partners",
             must=["Microsoft Outlook", "Microsoft PowerPoint", "Microsoft Excel", "Concur"], nice=["Asana", "Notary public commission"],
             years=5, city="Boston", state="MA", remote="onsite", emp="direct_hire", openings=1, unit="year", bill=None, pmin=78000, pmax=92000, auth=[], c2c=None),
    17: dict(slug="warehouse_associate", v="light_industrial", title="Warehouse Associate", client="Ridgeback Distribution",
             must=["RF scanner", "pallet jack", "pick and pack"], nice=["forklift certification"],
             years=None, city="Reno", state="NV", remote="onsite", emp="contract", openings=10, unit="hour", bill=None, pmin=19, pmax=21, auth=[], c2c=None),
    18: dict(slug="desktop_support_technician", v="IT", title="Desktop Support Technician", client="Granitefall Energy",
             must=["Windows 11", "Active Directory", "Microsoft 365", "ServiceNow", "CompTIA A+ certification"], nice=["Intune", "JAMF"],
             years=2, city="Salt Lake City", state="UT", remote="onsite", emp="contract", openings=2, unit="hour", bill=42, pmin=None, pmax=30, auth=[USC, GC], c2c=False),
    19: dict(slug="electrical_engineer", v="engineering", title="Electrical Engineer", client="Sonoran Grid Solutions",
             must=["AutoCAD Electrical", "Substation design", "Protective relaying", "National Electrical Code"], nice=["PE license", "ETAP", "SEL relays"],
             years=5, city="Phoenix", state="AZ", remote="hybrid", emp="direct_hire", openings=2, unit="year", bill=None, pmin=105000, pmax=128000, auth=[USC], c2c=None),
    20: dict(slug="financial_analyst", v="finance", title="Financial Analyst", client="Lakefront Consumer Brands",
             must=["Excel", "Financial modeling", "Variance analysis", "SAP"], nice=["Power BI", "Anaplan"],
             years=3, city="Chicago", state="IL", remote="hybrid", emp="contract_to_hire", openings=1, unit="hour", bill=78, pmin=52, pmax=58, auth=[USC, GC], c2c=False),
}


def file_name(n, ext=None):
    return f"j{n:02d}_{GT[n]['slug']}.{ext or ('txt' if n <= 12 else 'json')}"


def attachment_name(n):
    return file_name(n, "pdf" if EMAILS[n]["attach"][1] == "application/pdf" else "docx")


def gmail_date(dt):
    """Gmail's forwarded-message date, e.g. "Mon, Sep 14, 2026 at 8:41 AM"."""
    ampm = "AM" if dt.hour < 12 else "PM"
    return f"{dt:%a, %b} {dt.day}, {dt.year} at {dt.hour % 12 or 12}:{dt.minute:02d} {ampm}"


def build_email(n, rng):
    """SendGrid Inbound Parse form fields for job n."""
    e = EMAILS[n]
    (name, addr), subject = e["sender"], e["subject"]
    domain, body = addr.split("@")[1], e.get("body") or D.TEXT[n]
    when = datetime(*e["date"], tzinfo=timezone(timedelta(hours=e["tz"])))
    if f := e.get("fwd"):
        fname, faddr = f["sender"]
        text = (f"{f['note']}\n\n{FWD}\nFrom: {fname} <{faddr}>\nDate: {gmail_date(datetime(*f['date']))}\n"
                f"Subject: {subject}\nTo: {name} <{addr}>\n\n{body}")
        subject = f"Fwd: {subject}"
    else:
        text = body
    msg_id = f"<{rng.getrandbits(64):016x}.j{n:02d}@mail.{domain}>"
    att = e.get("attach")
    ctype = f'multipart/mixed; boundary="{rng.getrandbits(48):012x}"' if att else 'text/plain; charset="UTF-8"'
    headers = [f"Message-ID: {msg_id}", f"Date: {format_datetime(when)}", f"From: {name} <{addr}>",
               f"To: {INBOUND}", f"Subject: {subject}", "MIME-Version: 1.0", f"Content-Type: {ctype}"]
    info = {"attachment1": {"filename": att[0], "name": att[0], "type": att[1]}} if att else {}
    fields = {
        "from": f"{name} <{addr}>", "to": INBOUND, "subject": subject, "text": text, "html": "",
        "headers": "\n".join(headers),
        "envelope": json.dumps({"to": [INBOUND], "from": addr}, separators=(",", ":")),
        "SPF": "pass", "dkim": f"{{@{domain} : pass}}", "attachments": str(len(info)),
        "attachment-info": json.dumps(info),
    }
    if att:
        fields["_attachment_file"] = attachment_name(n)  # not a SendGrid field: the file to send as attachment1
    return fields


def markup(doc):
    """(kind, payload) blocks from the DOCS markup; consecutive table rows form one table."""
    out = []
    for line in doc.splitlines():
        if line.startswith("|"):
            row = [c.strip() for c in line.strip("|").split("|")]
            if out and out[-1][0] == "table":
                out[-1][1].append(row)
            else:
                out.append(("table", [row]))
        elif line.strip():
            kind = next((k for p, k in (("# ", "title"), ("## ", "h"), ("- ", "li")) if line.startswith(p)), "p")
            text = line.split(" ", 1)[1] if kind != "p" else line
            out.append(("kv", KV.fullmatch(text).groups()) if kind == "p" and KV.fullmatch(text) else (kind, text))
    return out


def render_pdf(doc, path):
    def style(name, **kw):
        return ParagraphStyle(name, **{"fontName": "Helvetica", "fontSize": 10, "leading": 13.5, **kw})
    S = dict(title=style("title", fontName="Helvetica-Bold", fontSize=18, leading=22, spaceAfter=4),
             h=style("h", fontName="Helvetica-Bold", fontSize=12, leading=15, spaceBefore=10, spaceAfter=3),
             p=style("p", spaceAfter=3), kv=style("kv"),
             li=style("li", leftIndent=14, bulletIndent=4, bulletFontName="Symbol"))  # pypdf-safe bullet
    story = []
    for kind, x in markup(doc):
        assert kind != "table", "PDF tables are not supported"
        if kind == "kv":
            story.append(Paragraph(f"<b>{escape(x[0])}:</b> {escape(x[1])}", S["kv"]))
        else:
            story.append(Paragraph(escape(x), S[kind], bulletText="•" if kind == "li" else None))
    m = 0.8 * inch
    SimpleDocTemplate(str(path), pagesize=letter, leftMargin=m, rightMargin=m, topMargin=m, bottomMargin=m,
                      title="Job Description", author="StaffPilot fixtures", invariant=1).build(story)


def render_docx(doc, path):
    d = Document()
    d.styles["Normal"].font.name, d.styles["Normal"].font.size = "Calibri", Pt(11)
    for kind, x in markup(doc):
        if kind in ("title", "h"):
            d.add_heading(x, level=0 if kind == "title" else 2)
        elif kind == "li":
            d.add_paragraph(x, style="List Bullet")
        elif kind == "kv":
            p = d.add_paragraph()
            p.add_run(f"{x[0]}: ").bold = True
            p.add_run(x[1])
        elif kind == "table":
            t = d.add_table(rows=len(x), cols=len(x[0]), style="Table Grid")
            for i, row in enumerate(x):
                for j, cell in enumerate(row):
                    t.cell(i, j).paragraphs[0].add_run(cell).bold = i == 0
        else:
            d.add_paragraph(x)
    cp, when = d.core_properties, datetime(*FIXED_TIME)
    cp.author = cp.last_modified_by = "StaffPilot fixtures"
    cp.title, cp.revision, cp.created, cp.modified = "Job Description", 1, when, when
    buf = io.BytesIO()
    d.save(buf)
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
    """The attachment's text as a parser would see it (pypdf / python-docx)."""
    if path.suffix == ".pdf":
        return "\n".join(p.extract_text() or "" for p in PdfReader(path).pages)
    return "\n".join(docx_parts(Document(path)))


def ground_truth(n):
    g = GT[n]
    return {"file": file_name(n), "kind": "paste" if n <= 12 else "email", "title": g["title"],
            "client_name": g["client"], "must_have_skills": g["must"], "nice_to_have_skills": g["nice"],
            "min_years_experience": g["years"], "city": g["city"], "state": g["state"],
            "remote_type": g["remote"], "employment_type": g["emp"], "openings": g["openings"],
            "rate_unit": g["unit"], "bill_rate": g["bill"], "pay_rate_min": g["pmin"],
            "pay_rate_max": g["pmax"], "work_auth_allowed": g["auth"], "c2c_allowed": g["c2c"]}


def norm(s):
    return re.sub(r"\s+", " ", s).strip().lower()


def appears(needle, text):
    """Case- and whitespace-insensitive match on word boundaries ("SAP" must not match "ASAP")."""
    return re.search(rf"(?<!\w){re.escape(norm(needle))}(?!\w)", norm(text)) is not None


def sanity(g):
    """Ground-truth rules that don't depend on the text."""
    f, must, nice, rates = g["file"], g["must_have_skills"], g["nice_to_have_skills"], ("bill_rate", "pay_rate_min", "pay_rate_max")
    fails = []
    def need(ok, msg):
        fails.extend([] if ok else [f"{f}: {msg}"])
    need(2 <= len(must) <= 8 and len(nice) <= 5, "must 2-8, nice 0-5")
    lowered = [s.lower() for s in must + nice]
    need(len(set(lowered)) == len(lowered), "a skill is duplicated or in both lists")
    need(g["remote_type"] in ("onsite", "hybrid", "remote"), "remote_type")
    need(g["employment_type"] in ("contract", "contract_to_hire", "direct_hire"), "employment_type")
    need((g["city"] is None) == (g["state"] is None), "city and state go together")
    need(g["state"] is None or re.fullmatch(r"[A-Z]{2}", g["state"]) is not None, "state code")
    need(g["remote_type"] != "remote" or g["city"] is None, "remote jobs here name no location")
    need(isinstance(g["openings"], int) and g["openings"] >= 1, "openings")
    need((g["rate_unit"] is None) == all(g[k] is None for k in rates), "rate_unit iff a rate")
    need(g["rate_unit"] in (None, "hour", "year"), "rate_unit")
    need(g["employment_type"] != "direct_hire" or (g["rate_unit"] == "year" and g["bill_rate"] is None
         and None not in (g["pay_rate_min"], g["pay_rate_max"])), "direct hire states a salary range")
    need(g["pay_rate_min"] is None or g["pay_rate_max"] is None or g["pay_rate_min"] <= g["pay_rate_max"], "pay range")
    auth = g["work_auth_allowed"]
    need(set(auth) <= AUTH_CODES and len(set(auth)) == len(auth), "work auth codes")
    return fails


def check_email(n, path):
    fails, e = [], json.loads(path.read_text(encoding="utf-8"))
    def need(ok, msg):
        fails.extend([] if ok else [f"{path.name}: {msg}"])
    att = "attach" in EMAILS[n]
    need(list(e) == EMAIL_KEYS + (["_attachment_file"] if att else []), f"keys {list(e)}")
    hdr = dict(line.split(": ", 1) for line in e["headers"].split("\n"))
    need("Message-ID" in hdr and "Date" in hdr, "headers need Message-ID and Date")
    sent = parsedate_to_datetime(hdr.get("Date", ""))
    need((sent.year, sent.month) == (2026, 9), "Date in September 2026")
    need(e["to"] == INBOUND and hdr.get("To") == INBOUND and "<TOKEN>" in e["envelope"], "<TOKEN> address")
    env = json.loads(e["envelope"])
    need(env == {"to": [INBOUND], "from": EMAILS[n]["sender"][1]}, "envelope")
    need(e["from"] == hdr.get("From") and e["subject"] == hdr.get("Subject"), "from/subject match headers")
    info = json.loads(e["attachment-info"])
    need(e["attachments"] == str(len(info)) == ("1" if att else "0"), "attachment count")
    if att:
        need(info["attachment1"]["filename"] == EMAILS[n]["attach"][0], "attachment filename")
        need((OUT / e["_attachment_file"]).is_file(), "attachment file exists")
        need("attached JD" in e["text"], "body points to the attachment")
    if f := EMAILS[n].get("fwd"):
        need(FWD in e["text"] and e["subject"].startswith("Fwd: "), "forward block")
        need(datetime(*f["date"]) < datetime(*EMAILS[n]["date"]), "forwarded after the original")
    return fails, e, hdr["Message-ID"]


def check(gts):
    failures, msg_ids, raw = [], [], ""
    print(ROW("file", "kind", "vertical", "#must", "#nice", "remote", "employment", "work_auth_allowed"))
    for n, g in enumerate(gts, 1):
        path = OUT / g["file"]
        failures += sanity(g)
        if n <= 12:
            text = path.read_text(encoding="utf-8")
        else:
            fails, e, msg_id = check_email(n, path)
            failures += fails
            msg_ids.append(msg_id)
            text = extract(OUT / e["_attachment_file"]) if "attach" in EMAILS[n] else e["text"]
            raw += path.read_text(encoding="utf-8")
        raw += text
        wanted = [g["title"], *filter(None, [g["client_name"]]), *g["must_have_skills"], *g["nice_to_have_skills"]]
        missing = [s for s in wanted if not appears(s, text)]
        failures += [f"{g['file']}: not in text {missing}"] if missing else []
        print(ROW(g["file"], g["kind"], GT[n]["v"], len(g["must_have_skills"]), len(g["nice_to_have_skills"]),
                  g["remote_type"], g["employment_type"], ",".join(g["work_auth_allowed"]) or "-"))
    need = [(len(set(msg_ids)) == len(msg_ids), "Message-IDs are not unique"),
            (appears("Tableau", D.TEXT[3]) and not any("tableau" in s.lower() for s in GT[3]["must"] + GT[3]["nice"]),
             "trap 1: Tableau is named in j03 but not asked for"),
            ("SQL" in GT[7]["must"] and "SQL Server Reporting Services" in GT[7]["nice"],
             "trap 2: j07 requires SQL and prefers SQL Server Reporting Services")]
    failures += [msg for ok, msg in need if not ok]
    bad = sorted({d for d in EMAIL.findall(raw) if d != "inbound.staffpilot.test" and not SAFE_DOMAIN.search(d)})
    failures += [f"non-example email domains: {bad}"] if bad else []
    return failures


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("j[0-9][0-9]_*.*"):  # files from earlier runs (names depend on the data)
        old.unlink()
    assert sorted(D.TEXT) == list(range(1, 19)) and sorted(GT) == list(range(1, 21)), "job numbering"
    rng = random.Random(20260928)
    for n in range(1, 21):
        path = OUT / file_name(n)
        if n <= 12:
            path.write_text(D.TEXT[n], encoding="utf-8", newline="\n")
            continue
        if n in DOCS:
            (render_pdf if attachment_name(n).endswith(".pdf") else render_docx)(DOCS[n], OUT / attachment_name(n))
        text = json.dumps(build_email(n, rng), indent=2, ensure_ascii=False) + "\n"
        path.write_text(text, encoding="utf-8", newline="\n")
    gts = [ground_truth(n) for n in range(1, 21)]
    text = json.dumps(gts, indent=2, ensure_ascii=False) + "\n"
    (OUT / "ground_truth.json").write_text(text, encoding="utf-8", newline="\n")  # repo is eol=lf
    failures = check(gts)
    for key, label in (("kind", "kind"), ("remote_type", "remote"), ("employment_type", "employment"), ("c2c_allowed", "c2c")):
        print(f"{label}: {dict(sorted(Counter(str(g[key]) for g in gts).items()))}")
    rates = Counter("+".join(k for k, ok in (("bill", g["bill_rate"]), ("pay", g["pay_rate_min"] or g["pay_rate_max"])) if ok)
                    or "none" for g in gts)
    print(f"vertical: {dict(sorted(Counter(g['v'] for g in GT.values()).items()))}\nrates: {dict(sorted(rates.items()))}")
    print("\n".join(f"FAIL {f}" for f in failures) or f"OK: {len(gts)} job fixtures pass")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
