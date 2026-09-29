"""Labelled vendor requirement emails: the BS1 splitting fixture set.

Each case says how many requirements the email holds (and their titles), or why the adapter
skips it. The emails are made up but follow the shapes bench teams receive: labelled fields,
numbered lists, separators, HTML tables, forwards, replies, auto-replies and bounces.
scripts/load_test_inbox.py loads the same messages into a real test mailbox.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.utils import format_datetime

SIGNATURE = """Thanks & Regards,
Priya Sharma
Technical Recruiter | Brightpath IT Solutions
Title: Senior Recruiter
Phone: (469) 555-0142
Email: priya@brightpath-it.example.com"""

DISCLAIMER = (
    "This email and any attachments are confidential and intended solely for the addressee. "
    "If you are not the intended recipient, please delete it."
)


@dataclass(frozen=True)
class Case:
    name: str
    subject: str
    text: str = ""
    html: str | None = None
    sender: str = "Priya Sharma <priya@brightpath-it.example.com>"
    titles: list[str | None] = field(default_factory=list)
    skip: str | None = None
    headers: dict[str, str] = field(default_factory=dict)
    # Text each part must contain (index -> snippets); and text no part may contain.
    contains: dict[int, list[str]] = field(default_factory=dict)
    excludes: list[str] = field(default_factory=list)


CASES = [
    Case(
        "single_labelled",
        "Urgent Requirement: Java Developer - Dallas, TX (C2C)",
        """Hi Partner,

Please find the requirement below and share your consultant's resume.

Job Title: Java Developer
Location: Dallas, TX (Hybrid)
Duration: 12 Months
Rate: $65/hr C2C
Visa: H1B, GC, USC

Must have: Java 17, Spring Boot, Kafka, AWS.

Responsibilities:
1. Design and build REST APIs.
2. Work with the platform team on Kafka streaming.
3. Write unit and integration tests.

"""
        + SIGNATURE,
        titles=["Java Developer"],
        contains={0: ["Spring Boot", "Priya Sharma"]},
    ),
    Case(
        "single_unlabelled",
        "Need: Senior Python Developer | Remote | C2C",
        """Hello,

We have an immediate need for a Senior Python Developer with 10+ years of experience,
Django and FastAPI, and strong AWS skills. Remote role, 6+ months contract, C2C is fine.
Please send resumes with rate and visa status.

Regards,
Mark Lee
Apex Staffing Group""",
        sender="Mark Lee <mark@apexstaffing.example.com>",
        titles=[None],
    ),
    Case(
        "fields_three",
        "3 Hot Requirements - C2C",
        """Hi,

Below are our current C2C requirements. Please reply with resumes.

Job Title: Salesforce Developer
Location: Charlotte, NC
Duration: 6 Months
Rate: $70/hr

Job Title: Data Engineer (Snowflake)
Location: Remote
Duration: 12 Months
Rate: $75/hr

Job Title: Scrum Master
Location: Austin, TX (Onsite)
Duration: 6+ Months
Rate: $60/hr

"""
        + SIGNATURE,
        titles=["Salesforce Developer", "Data Engineer (Snowflake)", "Scrum Master"],
        contains={
            0: ["Charlotte, NC", "Below are our current C2C requirements", "Priya Sharma"],
            1: ["Snowflake", "Remote", "Priya Sharma"],
            2: ["Austin, TX", "Priya Sharma"],
        },
        excludes=[],
    ),
    Case(
        "fields_with_job_id_first",
        "Requirements from Nexus Tech",
        """Hello team,

Job ID: NX-101
Job Title: .NET Developer
Location: Columbus, OH
Duration: 12 Months
Skills: C#, .NET Core, Azure

Job ID: NX-102
Job Title: QA Automation Engineer
Location: Remote
Duration: 6 Months
Skills: Selenium, Java, API testing

Thanks,
Ravi
Nexus Tech Inc""",
        sender="Ravi Kumar <ravi@nexustech.example.com>",
        titles=[".NET Developer", "QA Automation Engineer"],
        contains={1: ["Job ID: NX-102", "Selenium"]},
    ),
    Case(
        "numbered_parens",
        "Multiple C2C openings",
        """Hi All,

1) Java Developer - Dallas, TX
Duration: 12 Months
Skills: Java, Spring, Microservices
Rate: $62/hr C2C

2) React Developer - Remote
Duration: 6 Months
Skills: React, TypeScript, Redux
Rate: $58/hr C2C

3) DevOps Engineer - Atlanta, GA
Duration: 12 Months
Skills: Terraform, Kubernetes, AWS
Rate: $68/hr C2C

"""
        + SIGNATURE,
        titles=[
            "Java Developer - Dallas, TX",
            "React Developer - Remote",
            "DevOps Engineer - Atlanta, GA",
        ],
    ),
    Case(
        "requirement_labels",
        "Two requirements - Chicago",
        """Hi,

Requirement 1
Salesforce Administrator
Location: Chicago, IL
Duration: 6 Months
Experience: 8+ years with Sales Cloud

Requirement 2
Business Analyst (Banking)
Location: Chicago, IL
Duration: 12 Months
Experience: 10+ years, banking domain

Regards,
Anita""",
        sender="Anita Rao <anita@summitsoft.example.com>",
        titles=["Salesforce Administrator", "Business Analyst (Banking)"],
    ),
    Case(
        "req_hash_labels",
        "Req list for this week",
        """Req #1: Data Engineer
Location: Remote
Must have: Spark, Databricks, Python
Duration: 12 months

Req #2: Power BI Developer
Location: Plano, TX
Must have: Power BI, DAX, SQL
Duration: 6 months

Thanks""",
        sender="Recruiting <reqs@vertexsys.example.com>",
        titles=["Data Engineer", "Power BI Developer"],
    ),
    Case(
        "separators",
        "Openings - AWS / Azure",
        """Good morning,

Please review the openings below.

==============================
Sr. DevOps Engineer (AWS)
Location: Remote
Duration: 12 Months, C2C
Need strong Terraform and EKS experience.
==============================
Azure Cloud Architect
Location: Houston, TX
Duration: 6 Months, C2C
Azure landing zones, networking, security.
==============================

Best regards,
Kevin
Cloudline Partners""",
        sender="Kevin Brown <kevin@cloudline.example.com>",
        titles=["Sr. DevOps Engineer (AWS)", "Azure Cloud Architect"],
        contains={1: ["Houston, TX", "Please review the openings below", "Cloudline Partners"]},
    ),
    Case(
        "html_table",
        "Hot list of requirements",
        html="""<html><body><p>Hi Partners,</p><p>Please find our open C2C requirements:</p>
<table border="1"><tr><th>Job Title</th><th>Location</th><th>Duration</th><th>Rate</th></tr>
<tr><td>Java Full Stack Developer</td><td>Irving, TX</td><td>12 Months</td><td>$64/hr</td></tr>
<tr><td>Oracle DBA</td><td>Remote</td><td>6 Months</td><td>$70/hr</td></tr>
<tr><td>ServiceNow Developer</td><td>Richmond, VA</td><td>12 Months</td><td>$66/hr</td></tr>
<tr><td>Tableau Developer</td><td>Remote</td><td>6 Months</td><td>$55/hr</td></tr>
</table><p>Thanks &amp; Regards,<br>Sonia<br>Keystone Consulting</p></body></html>""",
        sender="Sonia Patel <sonia@keystone.example.com>",
        titles=[
            "Java Full Stack Developer",
            "Oracle DBA",
            "ServiceNow Developer",
            "Tableau Developer",
        ],
        contains={1: ["Location: Remote", "Rate: $70/hr", "Keystone Consulting"]},
    ),
    Case(
        "html_kv_tables",
        "2 requirements",
        html="""<html><body><p>Hello,</p>
<table><tr><td>Job Title:</td><td>SAP FICO Consultant</td></tr>
<tr><td>Location:</td><td>Remote</td></tr><tr><td>Duration:</td><td>12 Months</td></tr></table>
<br><table><tr><td>Job Title:</td><td>Workday HCM Analyst</td></tr>
<tr><td>Location:</td><td>Boston, MA</td></tr><tr><td>Duration:</td><td>6 Months</td></tr></table>
<p>Regards,<br>Tom</p></body></html>""",
        sender="Tom Allen <tom@erpstaff.example.com>",
        titles=["SAP FICO Consultant", "Workday HCM Analyst"],
    ),
    Case(
        "html_single",
        "Requirement: Mainframe Developer | Phoenix, AZ",
        html="""<html><body><p>Hi,</p><p><b>Job Title:</b> Mainframe Developer</p>
<p><b>Location:</b> Phoenix, AZ (Onsite)</p><p><b>Duration:</b> 12 Months</p>
<p>COBOL, JCL, DB2, CICS. 10+ years required.</p><p>Thanks,<br>Leo</p></body></html>""",
        sender="Leo Martin <leo@legacysys.example.com>",
        titles=["Mainframe Developer"],
        contains={0: ["COBOL, JCL"]},
    ),
    Case(
        "forwarded",
        "FW: Requirement - QA Automation Engineer",
        """Please see below and share profiles.

-----Original Message-----
From: Client Desk <desk@primevendor.example.com>
Sent: Monday, September 28, 2026 9:12 AM
To: Priya Sharma <priya@brightpath-it.example.com>
Subject: Requirement - QA Automation Engineer

Job Title: QA Automation Engineer
Location: Remote
Duration: 6 Months
Skills: Cypress, Playwright, JavaScript""",
        titles=["QA Automation Engineer"],
        contains={0: ["Playwright", "Please see below"]},
        excludes=["Sent: Monday"],
    ),
    Case(
        "outlook_forward_multi",
        "FW: New requirements",
        """FYI - please work on these.

From: Accounts Team <accounts@primevendor.example.com>
Sent: Tuesday, September 29, 2026 8:03 AM
To: Bench Team <bench@brightpath-it.example.com>
Subject: New requirements

Position: Informatica Developer
Location: Minneapolis, MN
Duration: 12 Months

Position: Snowflake Architect
Location: Remote
Duration: 12 Months
""",
        titles=["Informatica Developer", "Snowflake Architect"],
        excludes=["Sent: Tuesday"],
    ),
    Case(
        "reply_quoted",
        "RE: Java Developer - Dallas",
        """Hi Priya,

The client has also opened a Senior Java Developer role in the same team. It needs 12+
years, Java 17, Spring Boot and AWS, and is hybrid in Dallas, TX for 12 months at $70/hr
C2C. Please share your best consultants for this one too; interviews start this week.

On Mon, Sep 28, 2026 at 10:00 AM Mark Lee <mark@apexstaffing.example.com> wrote:
> Job Title: Java Developer
> Location: Dallas, TX""",
        sender="Mark Lee <mark@apexstaffing.example.com>",
        titles=[None],
        excludes=["> Job Title", "wrote:"],
    ),
    Case(
        "responsibilities_numbered",
        "Requirement: Site Reliability Engineer",
        """Title: Site Reliability Engineer
Location: Seattle, WA
Duration: 12 Months

Responsibilities:
1. Own the on-call rotation and incident reviews.
2. Build observability with Prometheus and Grafana.
3. Automate deployments with Argo CD.

Thanks""",
        sender="Nina Wu <nina@cascadeit.example.com>",
        titles=["Site Reliability Engineer"],
    ),
    Case(
        "signature_title",
        "Java Lead - Remote",
        """Title: Java Lead
Location: Remote
Duration: 12 Months
Need 12+ years with Java and team leadership.

Regards,
Sam Jones
Title: Senior Recruiter
Orbit Staffing""",
        sender="Sam Jones <sam@orbitstaffing.example.com>",
        titles=["Java Lead"],
    ),
    Case(
        "auto_reply",
        "Automatic reply: Java Developer - Dallas",
        "I am out of the office until Monday with limited access to email.",
        headers={"Auto-Submitted": "auto-replied"},
        skip="auto_reply",
    ),
    Case(
        "bounce",
        "Undeliverable: Requirements",
        "Delivery has failed to these recipients or groups.",
        sender="Mail Delivery System <mailer-daemon@mail.example.com>",
        skip="bounce",
    ),
    Case("empty", "Requirement", "   ", skip="empty"),
    Case(
        "hotlist_single_lines",
        "Our available consultants - hotlist",
        """Hi,

Please find our available consultants:

1. Java Developer - 10 yrs - H1B - Dallas, TX
2. Python Developer - 8 yrs - GC - Remote
3. DevOps Engineer - 9 yrs - H1B - Open to relocate

Regards,
Bench Sales Team""",
        sender="Bench Team <bench@starconsult.example.com>",
        titles=[None],
    ),
    Case(
        "title_and_position_fields",
        "Requirement - ETL Developer",
        """Job Title: ETL Developer
Position: Contract
Location: Newark, NJ
Duration: 6 Months
Informatica PowerCenter and Oracle PL/SQL.""",
        sender="Ann Lee <ann@tristate.example.com>",
        titles=["ETL Developer"],
    ),
    Case(
        "two_with_disclaimer",
        "2 Requirements (C2C)",
        """Hi,

Role: Kafka Engineer
Location: Remote
Duration: 12 Months
Rate: $72/hr C2C

Role: Golang Developer
Location: San Jose, CA
Duration: 6 Months
Rate: $75/hr C2C

Thanks
Arjun

"""
        + DISCLAIMER,
        sender="Arjun Mehta <arjun@westcoastit.example.com>",
        titles=["Kafka Engineer", "Golang Developer"],
        contains={0: ["intended solely for the addressee"]},
    ),
    Case(
        "numbered_dots",
        "Healthcare requirements",
        """Hello,

1. Business Analyst (Healthcare)
Location: Nashville, TN
Duration: 6 Months
Must have: Epic, claims processing.

2. Epic Analyst
Location: Remote
Duration: 12 Months
Must have: Epic Cadence certification.

Thanks""",
        sender="Grace Kim <grace@medtalent.example.com>",
        titles=["Business Analyst (Healthcare)", "Epic Analyst"],
    ),
    Case(
        "position_labels",
        "Openings for Friday",
        """Position 1:
Network Engineer
Location: Denver, CO
Duration: 6 Months
Cisco, Palo Alto, SD-WAN

Position 2:
Linux Administrator
Location: Remote
Duration: 12 Months
RHEL, Ansible, shell scripting

Regards""",
        sender="Omar Ali <omar@rockynet.example.com>",
        titles=["Network Engineer", "Linux Administrator"],
    ),
]

BASE_TIME = datetime(2026, 9, 29, 8, 0, tzinfo=UTC)


def build(case: Case, index: int = 0, *, to: str = "bench@agency.example.com") -> bytes:
    message = EmailMessage()
    message["From"] = case.sender
    message["To"] = to
    message["Subject"] = case.subject
    message["Date"] = format_datetime(BASE_TIME + timedelta(minutes=index))
    message["Message-ID"] = f"<{case.name}.{index}@fixtures.staffpilot.example.com>"
    for name, value in case.headers.items():
        message[name] = value
    if case.html is not None:
        message.set_content("")
        message.add_alternative(case.html, subtype="html")
        # A text part left empty on purpose: the HTML is the only content.
        message.get_payload()[0].set_content(" ")
    else:
        message.set_content(case.text)
    return message.as_bytes()


def expected_postings() -> int:
    return sum(len(case.titles) for case in CASES if case.skip is None)
