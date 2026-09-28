"""Generate the C3 matching evaluation set: 10 job orders, a shared candidate pool and a
reviewer's top-5 picks for each job.

Run from the repo root: python scripts/generate_matching_fixtures.py
Writes apps/api/tests/fixtures/matching/: jobs.json, candidates.json, picks.json and README.md.
Jobs and picks are in matching_fixture_data.py; candidates are in the matching_fixture_*.py family
modules. Each candidate's email, phone and resume_text are built here from the structured fields,
so they never disagree. The script then checks the output (unique keys, emails and phones; every
pick passes the engine's hard filters; every "out" candidate fails them) and exits 1 on a failure.
No randomness: reruns are byte-identical. Standard library only.
"""

# ruff: noqa: E501
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import matching_fixture_cloud  # noqa: E402
import matching_fixture_data as D  # noqa: E402
import matching_fixture_healthcare  # noqa: E402
import matching_fixture_industrial  # noqa: E402
import matching_fixture_office  # noqa: E402
import matching_fixture_onsite_1  # noqa: E402
import matching_fixture_onsite_2  # noqa: E402
import matching_fixture_other  # noqa: E402
import matching_fixture_software  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "apps" / "api" / "tests" / "fixtures" / "matching"
MODULES = [
    matching_fixture_software,
    matching_fixture_cloud,
    matching_fixture_healthcare,
    matching_fixture_office,
    matching_fixture_industrial,
    matching_fixture_other,
    matching_fixture_onsite_1,
    matching_fixture_onsite_2,
]
AUTH = {"us_citizen", "green_card", "gc_ead", "h1b", "h4_ead", "l2_ead", "opt_ead", "cpt", "tn"}
STATUSES = {"active", "placed", "inactive", "do_not_use"}
HOURS_PER_YEAR = 2080
PAY_LEEWAY = 1.10  # a rate up to 10% over the pay max still passes; a bill rate has no leeway
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
# Real area codes per state: keys c001-c099 use the first, c100-c199 the second and c200 and up
# the third, so "+1 <area> 555-01<key % 100>" is unique. None is for candidates with no location.
AREA = {
    "AL": ("205", "334"),
    "AZ": ("602", "520"),
    "CA": ("415", "916"),
    "CO": ("303", "719", "720"),
    "FL": ("813", "407", "727"),
    "GA": ("404", "678", "770"),
    "IL": ("815", "312", "630"),
    "IN": ("219", "317"),
    "KS": ("316", "785", "913"),
    "MA": ("617", "508"),
    "MN": ("612", "651"),
    "MO": ("816", "314"),
    "NC": ("704", "919"),
    "NE": ("402", "531"),
    "NJ": ("732", "201"),
    "NM": ("505", "575"),
    "OH": ("216", "614"),
    "OK": ("405", "918"),
    "OR": ("503", "971"),
    "PA": ("412", "215"),
    "TN": ("615", "901"),
    "TX": ("214", "469", "817"),
    "UT": ("801", "385"),
    "VA": ("804", "757"),
    "WA": ("206", "425"),
    "WI": ("608", "414"),
    "WY": ("307", "308"),
    None: ("646", "917"),
}

README = """\
# Matching evaluation set (C3)

Ten job orders, a shared pool of {n} candidates and a reviewer's top five picks for each job. It
backs the C3 acceptance test in docs/PROJECT_PLAN.md: "On 10 test jobs, the recruiter's top-5 pick
is in the system's top 10 at least 70% of the time", i.e. at least 35 of the 50 picks rank in the
engine's top 10 for their job.

- `jobs.json`: the job orders m01-m10 (Java, ICU nursing, data engineering, forklift, DevOps,
  accounts payable, medical coding, CNC machining, QA automation, CNA).
- `candidates.json`: the pool. 12 people per job family (5 picks, 4 near misses who pass the
  hard filters but are clearly weaker, 3 strong people the hard filters must remove), 15 more
  in-state distractors for each onsite or hybrid job (m01, m02, m04, m06, m08, m10: adjacent
  roles, juniors, people missing two or more must-haves, a few keyword-stuffed resumes) and 10
  people in unrelated occupations. `resume_text` is built from the structured fields.
- `picks.json`: the top five for each job, best first, with a note on why.

Eligible after the hard filters (the pool the engine ranks): {eligible}. Without the extra
distractors an onsite job had only 10-15 eligible candidates, so a top 10 was nearly automatic.

**The picks are a stand-in.** They were written with the fixture by its author, not by a
recruiter. Replace them with a real recruiter's review before treating the score as final.

Every pick passes the hard filters: status active; reachable (not opted out of email with no
SMS opt-in); work authorization allowed or unknown; same state as an onsite or hybrid job, or no
state; rate unknown or at most 10% over the pay max (2080 hours a year), or at most the bill rate
when the job has no pay max.

Deliberate difficulty: skill synonyms ("K8s", "Postgres", "Three-Way Matching", "Registered
Nurse"), must-haves that appear only in a resume bullet, keyword-stuffed junior resumes, unknown
work authorization on restricted jobs, no location on remote jobs, and two people who fit two
families (c031 Java and QA, c058 data and DevOps). Names are varied and unrelated to fit.

Everything is fictional: companies are invented, emails use example.com and phones use 555-01XX.

## Regenerate

Edit `scripts/matching_fixture_data.py` (jobs, picks) or `scripts/matching_fixture_*.py`
(candidates), then from the repo root run:

    python scripts/generate_matching_fixtures.py

It rewrites these four files and checks them. Reruns are byte-identical.
"""


def email_for(name):
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    parts = [re.sub(r"[^a-z-]", "", p.lower()) for p in ascii_name.split()]
    return f"{parts[0]}.{parts[-1]}@example.com"


def phone_for(key, state):
    n = int(key[1:])
    return f"+1{AREA[state][n // 100]}55501{n % 100:02d}"


def month(ym):
    year, mm = ym.split("-")
    return f"{MONTHS[int(mm) - 1]} {year}"


def resume_text(c, bullets):
    phone = c["phone"]
    contact = [f"{c['city']}, {c['state']}"] if c["city"] else []
    contact += [f"({phone[2:5]}) {phone[5:8]}-{phone[8:]}", c["email"]]
    lines = [c["full_name"], c["title"], " | ".join(contact)]
    if c["summary"]:
        lines += ["", "SUMMARY", c["summary"]]
    lines += ["", "SKILLS", ", ".join(c["skills"]), "", "EXPERIENCE"]
    for i, (w, points) in enumerate(zip(c["work_history"], bullets, strict=True)):
        end = "Present" if w["is_current"] else month(w["end_date"])
        lines += ([""] if i else []) + [
            f"{w['title']} | {w['company']} | {month(w['start_date'])} - {end}"
        ]
        lines += [f"- {p}" for p in points]
    if c["education"]:
        lines += ["", "EDUCATION"]
        for e in c["education"]:
            degree = ", ".join(filter(None, [e["degree"], e["field_of_study"]]))
            lines.append(" | ".join(str(x) for x in (degree, e["institution"], e["end_year"]) if x))
    if c["certifications"]:
        lines += ["", "CERTIFICATIONS"]
        lines += [
            " | ".join(str(x) for x in (k["name"], k["issuer"], k["year"]) if x)
            for k in c["certifications"]
        ]
    return "\n".join(lines) + "\n"


def build_candidate(r):
    amount, unit = r["rate"] or (None, None)
    c = {
        "key": r["key"],
        "full_name": r["name"],
        "email": email_for(r["name"]),
        "phone": phone_for(r["key"], r["state"]),
        "title": r["title"],
        "city": r["city"],
        "state": r["state"],
        "country": "US",
        "work_authorization": r["auth"],
        "years_experience": r["years"],
        "rate_expectation": amount,
        "rate_unit": unit,
        "status": r["status"],
        "email_opt_out": r["opt_out"],
        "sms_opt_in": r["sms"],
        "skills": list(r["skills"]),
        "summary": r["summary"],
        "work_history": [
            {"title": t, "company": co, "start_date": s, "end_date": e, "is_current": e is None}
            for t, co, s, e, _ in r["jobs"]
        ],
        "education": [
            {"institution": i, "degree": d, "field_of_study": f, "end_year": y}
            for i, d, f, y in r["edu"]
        ],
        "certifications": [{"name": n, "issuer": i, "year": y} for n, i, y in r["certs"]],
    }
    c["resume_text"] = resume_text(c, [b for *_, b in r["jobs"]])
    return c


def filter_reason(job, c):
    """Why the engine's hard filters drop c for job, or None if c passes."""
    if c["status"] != "active":
        return f"status {c['status']}"
    if c["email_opt_out"] and not c["sms_opt_in"]:
        return "opted out of email and SMS"
    auth = c["work_authorization"]
    if job["work_auth_allowed"] and auth is not None and auth not in job["work_auth_allowed"]:
        return f"work authorization {auth}"
    if job["remote_type"] != "remote" and c["state"] not in (None, job["state"]):
        return f"state {c['state']}"
    ceiling = (
        job["pay_rate_max"] * PAY_LEEWAY if job["pay_rate_max"] is not None else job["bill_rate"]
    )
    if c["rate_expectation"] is not None and ceiling is not None:
        rate = c["rate_expectation"]
        if c["rate_unit"] != job["rate_unit"]:
            rate = rate * HOURS_PER_YEAR if job["rate_unit"] == "year" else rate / HOURS_PER_YEAR
        if rate > ceiling + 1e-9:
            return (
                f"rate {c['rate_expectation']}/{c['rate_unit']} over {ceiling:g}/{job['rate_unit']}"
            )
    return None


def check_job(j):
    fails, k = [], j["key"]
    remote = j["remote_type"] == "remote"
    fails += (
        []
        if remote == (j["city"] is None) == (j["state"] is None)
        else [f"{k}: city/state vs remote_type"]
    )
    fails += (
        [] if j["state"] is None or re.fullmatch(r"[A-Z]{2}", j["state"]) else [f"{k}: state code"]
    )
    has_rate = j["pay_rate_max"] is not None or j["bill_rate"] is not None
    fails += [] if has_rate == (j["rate_unit"] is not None) else [f"{k}: rate_unit"]
    fails += [f"{k}: work auth {a}" for a in j["work_auth_allowed"] if a not in AUTH]
    words = len(j["description"].split())
    fails += [] if 120 <= words <= 250 else [f"{k}: description has {words} words"]
    text = j["description"].lower()
    fails += [
        f"{k}: description does not mention {s!r}"
        for s in j["must_have_skills"] + j["nice_to_have_skills"]
        if s.lower() not in text
    ]
    return fails


def check_candidate(c):
    fails, k = [], c["key"]
    fails += (
        [] if (c["rate_expectation"] is None) == (c["rate_unit"] is None) else [f"{k}: rate_unit"]
    )
    fails += [] if (c["city"] is None) == (c["state"] is None) else [f"{k}: city without state"]
    fails += (
        [] if c["work_authorization"] in AUTH | {"other", None} else [f"{k}: work authorization"]
    )
    fails += [] if c["status"] in STATUSES else [f"{k}: status"]
    wh = c["work_history"]
    fails += (
        []
        if wh and wh[0]["is_current"] and all(not w["is_current"] for w in wh[1:])
        else [f"{k}: current role"]
    )
    for a, b in zip(wh, wh[1:], strict=False):
        fails += [] if b["end_date"] <= a["start_date"] else [f"{k}: work history order or overlap"]
    for w in wh:
        fails += (
            []
            if w["start_date"] < "2026-09" and (w["end_date"] or "2026-08") >= w["start_date"]
            else [f"{k}: dates"]
        )
    return fails


def check(jobs, cands, picks, roles):
    fails = [f for j in jobs for f in check_job(j)] + [f for c in cands for f in check_candidate(c)]
    keys = [c["key"] for c in cands]
    fails += (
        []
        if keys == [f"c{n:03d}" for n in range(1, len(keys) + 1)]
        else ["keys are not c001..cNNN"]
    )
    for field in ("email", "phone"):
        dupes = [v for v, n in Counter(c[field] for c in cands).items() if n > 1]
        fails += [f"duplicate {field}: {dupes}"] if dupes else []
    by_key, by_job = {c["key"]: c for c in cands}, {j["key"]: j for j in jobs}
    fails += [] if sorted(picks) == sorted(by_job) else ["picks.json does not cover every job"]
    picked = Counter(k for p in picks.values() for k in p["picks"])
    fails += [f"{k} is picked for two jobs" for k, n in picked.items() if n > 1]
    for m, p in picks.items():
        fails += [] if len(set(p["picks"])) == 5 else [f"{m}: needs 5 distinct picks"]
        fails += (
            []
            if set(p["picks"]) == {k for k, r in roles.items() if r == f"{m} pick"}
            else [f"{m}: picks differ from roles"]
        )
        for k in p["picks"]:
            if k not in by_key:
                fails.append(f"{m}: unknown pick {k}")
            elif reason := filter_reason(by_job[m], by_key[k]):
                fails.append(f"{m}: pick {k} is filtered out ({reason})")
    for k, role in roles.items():
        m, _, kind = role.partition(" ")
        if kind == "near" and (reason := filter_reason(by_job[m], by_key[k])):
            fails.append(f"{m}: near miss {k} is filtered out ({reason})")
        if kind == "out" and not filter_reason(by_job[m], by_key[k]):
            fails.append(f"{m}: {k} should be filtered out but passes")
    return fails


def write_json(name, data):
    (OUT / name).write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )


def main():
    raws = sorted((r for mod in MODULES for r in mod.CANDIDATES), key=lambda r: r["key"])
    roles = {r["key"]: r["role"] for r in raws if r["role"] != "other"}
    cands = [build_candidate(r) for r in raws]
    picks = {m: {"picks": keys, "notes": notes} for m, (keys, notes) in D.PICKS.items()}
    OUT.mkdir(parents=True, exist_ok=True)
    write_json("jobs.json", D.JOBS)
    write_json("candidates.json", cands)
    write_json("picks.json", picks)
    eligible = {j["key"]: sum(filter_reason(j, c) is None for c in cands) for j in D.JOBS}
    readme = README.format(
        n=len(cands), eligible=", ".join(f"{k} {n}" for k, n in eligible.items())
    )
    (OUT / "README.md").write_text(readme, encoding="utf-8", newline="\n")

    fails = check(D.JOBS, cands, picks, roles)
    for j in D.JOBS:
        kinds = Counter(r.split(" ")[1] for r in roles.values() if r.startswith(j["key"]))
        print(
            f"{j['key']} {j['title']:28} picks={','.join(picks[j['key']]['picks'])} "
            f"near={kinds['near']} out={kinds['out']} eligible={eligible[j['key']]}"
        )
    print(f"candidates: {len(cands)} ({sum(r['role'] == 'other' for r in raws)} unrelated)")
    print("\n".join(f"FAIL {f}" for f in fails) or "OK: matching fixtures pass")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
