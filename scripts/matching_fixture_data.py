"""Jobs, picks and the candidate helper for scripts/generate_matching_fixtures.py.

The candidates live in the matching_fixture_*.py family modules. Everything is fictional:
companies are invented, emails use example.com and phone numbers use the 555-01XX range.
The picks were written by the author of this fixture as a stand-in for a real recruiter's
review; replace them with a real review when one is available.
"""

# fmt: off
# ruff: noqa: E501


def C(key, role, name, title, city, state, auth, years, rate, *, skills, summary, jobs,
      edu=(), certs=(), status="active", opt_out=False, sms=False):
    """One candidate, compactly.

    role is "mNN pick", "mNN near" (passes the filters but is clearly weaker than every pick),
    "mNN out" (would fit but must be filtered out) or "other" (an unrelated distractor); it is
    checked by the generator and not written out. rate is (amount, "hour"|"year") or None.
    jobs are (title, company, start "YYYY-MM", end "YYYY-MM" or None, [bullets]), most recent
    first. edu are (institution, degree, field, end_year); certs are (name, issuer, year).
    opt_out is email_opt_out and sms is sms_opt_in.
    """
    return dict(key=key, role=role, name=name, title=title, city=city, state=state, auth=auth,
                years=years, rate=rate, skills=skills, summary=summary, jobs=jobs, edu=edu,
                certs=certs, status=status, opt_out=opt_out, sms=sms)


def J(key, title, must, nice, years, city, state, remote, employment, pay_max, bill, unit, auth, description):
    return dict(key=key, title=title, must_have_skills=must, nice_to_have_skills=nice,
                min_years_experience=years, city=city, state=state, remote_type=remote,
                employment_type=employment, pay_rate_max=pay_max, bill_rate=bill, rate_unit=unit,
                work_auth_allowed=auth, description=description)


USC_GC = ["us_citizen", "green_card"]

JOBS = [
J("m01", "Senior Java Developer", ["Java", "Spring Boot", "PostgreSQL", "REST APIs", "JUnit"],
  ["Kafka", "AWS", "Kubernetes"], 7, "Dallas", "TX", "hybrid", "contract", 75, None, "hour", USC_GC, """\
Senior Java Developer - Dallas, TX (hybrid, 3 days a week onsite)
12-month contract on W2, pay up to $75/hr. US citizens and green card holders only.

Our client, a Dallas mortgage servicer, is rebuilding the services behind borrower payments, escrow and payoff quotes. You will join a Scrum team of eight engineers and take features from design through production support.

What you will do:
- Design and build Spring Boot microservices in Java 17
- Build and document the REST APIs used by the borrower portal and call center tools
- Design schemas and tune queries in PostgreSQL
- Write unit and integration tests with JUnit and review teammates' code
- Share the production support rotation

Must have: 7+ years of professional Java development; Java, Spring Boot, PostgreSQL, REST APIs and JUnit.

Nice to have: Kafka for event streaming, AWS (ECS, RDS and S3) and Kubernetes."""),
J("m02", "ICU Registered Nurse", ["RN license", "ICU experience", "BLS certification", "ACLS certification"],
  ["CCRN certification", "Epic"], 2, "Atlanta", "GA", "onsite", "contract", 64, None, "hour", [], """\
ICU Registered Nurse - Atlanta, GA (onsite)
13-week contract, 3 x 12-hour night shifts, pay up to $64/hr.

A 480-bed Level I trauma center in Atlanta needs an ICU Registered Nurse for its 24-bed medical ICU. All shifts are worked onsite at the main campus. Nurses care for one or two critically ill adults per shift, including ventilated patients and patients on vasoactive drips, and work closely with intensivists, respiratory therapists and pharmacists.

Requirements:
- Active Georgia or multistate compact RN license
- 2+ years of recent ICU experience in an adult ICU
- BLS certification from the American Heart Association
- ACLS certification from the American Heart Association

Preferred:
- CCRN certification
- Charting experience in Epic

Start date is October 19, 2026. Contract nurses complete a two-shift orientation before taking a full assignment. Local nurses and nurses willing to relocate for the contract are both welcome."""),
J("m03", "Senior Data Engineer", ["Python", "SQL", "Apache Spark", "Snowflake", "Apache Airflow"],
  ["dbt", "Kafka", "Terraform"], 5, None, None, "remote", "contract", 88, None, "hour", [], """\
Senior Data Engineer - Remote (US)
6-month contract with a likely extension, pay up to $88/hr.

Our client, a national specialty retailer, is rebuilding its customer data platform to bring online and in-store sales together. You will design and run the batch and streaming pipelines that feed marketing, finance and merchandising analytics.

What you will do:
- Build pipelines in Python and SQL that load 2-3 TB of new data a day
- Process large data sets with Apache Spark
- Model and tune data in Snowflake, including warehouse sizing and cost control
- Schedule and monitor jobs as Apache Airflow DAGs with SLA alerts
- Work with analysts on data contracts and quality checks

Must have: 5+ years in data engineering; Python, SQL, Apache Spark, Snowflake and Apache Airflow.

Nice to have: dbt for transformations, Kafka for streaming ingestion and Terraform for infrastructure as code.

The team works US Central hours with core overlap from 10:00 to 3:00."""),
J("m04", "Forklift Operator", ["Forklift certification", "Sit-down forklift", "Stand-up reach truck", "RF scanner"],
  ["Order picker", "Manhattan WMS"], 1, "Joliet", "IL", "onsite", "contract_to_hire", 22.5, None, "hour", [], """\
Forklift Operator - Joliet, IL (onsite)
Contract-to-hire, 2nd shift (2:00 PM - 10:30 PM, Monday to Friday), pay up to $22.50/hr. Operators convert to full-time after 90 days with good attendance.

A third-party logistics warehouse in Joliet that ships home goods to retail stores needs forklift operators for second shift. Operators unload trailers, put away pallets to high racking, replenish pick locations and load outbound trailers.

Requirements:
- 1+ year of warehouse forklift experience
- Current forklift certification (we recertify on site during orientation)
- Experience driving a sit-down forklift to load and unload trailers
- Experience running a stand-up reach truck in racking up to 30 feet
- Comfortable using an RF scanner for putaway, picks and cycle counts

Nice to have:
- Experience on an order picker
- Manhattan WMS

Steel-toe shoes are required. Candidates must pass a background check and drug screen before starting."""),
J("m05", "DevOps Engineer", ["AWS", "Terraform", "Kubernetes", "Python", "GitHub Actions"],
  ["Datadog", "Golang", "Argo CD"], 6, None, None, "remote", "contract", None, 110, "hour",
  ["us_citizen", "green_card", "gc_ead", "h1b"], """\
DevOps Engineer - Remote (US)
12-month contract, bill rate $110/hr. US citizens, green card holders, GC EAD holders and H-1B transfers are welcome.

A B2B software company is moving its product from a handful of EC2 servers to a container platform. You will build the infrastructure and delivery pipelines and help five product teams move their services over.

What you will do:
- Build and run AWS infrastructure (VPC, EKS, RDS and IAM) as code with Terraform
- Run Kubernetes clusters, including upgrades, autoscaling and access control
- Build CI/CD pipelines and reusable workflow templates in GitHub Actions
- Write Python tooling for deployments and routine operations
- Take part in the on-call rotation

Must have: 6+ years in DevOps or infrastructure engineering; AWS, Terraform, Kubernetes, Python and GitHub Actions.

Nice to have: Datadog for monitoring, Golang for internal tools and Argo CD for GitOps deployments."""),
J("m06", "Accounts Payable Clerk", ["NetSuite", "3-way matching", "Excel", "10-key"],
  ["Concur", "Coupa"], 2, "Denver", "CO", "onsite", "contract", 30, None, "hour", [], """\
Accounts Payable Clerk - Denver, CO (onsite)
6-month contract, Monday to Friday 8:00 to 4:30, pay up to $30/hr.

A building supply distributor with 14 branches is adding an Accounts Payable Clerk to its Denver finance team for its busy season. You will process a high volume of vendor invoices and help keep the monthly close on schedule.

Responsibilities:
- Enter and code 300+ vendor invoices a week in NetSuite
- Perform 3-way matching of purchase orders, receiving records and invoices, and resolve exceptions with buyers and branches
- Reconcile vendor statements and answer vendor calls and emails
- Prepare the weekly check and ACH payment runs
- Build aging and exception reports in Excel

Requirements:
- 2+ years of accounts payable experience
- NetSuite
- 3-way matching
- Excel (VLOOKUP and pivot tables)
- 10-key by touch

Nice to have: Concur for employee expenses and Coupa for purchasing.

This role is fully onsite at the Denver office."""),
J("m07", "Medical Coder", ["CPC certification", "ICD-10-CM", "CPT", "E/M coding"],
  ["Epic", "HCC risk adjustment"], 3, None, None, "remote", "direct_hire", 66000, None, "year", [], """\
Medical Coder - Remote (US)
Direct hire, full-time, salary up to $66,000 per year plus benefits.

A multi-specialty physician group with 60 providers is hiring a remote Medical Coder for its professional coding team. You will code office visits and minor procedures for primary care, cardiology and orthopedics from provider documentation.

Responsibilities:
- Assign ICD-10-CM diagnosis codes and CPT procedure codes to professional claims
- Apply E/M coding guidelines to select visit levels for new and established patients
- Query providers when documentation does not support the code
- Work coding-related denials and claim edits
- Meet productivity targets and 95% accuracy on quarterly audits

Requirements:
- 3+ years of professional-fee coding experience
- CPC certification from AAPC
- ICD-10-CM, CPT and E/M coding

Preferred:
- Coding in Epic
- HCC risk adjustment experience

Coders work US Eastern business hours with flexible start times. A home office with a secure internet connection is required."""),
J("m08", "CNC Machinist", ["CNC mill setup", "Blueprint reading", "GD&T", "Fanuc controls"],
  ["Mastercam", "5-axis machining"], 3, "Wichita", "KS", "onsite", "direct_hire", 32, None, "hour", [], """\
CNC Machinist - Wichita, KS (onsite)
Direct hire, full-time, 1st shift (6:00 AM - 2:30 PM), pay up to $32/hr plus overtime and benefits.

An aerospace machine shop in Wichita is hiring an experienced CNC Machinist to set up and run vertical machining centers that make aluminum and titanium parts for aircraft structures.

Responsibilities:
- Perform CNC mill setup: load programs, set work offsets and tool lengths, and prove out new jobs
- Run production and inspect parts to the print
- Adjust offsets and make minor program edits at the machine
- Complete first article inspections and keep records for AS9100 audits

Requirements:
- 3+ years of CNC machining, including your own setups
- Blueprint reading
- GD&T
- Fanuc controls

Nice to have:
- Mastercam programming
- 5-axis machining experience

The shop runs Fanuc-controlled Doosan vertical mills and one 5-axis cell. Machinists stand for a full shift and lift up to 50 pounds."""),
J("m09", "QA Automation Engineer", ["Selenium WebDriver", "Java", "TestNG", "REST Assured", "Jenkins"],
  ["Playwright", "Cucumber"], 4, None, None, "remote", "contract", 70, None, "hour",
  ["us_citizen", "green_card", "gc_ead", "h4_ead", "l2_ead"], """\
QA Automation Engineer - Remote (US)
9-month contract, pay up to $70/hr. Open to US citizens, green card holders and GC EAD, H4 EAD and L2 EAD holders. No sponsorship.

A payments company is growing its test automation team as it moves to releases every two weeks. You will build and maintain automated UI and API tests and keep the regression suite fast and reliable.

What you will do:
- Build UI tests in Java with Selenium WebDriver and TestNG
- Build API tests with REST Assured for payment and account services
- Run the suites in Jenkins on every merge and triage failures with developers
- Review test coverage with product owners before each release

Must have: 4+ years in test automation; Selenium WebDriver, Java, TestNG, REST Assured and Jenkins.

Nice to have: Playwright for the new merchant portal and Cucumber for behavior-driven tests.

The team works across US time zones with a daily standup at 10:00 Eastern."""),
J("m10", "Certified Nursing Assistant", ["CNA certification", "BLS certification", "Hoyer lift"],
  ["PointClickCare", "Dementia care"], None, "Tampa", "FL", "onsite", "contract", 23, None, "hour", [], """\
Certified Nursing Assistant - Tampa, FL (onsite)
13-week contract, day and evening shifts, pay up to $23/hr.

A 120-bed skilled nursing and memory care community in Tampa needs Certified Nursing Assistants to cover open shifts. CNAs care for 10-12 residents per shift and help with bathing, dressing, eating, toileting and moving safely.

Requirements:
- Active Florida CNA certification
- Current BLS certification
- Experience with safe resident transfers using a Hoyer lift

Nice to have:
- PointClickCare charting
- Dementia care experience in a memory care unit

Responsibilities:
- Provide daily care and record vital signs and intake
- Reposition residents and assist with transfers using mechanical lifts
- Chart care and report changes in condition to the charge nurse
- Support residents living with dementia with patience and calm redirection

Scrubs and closed-toe shoes are required. Orientation is two shifts with a preceptor."""),
]

# Best first. Written by the fixture author as a stand-in for a recruiter's review.
PICKS = {
    "m01": (["c034", "c056", "c012", "c078", "c100"],
            "c034 has every must-have plus Kafka, AWS and Kubernetes and 11 years; c056 is nearly as strong (lists AWS and Kubernetes as Amazon Web Services and K8s). c012 and c078 are solid mid-seniors (c078's work authorization is unknown and JUnit shows only in a bullet); c100 has no PostgreSQL and asks slightly above the pay max."),
    "m02": (["c046", "c002", "c068", "c090", "c035"],
            "c046 is a 10-year CCRN ICU nurse in Atlanta with Epic; c002 and c068 have every requirement with less experience and no CCRN. c090's ICU time shows only in the work history, and c035 meets the 2-year minimum with no Epic or CCRN."),
    "m03": (["c025", "c058", "c003", "c080", "c102"],
            "c025 has all five must-haves plus dbt, Kafka and Terraform over 10 years; c058 is a close second with Kafka and Terraform. c003 and c080 cover the must-haves (c080 names Airflow only in a bullet); c102 is strong on Spark and Airflow but has never used Snowflake."),
    "m04": (["c048", "c004", "c070", "c026", "c092"],
            "c048 is a Joliet lead operator with every must-have plus order picker and Manhattan WMS; c004 is close with 5 years and order picker. c070 and c026 cover the must-haves under other names or only in bullets; c092 has 1.5 years and no RF scanner work."),
    "m05": (["c027", "c049", "c005", "c082", "c093"],
            "c027 has all five must-haves and all three nice-to-haves over 10 years; c049 adds Datadog to the must-haves. c005 and c082 have the must-haves under other names or in a bullet; c093 has no Terraform (CloudFormation instead) and unknown work authorization."),
    "m06": (["c017", "c072", "c028", "c094", "c050"],
            "c017 is an 8-year Denver AP specialist with every must-have plus Concur and Coupa; c072 is close with Coupa. c028 has the must-haves under other names, c094 has only about a year on NetSuite, and c050 is at the 2-year minimum with 3-way matching only in a bullet."),
    "m07": (["c062", "c007", "c095", "c029", "c106"],
            "c062 is a 9-year CPC with HCC and Epic; c007 has all must-haves plus Epic and c095 all must-haves plus HCC. c029 lists the must-haves under other names; c106 meets the 3-year minimum and shows CPC and E/M only in certifications and bullets."),
    "m08": (["c030", "c052", "c008", "c074", "c107"],
            "c030 is a 12-year Wichita lead machinist with every must-have plus Mastercam and 5-axis; c052 is close with Mastercam. c008 and c074 cover the must-haves (c074 shows GD&T only in a bullet); c107 meets the minimum but has run Haas controls, not Fanuc."),
    "m09": (["c031", "c053", "c009", "c075", "c108"],
            "c031 is a 9-year SDET with every must-have plus Playwright and Cucumber; c053 has all must-haves plus Cucumber. c009 lists them as Selenium and RestAssured, c075 has fewer years, and c108 is at the 4-year minimum with Postman instead of REST Assured."),
    "m10": (["c054", "c010", "c076", "c032", "c109"],
            "c054 is a 9-year Tampa CNA with every must-have plus PointClickCare and dementia care; c010 is close with PointClickCare. c076 and c032 cover the must-haves under other names (c032's Hoyer work is only in a bullet); c109 has every must-have but only six months' experience."),
}
