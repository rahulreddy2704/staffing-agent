"""Data pools for scripts/generate_resume_fixtures.py.

Everything here is fictional: company names are invented, emails use the
example.* domains and phone numbers use the 555-01XX range.
"""
# ruff: noqa: E501, SIM905  (long literal data rows; whitespace-split name table)

MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]
PDF_LAYOUTS = ["sidebar_table"] * 5 + ["sidebar_frames"] * 5 + ["classic"] * 7 + ["caps"] * 7 + ["compact"] * 6
DOCX_LAYOUTS = ["docx_plain"] * 7 + ["docx_table_contact"] * 7 + ["docx_header"] * 6
SECTION_TITLES = {
    "summary": ["Summary", "Professional Summary", "Profile"],
    "exp": ["Experience", "Professional Experience", "Work History", "Employment History"],
    "skills": ["Skills", "Core Competencies", "Key Skills"],
    "edu": ["Education", "Education & Training"],
    "certs": ["Certifications", "Licenses & Certifications", "Certifications & Licenses"],
    "extra": ["Additional Information"],
}
# Presentation variants, chosen per resume.
PHONE_FORMATS = ["({a}) 555-{n}", "{a}.555.{n}", "+1 {a}-555-{n}", "{a}-555-{n}", "+1 ({a}) 555-{n}"]
LOCATION_FORMATS = ["{city}, {st}", "{city}, {st} {zip}", "{city}, {state}", "{city}, {st}, USA"]
EMAIL_FORMATS = ["{f}.{l}", "{f0}{l}", "{f}.{l}{num}", "{f}_{l0}", "{f}{l}"]
LINKEDIN_FORMATS = ["{f}{l}", "{f}-{l}", "{f}-{l}-{hex}", "{f0}{l}"]
CERT_FORMATS = ["{name} — {issuer}, {year}", "{name} ({year})", "{name}, {issuer}", "{name}"]
SKILL_COUNTS = {"it": (8, 15), "eng": (8, 14), "fin": (7, 12), "hc": (6, 12), "office": (5, 11), "li": (4, 10)}
KNOBS = {
    "labels": [True, False, False], "auth_place": ["contact", "bottom"], "edu_style": [0, 1, 2],
    "skills_first": [True, False, False], "role_style": ["stack", "right", "inline"],
    "accent": ["#1F4E79", "#2E5E4E", "#7A2E2E", "#333333", "#4B3F72", "#8A5A00"],
    "docx_h": ["heading", "caps"], "font": ["Calibri", "Arial", "Georgia", "Cambria"],
    "skill_sep": [", ", ", ", " | ", " · "], "pstyle": [0, 1, 2, 3, 4], "headline": [True, True, False],
    "prefix": ["", "www.", "https://www.", "https://"], "loc_fmt": [0, 1, 2, 3],
}

# "First|Middle|Last"; a middle initial is printed when present ("Priya K. Raman").
NAMES = [tuple(t.split("|")) for t in """
Maria||Garcia José||Hernández Priya|K.|Raman Ana||López-Rivera DeShawn||Carter Wei||Zhang
Olusegun||Adeyemi Emily||Nguyen Tomás||Ruiz Fatima||Al-Sayed Brandon||O'Neill Siobhan||Murphy
Hiroshi||Tanaka Jennifer|L.|Brooks Aarav||Patel Chloé||Dubois Marcus||Washington Grace||Kim
Dmitri||Volkov Lakshmi||Iyer Tyler||Jensen Nadia||Haddad Kwame||Mensah Rachel||Goldberg
Luis||Ortega Samantha||Reyes Ahmed||Hassan Hannah||Schmidt Carlos||Mendoza Aisha||Bello
Kevin|T.|Tran Lauren||Fitzgerald Rahul||Mehta Sofia||Rossi Jamal||Robinson Yuki||Sato
Isabella||Martínez Ethan||Cole Zainab||Okafor Erik||Lindqvist Keisha||Morgan-Wells Víctor||Peña
Tanisha||Harris Daniel||Cohen Mai||Pham Patrick||Sullivan Gabriela||Souza Omar||Farouk
Rebecca||Stein Anthony||Russo
""".split()]

# "city|state code|state name|zip|area code"
CITIES = [tuple(c.split("|")) for c in """
Austin|TX|Texas|78701|512;Dallas|TX|Texas|75201|214;Houston|TX|Texas|77002|713
San Antonio|TX|Texas|78205|210;Phoenix|AZ|Arizona|85004|602;Denver|CO|Colorado|80202|303
Seattle|WA|Washington|98101|206;Portland|OR|Oregon|97204|503;San Jose|CA|California|95113|408
Sacramento|CA|California|95814|916;San Diego|CA|California|92101|619;Chicago|IL|Illinois|60601|312
Naperville|IL|Illinois|60540|630;Columbus|OH|Ohio|43215|614;Cleveland|OH|Ohio|44114|216
Detroit|MI|Michigan|48226|313;Grand Rapids|MI|Michigan|49503|616;Indianapolis|IN|Indiana|46204|317
Minneapolis|MN|Minnesota|55401|612;Milwaukee|WI|Wisconsin|53202|414;Kansas City|MO|Missouri|64105|816
St. Louis|MO|Missouri|63101|314;Omaha|NE|Nebraska|68102|402;Nashville|TN|Tennessee|37203|615
Memphis|TN|Tennessee|38103|901;Atlanta|GA|Georgia|30303|404;Charlotte|NC|North Carolina|28202|704
Raleigh|NC|North Carolina|27601|919;Tampa|FL|Florida|33602|813;Orlando|FL|Florida|32801|407
Miami|FL|Florida|33130|305;Jacksonville|FL|Florida|32202|904;Richmond|VA|Virginia|23219|804
Pittsburgh|PA|Pennsylvania|15222|412;Philadelphia|PA|Pennsylvania|19103|215;Newark|NJ|New Jersey|07102|973
Boston|MA|Massachusetts|02108|617;Hartford|CT|Connecticut|06103|860;Salt Lake City|UT|Utah|84101|801
Las Vegas|NV|Nevada|89101|702;Albuquerque|NM|New Mexico|87102|505;Louisville|KY|Kentucky|40202|502
Birmingham|AL|Alabama|35203|205;Boise|ID|Idaho|83702|208
""".strip().replace("\n", ";").split(";")]

COMPANIES = {
    "it": ["Northwind Labs", "Contoso Systems", "Fabrikam Software", "Tailspin Technologies",
           "Cobalt Ridge Software", "Harborview Analytics", "Silverpine Technologies",
           "Keystone Digital", "Summit Peak Systems", "Meridian Softworks", "Brightline Data Inc.",
           "Ironclad Cloud LLC"],
    "hc": ["St. Brigid Medical Center", "Mercy Valley Hospital", "Lakeside Family Clinic",
           "Cedar Crest Health", "Riverbend Regional Medical Center", "Golden Oak Senior Living",
           "Pinecrest Rehabilitation Center", "Northgate Urgent Care", "Bayview Physicians Group",
           "Harmony Home Health"],
    "li": ["Midwest Freight Solutions", "Apex Distribution Center", "Great Plains Logistics",
           "Precision Tool & Die", "Ironworks Manufacturing", "Keystone Fabrication",
           "Riverside Cold Storage", "Summit Packaging Co.", "Titan Machining", "Crossroads Fulfillment"],
    "office": ["Hollis & Park LLP", "Brightwater Insurance Group", "Everline Property Management",
               "Clearview Realty", "Pioneer Mutual", "Oakmont Consulting", "Horizon Telecom Services",
               "Maple Street Credit Union", "Lantern Home Goods", "Bluebird Wireless"],
    "eng": ["Vector Dynamics", "Allied Thermal Systems", "Granite Power & Controls", "Helix Automation",
            "Northstar Aerospace Components", "Cascade HVAC Engineering", "Voltline Electric",
            "Beacon Grid Services", "Ridgeway Industrial Equipment"],
    "fin": ["Sterling Crest Capital", "Ledgerwise CPAs", "Harbor Point Financial", "Blue Ash Holdings",
            "Prairie State Bank", "Whitmore & Associates", "Copperleaf Advisors",
            "Evergreen Manufacturing Co.", "Tidewater Health Partners"],
}

UNIVERSITIES = [
    "University of Texas at Austin", "Arizona State University", "Ohio State University",
    "University of Michigan", "Georgia Institute of Technology", "University of Washington",
    "Purdue University", "University of Illinois Urbana-Champaign", "Rutgers University",
    "University of Central Florida", "Texas A&M University", "University of Minnesota",
    "San Jose State University", "Northeastern University", "University of Colorado Boulder",
    "North Carolina State University", "University of Pittsburgh", "Temple University",
    "University of Utah", "Boise State University", "Indiana University", "DePaul University",
    "University of Wisconsin-Madison", "Florida International University",
]
COLLEGES = [
    "Austin Community College", "Houston Community College", "Phoenix College",
    "Columbus State Community College", "Ivy Tech Community College", "Miami Dade College",
    "Portland Community College", "Salt Lake Community College", "Central Piedmont Community College",
    "Milwaukee Area Technical College", "Pima Community College", "Tarrant County College",
]
HIGH_SCHOOLS = [
    "Lincoln High School", "Roosevelt High School", "Jefferson High School", "Central High School",
    "Westview High School", "Kennedy High School", "Madison High School", "Eastside High School",
]

# key -> (name, issuer). issuer None = never printed with one.
CERTS = {
    "aws_saa": ("AWS Certified Solutions Architect - Associate", "Amazon Web Services"),
    "aws_dev": ("AWS Certified Developer - Associate", "Amazon Web Services"),
    "cka": ("Certified Kubernetes Administrator (CKA)", "The Linux Foundation"),
    "tf": ("HashiCorp Certified: Terraform Associate", "HashiCorp"),
    "az_de": ("Microsoft Certified: Azure Data Engineer Associate", "Microsoft"),
    "gcp_de": ("Google Cloud Professional Data Engineer", "Google Cloud"),
    "snow": ("SnowPro Core Certification", "Snowflake"),
    "istqb": ("ISTQB Certified Tester Foundation Level", "ISTQB"),
    "cbap": ("Certified Business Analysis Professional (CBAP)", "IIBA"),
    "pmp": ("Project Management Professional (PMP)", "Project Management Institute"),
    "csm": ("Certified ScrumMaster (CSM)", "Scrum Alliance"),
    "bls": ("Basic Life Support (BLS)", "American Heart Association"),
    "acls": ("Advanced Cardiovascular Life Support (ACLS)", "American Heart Association"),
    "pals": ("Pediatric Advanced Life Support (PALS)", "American Heart Association"),
    "cen": ("Certified Emergency Nurse (CEN)", "Board of Certification for Emergency Nursing"),
    "cna": ("Certified Nursing Assistant (CNA)", None),
    "cpr": ("CPR and First Aid", "American Red Cross"),
    "cma": ("Certified Medical Assistant (CMA)", "American Association of Medical Assistants"),
    "rma": ("Registered Medical Assistant (RMA)", "American Medical Technologists"),
    "cpc": ("Certified Professional Coder (CPC)", "AAPC"),
    "ccs": ("Certified Coding Specialist (CCS)", "AHIMA"),
    "osha10": ("OSHA 10-Hour General Industry", "OSHA"),
    "osha30": ("OSHA 30-Hour General Industry", "OSHA"),
    "fork": ("Certified Forklift Operator", None),
    "nims": ("NIMS Machining Level I", "National Institute for Metalworking Skills"),
    "mos": ("Microsoft Office Specialist: Excel Associate", "Microsoft"),
    "cap": ("Certified Administrative Professional (CAP)", "IAAP"),
    "caps": ("Certified Accounts Payable Specialist (CAPS)", "Institute of Finance & Management"),
    "eit": ("Engineer in Training (EIT)", "NCEES"),
    "cswp": ("Certified SolidWorks Professional (CSWP)", "Dassault Systèmes"),
    "ssgb": ("Six Sigma Green Belt", "ASQ"),
    "cpa": ("Certified Public Accountant (CPA)", None),
    "fmva": ("Financial Modeling & Valuation Analyst (FMVA)", "Corporate Finance Institute"),
    "cmgt": ("Certified Management Accountant (CMA)", "Institute of Management Accountants"),
}

SUMMARY = {
    "it": "{title} with {y}+ years of experience {area}. Comfortable in agile teams and "
          "partnering with product and business stakeholders.",
    "hc": "{title} with {y}+ years of experience {area}. Committed to safe, compassionate, "
          "patient-centered care.",
    "li": "Dependable {title} with {y}+ years of experience {area}. Strong safety record and "
          "open to any shift.",
    "office": "Organized {title} with {y}+ years of experience {area}. Known for accuracy, "
              "discretion and quick follow-through.",
    "eng": "{title} with {y}+ years of experience {area}. Hands-on from concept through "
           "production release.",
    "fin": "{title} with {y}+ years of experience {area}. Turns numbers into clear "
           "recommendations for leadership.",
}

# Bullet placeholders: {n} 3-40, {p} 10-45 (percent), {m} 2-9.
ROLES = {
    "software_engineer": dict(
        v="it", area="building and scaling web applications",
        ladder=["Junior Software Developer", "Software Engineer", "Senior Software Engineer",
                "Lead Software Engineer"],
        skills={"Languages": ["Python", "Java", "TypeScript", "Go", "JavaScript", "SQL"],
                "Frameworks": ["Django", "Flask", "Spring Boot", "React", "Node.js", "FastAPI"],
                "Databases": ["PostgreSQL", "MySQL", "Redis", "MongoDB"],
                "Cloud & DevOps": ["AWS", "Docker", "Kubernetes", "Terraform", "Git", "CI/CD"]},
        bullets=["Built and maintained REST APIs in Python and Django serving {n}K daily active users.",
                 "Cut average API response time by {p}% with Redis caching and query tuning.",
                 "Led the migration of a monolithic service to containerized microservices on AWS.",
                 "Mentored {m} junior engineers and introduced team-wide code review guidelines.",
                 "Implemented CI/CD pipelines that reduced release time from days to under an hour."],
        edu=[("B.S.", "Computer Science"), ("Bachelor of Science", "Computer Science"),
             ("B.S.", "Software Engineering"), ("B.A.", "Mathematics")],
        masters=[("M.S.", "Computer Science")], certs=["aws_saa", "aws_dev", "cka"]),
    "data_engineer": dict(
        v="it", area="designing data pipelines and cloud data warehouses",
        ladder=["Data Analyst", "Data Engineer", "Senior Data Engineer", "Lead Data Engineer"],
        skills={"Languages": ["Python", "SQL", "Scala"],
                "Big Data": ["Apache Spark", "Apache Kafka", "Airflow", "dbt", "Hadoop"],
                "Warehousing": ["Snowflake", "BigQuery", "Redshift", "Databricks"],
                "Cloud": ["AWS Glue", "Azure Data Factory", "Google Cloud Platform"]},
        bullets=["Designed batch and streaming pipelines in Apache Spark processing {n} TB per day.",
                 "Migrated legacy ETL jobs to Airflow and dbt, reducing pipeline failures by {p}%.",
                 "Modeled a Snowflake warehouse used by {n} analysts across finance and marketing.",
                 "Built data quality checks that caught schema drift before it reached dashboards.",
                 "Partnered with data scientists to productionize feature pipelines for ML models."],
        edu=[("B.S.", "Information Systems"), ("Bachelor of Science", "Statistics"),
             ("B.S.", "Computer Science")],
        masters=[("M.S.", "Data Science"), ("Master of Science", "Business Analytics")],
        certs=["az_de", "gcp_de", "snow", "aws_saa"]),
    "devops": dict(
        v="it", area="automating cloud infrastructure and release pipelines",
        ladder=["Systems Administrator", "DevOps Engineer", "Senior DevOps Engineer",
                "Principal DevOps Engineer"],
        skills={"Cloud": ["AWS", "Azure", "GCP"], "IaC": ["Terraform", "Ansible", "CloudFormation"],
                "Containers": ["Docker", "Kubernetes", "Helm"],
                "CI/CD": ["Jenkins", "GitHub Actions", "GitLab CI", "Argo CD"],
                "Monitoring": ["Prometheus", "Grafana", "Datadog", "Splunk"],
                "Scripting": ["Bash", "Python", "PowerShell"]},
        bullets=["Managed {m} Kubernetes clusters across staging and production on AWS EKS.",
                 "Wrote Terraform modules that standardized infrastructure for {n} product teams.",
                 "Reduced cloud spend by {p}% through rightsizing and reserved instance planning.",
                 "Built GitHub Actions pipelines with automated tests, security scans and blue-green deploys.",
                 "Set up Prometheus and Grafana alerting that cut mean time to recovery by {p}%."],
        edu=[("B.S.", "Information Technology"), ("Associate of Applied Science", "Network Administration"),
             ("B.S.", "Computer Science")],
        masters=[], certs=["cka", "tf", "aws_saa"]),
    "qa": dict(
        v="it", area="manual and automated software testing",
        ladder=["QA Tester", "QA Analyst", "QA Automation Engineer", "Senior QA Automation Engineer"],
        skills={"Automation": ["Selenium", "Cypress", "Playwright", "Appium"],
                "Languages": ["Java", "JavaScript", "Python"],
                "Tools": ["JIRA", "TestRail", "Postman", "JMeter"],
                "Methods": ["Regression Testing", "API Testing", "Agile"]},
        bullets=["Automated {n}0+ regression test cases with Selenium and Java, cutting manual effort by {p}%.",
                 "Wrote API tests in Postman and integrated them into the Jenkins pipeline.",
                 "Logged and triaged defects in JIRA and verified fixes before each release.",
                 "Ran JMeter performance tests to validate response times under peak load.",
                 "Created test plans and test cases for {m} releases per quarter."],
        edu=[("B.S.", "Information Technology"), ("Bachelor of Arts", "Economics"),
             ("B.S.", "Computer Science")],
        masters=[("M.S.", "Computer Science")], certs=["istqb", "csm"]),
    "business_analyst": dict(
        v="it", area="translating business needs into technical requirements",
        ladder=["Business Analyst", "Senior Business Analyst", "Lead Business Analyst"],
        skills={"Analysis": ["Requirements Gathering", "Process Mapping", "Gap Analysis", "User Stories", "UAT"],
                "Tools": ["JIRA", "Confluence", "Visio", "Tableau", "Power BI", "SQL", "Excel"],
                "Methods": ["Agile", "Scrum", "BPMN"]},
        bullets=["Gathered requirements from {n} business stakeholders and wrote user stories.",
                 "Mapped current- and future-state processes in Visio for an ERP rollout.",
                 "Built Tableau dashboards that gave operations leaders daily backlog visibility.",
                 "Coordinated UAT with {n} end users and tracked defects to closure.",
                 "Wrote SQL queries to validate data migration results between systems."],
        edu=[("B.B.A.", "Management Information Systems"), ("Bachelor of Science", "Business Administration"),
             ("B.A.", "Economics")],
        masters=[("MBA", None)], certs=["cbap", "csm"]),
    "project_manager": dict(
        v="it", area="delivering IT projects on time and on budget",
        ladder=["Project Coordinator", "IT Project Manager", "Senior IT Project Manager", "Program Manager"],
        skills={"Methods": ["Agile", "Scrum", "Waterfall", "Kanban"],
                "Management": ["Risk Management", "Budget Management", "Stakeholder Management",
                               "Resource Planning"],
                "Tools": ["MS Project", "JIRA", "Smartsheet", "Asana", "Confluence"]},
        bullets=["Managed a portfolio of {n} IT projects with combined budgets over ${m}M.",
                 "Delivered a CRM implementation {p}% under budget and two weeks early.",
                 "Ran sprint planning, standups and retrospectives for two Scrum teams.",
                 "Maintained RAID logs and weekly status reports for executive sponsors.",
                 "Coordinated vendor contracts and resource plans across {m} departments."],
        edu=[("B.S.", "Business Administration"), ("Bachelor of Arts", "Communications"),
             ("B.S.", "Information Systems")],
        masters=[("MBA", None), ("M.S.", "Project Management")], certs=["pmp", "csm"]),
    "rn": dict(
        v="hc", area="in acute care and medical-surgical nursing",
        ladder=["Graduate Nurse", "Registered Nurse", "Charge Nurse", "Nurse Manager"],
        skills={"Clinical": ["Patient Assessment", "Medication Administration", "IV Therapy", "Wound Care",
                             "Telemetry", "Patient Education", "Care Planning"],
                "Systems": ["Epic", "Cerner", "Meditech"],
                "Specialties": ["Med-Surg", "ICU", "Emergency Care"]},
        bullets=["Provided care for 4-6 patients per shift on a busy medical-surgical unit.",
                 "Administered medications and IV therapy and documented care in Epic.",
                 "Educated patients and families on discharge plans to reduce readmissions.",
                 "Precepted {m} new graduate nurses during unit orientation.",
                 "Responded to rapid response and code blue events as part of the unit team."],
        edu=[("Bachelor of Science", "Nursing"), ("B.S.", "Nursing"), ("Associate of Science", "Nursing")],
        masters=[], certs=["bls", "acls", "pals", "cen"]),
    "cna": dict(
        v="hc", area="providing personal care in long-term care and hospital settings",
        ladder=["Caregiver", "Certified Nursing Assistant", "Certified Nursing Assistant", "Lead CNA"],
        skills={"Patient Care": ["Vital Signs", "ADL Assistance", "Patient Transfers", "Feeding Assistance",
                                 "Infection Control", "Dementia Care"],
                "Other": ["Charting", "CPR", "Hoyer Lift", "PointClickCare"]},
        bullets=["Assisted up to 12 residents per shift with bathing, dressing, feeding and mobility.",
                 "Measured and recorded vital signs, intake and output in PointClickCare.",
                 "Performed safe patient transfers using Hoyer lifts and gait belts.",
                 "Reported changes in resident condition promptly to the charge nurse.",
                 "Maintained infection control standards and clean, safe resident rooms."],
        edu=[("High School Diploma", None), ("GED", None), ("Certificate", "Nursing Assistant")],
        masters=[], certs=["cna", "bls", "cpr"]),
    "medical_assistant": dict(
        v="hc", area="supporting providers in busy outpatient clinics",
        ladder=["Front Desk Receptionist", "Medical Assistant", "Certified Medical Assistant",
                "Lead Medical Assistant"],
        skills={"Clinical": ["Phlebotomy", "Vital Signs", "EKG", "Injections", "Specimen Collection",
                             "Patient Intake"],
                "Administrative": ["Scheduling", "Insurance Verification", "Medical Terminology"],
                "Systems": ["Epic", "athenahealth", "eClinicalWorks"]},
        bullets=["Roomed {n} patients per day, recording vitals and histories in Epic.",
                 "Performed venipuncture, EKGs and injections under physician supervision.",
                 "Verified insurance and scheduled follow-up appointments and referrals.",
                 "Prepared exam rooms and sterilized instruments between visits.",
                 "Kept supply inventory stocked and tracked expiration dates."],
        edu=[("Diploma", "Medical Assisting"), ("Associate of Applied Science", "Medical Assisting"),
             ("Certificate", "Clinical Medical Assistant")],
        masters=[], certs=["cma", "rma", "bls"]),
    "medical_coder": dict(
        v="hc", area="in outpatient and inpatient medical coding",
        ladder=["Medical Records Clerk", "Medical Coder", "Certified Professional Coder", "Senior Medical Coder"],
        skills={"Coding": ["ICD-10-CM", "CPT", "HCPCS Level II", "E/M Coding", "Medical Terminology", "Anatomy"],
                "Revenue Cycle": ["Claims Review", "Denial Management", "HIPAA Compliance", "Charge Entry"],
                "Systems": ["3M Encoder", "Epic", "Cerner", "Optum EncoderPro"]},
        bullets=["Coded {n} outpatient encounters per day with 9{m}% accuracy.",
                 "Reviewed physician documentation and queried providers to clarify diagnoses.",
                 "Reduced claim denials by {p}% by correcting modifier and E/M coding errors.",
                 "Audited charts for coding quality and HIPAA compliance.",
                 "Worked denial queues and resubmitted corrected claims to payers."],
        edu=[("Associate of Applied Science", "Health Information Technology"),
             ("Certificate", "Medical Billing and Coding"), ("B.S.", "Health Information Management")],
        masters=[], certs=["cpc", "ccs"]),
    "forklift": dict(
        v="li", area="operating material handling equipment in distribution centers",
        ladder=["Warehouse Associate", "Forklift Operator", "Forklift Operator II", "Warehouse Lead"],
        skills={"Equipment": ["Sit-Down Forklift", "Stand-Up Reach Truck", "Order Picker", "Pallet Jack",
                              "Clamp Truck"],
                "Warehouse": ["Loading/Unloading", "Inventory Control", "Cycle Counting", "RF Scanning",
                              "Shipping & Receiving"],
                "Safety": ["OSHA Compliance", "Hazmat Handling"]},
        bullets=["Operated sit-down and stand-up forklifts to load and unload {n} trailers per shift.",
                 "Kept a clean safety record with zero recordable incidents.",
                 "Completed daily pre-shift equipment inspections and reported maintenance issues.",
                 "Used RF scanners to put away and replenish inventory accurately.",
                 "Trained {m} new hires on forklift safety and warehouse procedures."],
        edu=[("High School Diploma", None), ("GED", None)], masters=[], certs=["fork", "osha10"]),
    "warehouse": dict(
        v="li", area="in fast-paced fulfillment and distribution operations",
        ladder=["Seasonal Warehouse Associate", "Warehouse Associate", "Picker/Packer",
                "Inventory Control Associate"],
        skills={"Operations": ["Picking & Packing", "Order Fulfillment", "Cycle Counting",
                               "Quality Inspection", "Labeling", "Lean 5S"],
                "Systems": ["RF Scanning", "Manhattan WMS", "SAP"],
                "Equipment": ["Pallet Jack", "Box Cutter Safety", "Conveyor Systems"]},
        bullets=["Picked and packed an average of 1{m}0 units per hour using RF scanners.",
                 "Consistently exceeded pick-rate targets by {p}%.",
                 "Performed cycle counts and resolved inventory discrepancies.",
                 "Loaded and unloaded trucks and kept work areas clean and organized.",
                 "Inspected outbound packages for damage and labeling accuracy."],
        edu=[("High School Diploma", None)], masters=[], certs=["osha10", "fork"]),
    "cnc": dict(
        v="li", area="in precision CNC machining for aerospace and automotive parts",
        ladder=["Machine Operator", "CNC Operator", "CNC Machinist", "CNC Setup Machinist"],
        skills={"Machining": ["CNC Milling", "CNC Turning", "Haas", "Mazak", "Fanuc Controls", "G-code",
                              "Mastercam"],
                "Quality": ["Blueprint Reading", "GD&T", "Micrometers", "Calipers", "CMM",
                            "First Article Inspection"],
                "Other": ["SolidWorks", "Setup & Changeover"]},
        bullets=["Set up and ran Haas CNC mills and lathes holding tolerances to +/-0.0005 in.",
                 "Read blueprints and applied GD&T to verify part dimensions.",
                 "Edited G-code programs to reduce cycle time by {p}%.",
                 "Performed first article inspections with micrometers, calipers and CMM.",
                 "Reduced scrap by {p}% by improving fixture setups."],
        edu=[("Associate of Applied Science", "Machine Tool Technology"), ("Certificate", "CNC Machining"),
             ("High School Diploma", None)],
        masters=[], certs=["nims", "osha10", "osha30"]),
    "exec_assistant": dict(
        v="office", area="supporting C-level executives",
        ladder=["Receptionist", "Administrative Assistant", "Executive Assistant", "Senior Executive Assistant"],
        skills={"Administrative": ["Calendar Management", "Travel Coordination", "Expense Reports",
                                   "Meeting Planning", "Minute Taking"],
                "Tools": ["Microsoft Outlook", "Microsoft Excel", "PowerPoint", "Concur", "Zoom",
                          "Google Workspace", "Salesforce"]},
        bullets=["Managed calendars and travel for the CEO and {m} senior vice presidents.",
                 "Prepared board meeting materials and recorded minutes.",
                 "Processed expense reports in Concur and reconciled corporate card statements.",
                 "Coordinated offsite events for up to {n}0 attendees.",
                 "Served as point of contact for confidential executive correspondence."],
        edu=[("Bachelor of Arts", "English"), ("Associate of Arts", "Business Administration"),
             ("B.A.", "Communications")],
        masters=[], certs=["mos", "cap"]),
    "ap_clerk": dict(
        v="office", area="in full-cycle accounts payable",
        ladder=["Accounting Clerk", "Accounts Payable Clerk", "Accounts Payable Specialist",
                "Senior Accounts Payable Specialist"],
        skills={"Accounting": ["Invoice Processing", "Three-Way Matching", "Vendor Reconciliation",
                               "1099 Reporting", "Month-End Close", "General Ledger"],
                "Systems": ["QuickBooks", "SAP", "Oracle NetSuite", "Coupa", "Microsoft Excel", "Bill.com"]},
        bullets=["Processed {n}0+ vendor invoices per week using three-way matching.",
                 "Reconciled vendor statements and resolved discrepancies with purchasing.",
                 "Prepared weekly check runs and ACH payments.",
                 "Supported month-end close with accruals and AP aging reports.",
                 "Maintained vendor master data and collected W-9 forms for 1099 reporting."],
        edu=[("Associate of Applied Science", "Accounting"), ("B.S.", "Accounting"),
             ("High School Diploma", None)],
        masters=[], certs=["caps", "mos"]),
    "customer_service": dict(
        v="office", area="in high-volume contact centers",
        ladder=["Retail Sales Associate", "Customer Service Representative",
                "Senior Customer Service Representative", "Customer Service Team Lead"],
        skills={"Service": ["Call Handling", "Order Processing", "Complaint Resolution", "De-escalation",
                            "Upselling", "Data Entry"],
                "Systems": ["Zendesk", "Salesforce Service Cloud", "Five9", "Freshdesk", "Microsoft Office"]},
        bullets=["Handled 5{m}+ inbound calls and chats per day while meeting service-level targets.",
                 "Maintained a 9{m}% customer satisfaction score.",
                 "Resolved billing and order issues in Zendesk and escalated complex cases.",
                 "Processed returns, exchanges and refunds following company policy.",
                 "Recognized as top performer for {m} consecutive months."],
        edu=[("High School Diploma", None), ("Associate of Arts", "General Studies"), ("B.A.", "Psychology")],
        masters=[], certs=["mos"]),
    "mechanical": dict(
        v="eng", area="in mechanical design for industrial equipment",
        ladder=["Mechanical Engineering Intern", "Mechanical Engineer", "Senior Mechanical Engineer",
                "Lead Mechanical Engineer"],
        skills={"Design": ["SolidWorks", "AutoCAD", "Creo", "CATIA", "GD&T", "DFM"],
                "Analysis": ["ANSYS", "FEA", "MATLAB", "Tolerance Analysis", "Root Cause Analysis"],
                "Manufacturing": ["Lean Manufacturing", "Sheet Metal Design", "Injection Molding"]},
        bullets=["Designed sheet metal and machined parts in SolidWorks for industrial equipment.",
                 "Ran FEA in ANSYS to validate bracket designs and cut material weight by {p}%.",
                 "Created GD&T drawings and released engineering change orders.",
                 "Led root cause analysis on field failures and implemented corrective actions.",
                 "Worked with suppliers on DFM reviews for injection-molded housings."],
        edu=[("B.S.", "Mechanical Engineering"), ("Bachelor of Science", "Mechanical Engineering")],
        masters=[("M.S.", "Mechanical Engineering")], certs=["eit", "cswp", "ssgb"]),
    "electrical": dict(
        v="eng", area="in power, controls and PCB design",
        ladder=["Electrical Engineering Co-op", "Electrical Engineer", "Senior Electrical Engineer",
                "Electrical Engineering Manager"],
        skills={"Design": ["Altium Designer", "OrCAD", "AutoCAD Electrical", "PCB Layout", "Circuit Design"],
                "Power & Controls": ["PLC Programming", "Power Distribution", "Motor Controls", "NEC"],
                "Analysis": ["MATLAB", "Simulink", "LabVIEW", "SPICE"],
                "Embedded": ["Embedded C", "Microcontrollers"]},
        bullets=["Designed control panels and wiring diagrams in AutoCAD Electrical.",
                 "Laid out {m}-layer PCBs in Altium Designer for motor control boards.",
                 "Programmed Allen-Bradley PLCs for packaging line automation.",
                 "Performed load calculations and short-circuit studies to NEC requirements.",
                 "Built LabVIEW test fixtures that cut product test time by {p}%."],
        edu=[("B.S.", "Electrical Engineering"), ("Bachelor of Science", "Electrical and Computer Engineering")],
        masters=[("M.S.", "Electrical Engineering")], certs=["eit", "ssgb"]),
    "financial_analyst": dict(
        v="fin", area="in FP&A, forecasting and financial modeling",
        ladder=["Financial Analyst", "Senior Financial Analyst", "FP&A Manager"],
        skills={"Analysis": ["Financial Modeling", "Forecasting", "Budgeting", "Variance Analysis",
                             "DCF Valuation"],
                "Tools": ["Advanced Excel", "Power BI", "Tableau", "SQL", "Hyperion", "SAP BPC",
                          "Adaptive Insights"]},
        bullets=["Built three-statement financial models to support a ${n}M acquisition.",
                 "Owned monthly variance analysis for a ${n}0M operating budget.",
                 "Automated reporting in Power BI, saving {n} hours per month.",
                 "Prepared quarterly forecasts and board presentations for the CFO.",
                 "Analyzed pricing and margin trends across {m} product lines."],
        edu=[("B.S.", "Finance"), ("B.B.A.", "Finance"), ("Bachelor of Science", "Economics")],
        masters=[("MBA", "Finance")], certs=["fmva", "cmgt"]),
    "accountant": dict(
        v="fin", area="in general ledger accounting and month-end close",
        ladder=["Staff Accountant", "Senior Accountant", "Accounting Manager"],
        skills={"Accounting": ["GAAP", "Month-End Close", "Account Reconciliation", "Journal Entries",
                               "Accounts Payable", "Accounts Receivable", "Fixed Assets", "Audit Preparation"],
                "Systems": ["QuickBooks", "NetSuite", "SAP", "Sage Intacct", "Microsoft Excel"]},
        bullets=["Prepared journal entries and account reconciliations for month-end close.",
                 "Shortened the monthly close by {m} days by standardizing reconciliations.",
                 "Supported annual external audits and prepared PBC schedules.",
                 "Managed fixed asset schedules and depreciation in NetSuite.",
                 "Prepared sales and use tax filings for {m} states."],
        edu=[("B.S.", "Accounting"), ("Bachelor of Business Administration", "Accounting")],
        masters=[("Master of Accountancy", None)], certs=["cpa", "cmgt"]),
}

# How many resumes per role type (sums to 50).
ROLE_MIX = {
    "software_engineer": 4, "data_engineer": 3, "devops": 3, "qa": 2, "business_analyst": 2,
    "project_manager": 2, "rn": 3, "cna": 3, "medical_assistant": 2, "medical_coder": 2,
    "forklift": 3, "warehouse": 3, "cnc": 2, "exec_assistant": 2, "ap_clerk": 2,
    "customer_service": 3, "mechanical": 3, "electrical": 2, "financial_analyst": 2, "accountant": 2,
}

# Explicit work-authorization statements, keyed by ground-truth code.
AUTH = {
    "us_citizen": ["Work Authorization: US Citizen", "U.S. Citizen - no sponsorship required"],
    "green_card": ["Authorized to work in the US - Green Card holder",
                   "Work Authorization: Permanent Resident (Green Card)"],
    "gc_ead": ["Work Authorization: GC EAD"],
    "h1b": ["Visa status: H-1B", "Work Authorization: H-1B (transfer required)"],
    "h4_ead": ["Work Authorization: H4 EAD"],
    "l2_ead": ["Visa Status: L2 EAD"],
    "opt_ead": ["Work Authorization: OPT EAD", "F-1 OPT EAD - authorized to work through 2027"],
    "cpt": ["Work Authorization: CPT (F-1 curricular practical training)"],
    "tn": ["Work Authorization: TN Visa"],
}
# Codes handed out (15 total); sponsored/student statuses go to IT/eng/fin profiles.
AUTH_PLAN = ["us_citizen", "us_citizen", "us_citizen", "green_card", "green_card", "gc_ead",
             "h4_ead", "l2_ead", "h1b", "h1b", "h1b", "opt_ead", "opt_ead", "cpt", "tn"]
SPONSORED = {"h1b", "opt_ead", "cpt", "tn"}
