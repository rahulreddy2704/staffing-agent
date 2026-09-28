"""Job order texts for scripts/generate_job_fixtures.py (the ground truth lives there).

TEXT[n] is what the parser reads for job n: the pasted JD (1-12) or the client's part of the
email body (13-18). Everything is fictional: companies are invented and every address uses an
.example domain.
"""
# ruff: noqa: E501

TEXT = {
1: """\
REQUISITION DETAILS
Req ID: PWF-4471
Job Title: Senior Java Developer
Client: Pecanwood Financial
Location: Dallas, TX
Work Arrangement: Hybrid - 3 days onsite per week
Assignment Type: Contract
Duration: 12+ months
Positions: 2
Bill Rate: $95.00/hr (max)
Experience: 7+ years
Work Authorization: USC/GC only
Tax Terms: W2 only, no C2C

Description:
Pecanwood Financial is modernizing its loan servicing platform and needs two senior engineers to build and support the services behind borrower payments, escrow and payoff quotes. You will join a Scrum team of eight and report to the Director of Servicing Technology.

Responsibilities:
- Design, build and maintain services for loan servicing workflows
- Take part in code reviews, sprint planning and the production support rotation

Required Skills:
- Java
- Spring Boot
- PostgreSQL
- REST APIs
- JUnit

Nice to Have:
- Kafka
- AWS
- Kubernetes
""",
2: """\
ICU Registered Nurse
Magnolia Ridge Medical Center - Atlanta, GA
13-week contract | Onsite | Night shift

Magnolia Ridge Medical Center, a 480-bed Level I trauma center, is seeking an ICU Registered Nurse for a 13-week contract in its 24-bed Medical ICU. This is an onsite position; all shifts are worked at the main Atlanta campus.

Schedule: 3 x 12-hour night shifts per week (7:00 PM - 7:00 AM)
Start date: October 19, 2026
Pay: $58.00 - $64.00 per hour, based on experience

Responsibilities
- Provide direct care to critically ill adult patients
- Work with intensivists, respiratory therapists and pharmacists on daily care plans

Required Qualifications
- Active Georgia RN license or multistate compact RN license
- 2+ years of recent ICU experience
- BLS certification (American Heart Association)
- ACLS certification (American Heart Association)

Preferred Qualifications
- CCRN certification
- Epic charting experience
""",
3: """\
Job Title: Senior Data Engineer
Client: Confidential
Location: Remote (US)
Type: Contract
Duration: 6 months, likely extension
Pay Rate: $80 - $88/hr
Experience: 5+ years

About the role
Our confidential client, a national specialty retailer, is rebuilding its customer data platform to bring online and in-store sales data together. You will design and run the pipelines that feed marketing, finance and merchandising analytics. Day to day you will work alongside the client's Tableau team, who build the executive dashboards, to make sure the data they rely on is accurate and on time.

Responsibilities
- Build and maintain batch and streaming data pipelines
- Model curated data sets for analytics and reporting
- Set up data quality checks and alerting

Required Qualifications
- Python
- SQL
- Apache Spark
- Snowflake
- Apache Airflow

Preferred Qualifications
- dbt
- Kafka
- Terraform
""",
4: """\
Forklift Operator
Halvorsen Freight Systems - Joliet, IL
Onsite | 2nd shift | Temp-to-hire

Openings: 6
Schedule: Monday-Friday, 2:00 PM - 10:30 PM, overtime as needed
Pay: $20.00 - $22.50/hr
Temp-to-hire: eligible for hire after 520 hours worked

What you'll do:
- Load and unload trailers at a busy cross-dock
- Move pallets between receiving, storage and shipping lanes

Must have:
- Forklift certification
- 1+ year of sit-down forklift experience
- Stand-up reach truck
- RF scanner

Nice to have:
- Order picker
- Manhattan WMS

Physical requirements: able to lift up to 50 lbs repeatedly and stand for a full shift.
All offers are contingent on a background check and drug screen.
""",
5: """\
Position: DevOps Engineer
Company: Quillfeather Software
Work model: 100% remote (US-based candidates only)
Engagement: Contract, 12+ months
Bill rate: $110/hr
Work authorization: USC, GC, GC EAD and H1B (transfer OK)
C2C: OK

Quillfeather Software builds scheduling software used by 3,000 clinics. The platform team is moving its last services off virtual machines and needs a hands-on DevOps Engineer to own infrastructure as code, deployment pipelines and observability.

Total experience: 6+ years

SKILLS MATRIX
+----------------+-----------+-------+
| Skill          | Priority  | Years |
+----------------+-----------+-------+
| AWS            | Required  | 4+    |
| Terraform      | Required  | 3+    |
| Kubernetes     | Required  | 3+    |
| Python         | Required  | 3+    |
| GitHub Actions | Required  | 2+    |
| Datadog        | Preferred | -     |
| Golang         | Preferred | -     |
| Argo CD        | Preferred | -     |
+----------------+-----------+-------+
""",
6: """\
Accounts Payable Clerk
Bristlecone Building Supply | Denver, CO
Onsite, Monday-Friday 8:00 AM - 4:30 PM
Contract-to-hire: 3-month contract, then conversion to a full-time employee

Bristlecone Building Supply is looking for an Accounts Payable Clerk to join its corporate finance team. You will process a high volume of vendor invoices for 14 branch locations and help the team close the books each month.

Responsibilities
• Enter and match 300+ vendor invoices per week
• Process check, ACH and wire payments
• Reconcile vendor statements and resolve discrepancies

Experience: 2+ years in an accounts payable role

Required skills
• NetSuite
• 3-way matching
• Excel (VLOOKUP, pivot tables)
• 10-key by touch

Preferred skills
• Concur
• Coupa
""",
7: """\
Job Title: Business Analyst
Client: Piedmont Crescent Bank
Team: Treasury Services
Location: Hybrid - 3 days onsite in Charlotte, NC
Duration: 6-month contract, likely extension
Pay rate: up to $62/hr
Experience: 5+ years
Work authorization: USC/GC only
No C2C

Overview
Piedmont Crescent Bank's Treasury Services group is replacing its wire and ACH payment platform. We need a Business Analyst who can work between treasury operations and the development team, turning business needs into clear, testable requirements.

Responsibilities
- Lead requirements workshops with treasury operations staff
- Write user stories with clear acceptance criteria
- Plan UAT cycles, triage defects and support release sign-off

Required Qualifications
- Strong SQL skills for data analysis and validation
- Hands-on experience with Jira
- Confluence
- Working knowledge of ACH payments
- Excellent written and verbal communication

Preferred Qualifications
- SQL Server Reporting Services (SSRS)
- Visio
- CBAP certification
""",
8: """\
*** NEW REQUISITION ***
Req #: HW-22817
Title: Certified Nursing Assistant
Client: Heronwood Senior Living
Facility: Heronwood Senior Living - Tampa, FL
Work Setting: Onsite (skilled nursing facility)
Assignment Type: Contract
Duration: 8 weeks
Shift: Days, 6:45 AM - 3:15 PM, every other weekend
Positions: 3
Bill Rate: $31.50/hr
Pay Rate: $21.00 - $23.00/hr

Job Summary:
Provide direct care to residents of a 120-bed skilled nursing facility: bathing, dressing, feeding, repositioning and safe transfers. Record vital signs and daily care notes and report changes in condition to the charge nurse.

Required:
- Active Florida CNA certification
- BLS certification
- Hoyer lift

Preferred:
- PointClickCare
- Dementia care
""",
9: """\
Mechanical Design Engineer
Kestrel Motion Systems - Grand Rapids, MI
Direct hire | Full-time | Onsite
Salary: $95,000 - $115,000 per year, plus annual bonus

Kestrel Motion Systems designs and builds automated conveyor and palletizing equipment for food and beverage plants. We are hiring a Mechanical Design Engineer to join our onsite engineering team in Grand Rapids and take machines from concept through build and installation.

What you will do
- Design machine frames, guarding and power transmission components
- Create 3D models, assemblies and fully detailed 2D drawings
- Support machine builds on the shop floor and work directly with suppliers

Required Qualifications
- Minimum 4 years of post-degree work experience
- SolidWorks
- GD&T
- Tolerance stack-up analysis
- Weldment design

Preferred Qualifications
- FEA
- PE license
- Autodesk Inventor

Education: Bachelor's degree in Mechanical Engineering.
Work authorization: open to US citizens, green card holders and TN visa holders. We are not able to sponsor H1B visas.
""",
10: """\
Salesforce Developer | Remote | Contract

Client: Harborlight Nonprofit Network
Location: 100% remote, anywhere in the US
Duration: 6 months, likely extension
Pay rate: $65 - $72/hr
Experience: 4+ years
Visa: USC, GC, GC EAD, H4 EAD. H1B transfer OK.
C2C OK

Harborlight Nonprofit Network runs fundraising and case management for 40 member charities on a single Salesforce org. They need a developer to build and maintain custom features, integrations and automation.

Must have:
- Apex
- Lightning Web Components (LWC)
- SOQL
- Salesforce Platform Developer I certification

Nice to have:
- Nonprofit Cloud
- MuleSoft
- Salesforce Platform Developer II certification
""",
11: """\
Position: Medical Coder
Setting: Outpatient / professional fee
Work location: Remote (work from home anywhere in the US)
Employment type: Direct hire, full-time with benefits
Salary: $58,000 - $66,000 per year
Experience: 3+ years

Our client, a multi-specialty physician group with 60 clinics across the Southeast, is adding a certified coder to its centralized coding team. You will code office visits and outpatient procedures across primary care, cardiology and orthopedics.

Responsibilities
- Assign diagnosis and procedure codes from provider documentation
- Meet productivity targets while keeping accuracy at or above 95%

Required Qualifications
- CPC certification
- ICD-10-CM
- CPT
- E/M coding

Preferred Qualifications
- Epic
- HCC risk adjustment
""",
12: """\
CNC Machinist
Ironquill Machining Co. | Wichita, KS | 100% onsite
Contract-to-hire: 90-day contract, then hire on as a full-time employee

Positions: 2
Shift: 2nd shift, Monday-Thursday, 3:00 PM - 1:30 AM (4 x 10s)
Pay: starting at $27.00/hr

About the job
Ironquill Machining Co. makes tight-tolerance aluminum and titanium parts for aerospace customers. We are adding two machinists to our second shift to keep up with new work.

Duties
* Set up and run CNC mills from setup sheets
* Inspect first articles and in-process parts
* Make tool offsets and minor program edits at the machine

Must have
* 3+ years of CNC mill setup experience
* Blueprint reading
* GD&T
* Fanuc controls

Nice to have
* Mastercam
* 5-axis machining
""",
13: """\
Hi Sam,

We have an opening for a .NET Developer on the policy administration team at Scioto Valley Insurance Group. Details below.

Position: .NET Developer
Location: Columbus, OH - hybrid, onsite Tuesday through Thursday
Type: Contract-to-hire (6-month contract, then conversion to full-time)
Bill rate: $88/hr
Work authorization: USC, GC and GC EAD only. No H1B and no sponsorship now or in the future.
No C2C.

Must have:
- C#
- ASP.NET Core
- SQL Server
- Entity Framework
- Azure DevOps

Nice to have:
- Angular
- Azure Functions

We're looking for someone with 5+ years of professional development experience who can work independently.

Thanks,
Megan Doyle
IT Manager, Policy Systems
Scioto Valley Insurance Group
""",
14: """\
ReqStream VMS - New Requisition Released

A new requisition has been released to your agency. Review the details below and submit candidates in ReqStream.

Requisition: MS-30912
Client: Alder Crest Regional Hospital
MSP: Bramblewood MSP
Job Title: Registered Nurse - Med/Surg
Location: Sacramento, CA
Work Arrangement: Onsite
Assignment Type: Contract
Duration: 13 weeks
Shift: Nights, 7:00 PM - 7:00 AM, 36 hours/week
Positions: 2
Bill Rate: $118.00/hr
Response Due: 09/25/2026 5:00 PM PT

Required Qualifications:
- Active California RN license
- 2+ years of recent acute care Med/Surg experience
- BLS (AHA)
- ACLS (AHA)
- NIHSS certification

Preferred Qualifications:
- Epic
- Telemetry experience

This is an automated message from ReqStream VMS. Do not reply to this email.
""",
15: """\
Hi Priya,

Tidewell Payments is hiring a QA Automation Engineer for our merchant onboarding squad. The role is 100% remote; candidates can live anywhere in the continental US.

It's a 12-month contract with a strong chance of extension, and we need 2 people.

Required:
1. Selenium WebDriver
2. Java
3. TestNG
4. REST Assured
5. Jenkins

Minimum 4 years of relevant experience.

Preferred:
1. Playwright
2. Cucumber

Work authorization: USC, GC, GC EAD, H4 EAD, L2 EAD, OPT EAD and CPT are all fine. W2 only, no C2C.

Thanks,
Marcus Bell
QA Manager | Tidewell Payments
""",
16: """\
Hello Northstar team,

Aldergrove Capital Partners would like to engage you on a direct hire search for an Executive Assistant to support our CEO. Details are below, and I'm happy to discuss on a call this week.

Title: Executive Assistant
Location: Boston, MA - onsite five days a week at our Back Bay office
Employment type: Direct hire, full-time
Salary range: $78,000 - $92,000 base, plus annual bonus
Experience: 5+ years

Required skills:
- Microsoft Outlook
- Microsoft PowerPoint
- Microsoft Excel
- Concur
- Discretion with confidential information

Nice to have:
- Asana
- Notary public commission

Best regards,
Laura Chen
Chief of Staff
Aldergrove Capital Partners
""",
17: """\
Jordan - Warehouse Associate openings, need 10 at our Reno, NV DC for peak. Onsite, 1st shift 6a-2:30p Mon-Fri. Temp contract through Jan 15, no conversion. Pay $19-$21/hr.

Must have: RF scanner, pallet jack, pick and pack
Nice to have: forklift certification

Start Monday 9/21 if possible.

Rick Alvarez
Operations Manager, Ridgeback Distribution
""",
18: """\
HireLedger VMS | Supplier Notification

Req ID: GFE-7753
Job Title: Desktop Support Technician
Client: Granitefall Energy
Location: Salt Lake City, UT
Remote Status: Onsite
Assignment Type: Contract
Duration: 6 months, likely extension
Positions: 2
Bill Rate: $42.00/hr
Pay Rate: up to $30.00/hr
Hours: 40/week, Monday-Friday 7:00 AM - 4:00 PM
Work Authorization: USC/GC only
C2C: Not allowed

Description:
Provide Tier 2 desktop support for about 1,200 users at the Salt Lake City headquarters and two field offices. Image and deploy laptops, resolve escalated tickets and support conference room equipment.

Experience: 2+ years of desktop support

Required Skills:
- Windows 11
- Active Directory
- Microsoft 365 administration
- ServiceNow
- CompTIA A+ certification

Desired Skills:
- Intune
- JAMF
""",
}
