"""Deciding that two postings are the same role (the same requirement from several vendors).

The fixture set (tests/fixtures/requirements/dedupe) has 4 roles, each posted by 3 vendors
with their own wording, and 6 near misses that must stay apart.
"""

import itertools
import json
from pathlib import Path

from app.modules.requirements import dedupe, extract

DEDUPE = Path(__file__).resolve().parents[2] / "fixtures" / "requirements" / "dedupe"

JD = """We are looking for a Senior Java Developer to join the Payments Modernization team.
Design, develop and maintain Spring Boot microservices for payment processing. Build
event-driven integrations using Apache Kafka. Write unit and integration tests with JUnit 5
and Mockito. Deploy services to OpenShift using Jenkins pipelines. Oracle and MongoDB.
Payments or banking domain experience. ISO 20022 messaging and Kafka Streams a plus."""


def fp(text: str, **fields) -> dedupe.RoleFingerprint:
    values = {"title": None, "city": None, "state": None, "end_client": None} | fields
    return dedupe.fingerprint(text=text, **values)


def test_the_same_description_from_two_vendors_is_one_role():
    a = fp("Hi Partner, please share profiles.\n" + JD + "\nThanks, Srikanth, Rivulet Tech")
    b = fp("Hello, this is Lakshmi from Aspenwise.\n" + JD + "\nRegards, Lakshmi")
    assert dedupe.similarity(a, b) > 0


def test_word_order_does_not_matter():
    reordered = " ".join(reversed(JD.split(". ")))
    assert dedupe.similarity(fp(JD), fp(reordered)) > 0


def test_gates_keep_different_roles_apart():
    base = {"title": "Senior Java Developer", "city": "Charlotte", "state": "NC"}
    same = fp(JD, **base)
    assert dedupe.similarity(same, fp(JD, **base)) > 0
    assert dedupe.similarity(same, fp(JD, **(base | {"state": "TX", "city": "Dallas"}))) == 0
    assert dedupe.similarity(same, fp(JD, **(base | {"city": "Raleigh"}))) == 0
    assert (
        dedupe.similarity(
            fp(JD, end_client="Harrowgate Financial"), fp(JD, end_client="Larkspur Insurance")
        )
        == 0
    )
    assert dedupe.similarity(same, fp(JD, **(base | {"title": "Junior Java Developer"}))) == 0


def test_one_vendor_template_with_two_roles_is_two_roles():
    java = fp(JD, title="Senior Java Developer")
    python = fp(JD.replace("Java", "Python"), title="Senior Python Developer")
    assert dedupe.similarity(java, python) == 0
    # An abbreviation isn't a conflict when the text spells the role out.
    spelled = fp(JD + " Salesforce Marketing Cloud", title="Salesforce Marketing Cloud Developer")
    short = fp(JD + " Salesforce Marketing Cloud (SFMC)", title="SFMC Developer")
    assert dedupe.similarity(spelled, short) > 0


def test_short_texts_are_not_compared_on_wording():
    assert dedupe.similarity(fp("Java developer C2C"), fp("Java developer C2C")) == 0


def test_title_tokens_ignore_noise_and_split_out_seniority():
    assert dedupe.title_tokens("Sr. Java Dev (Remote) - C2C") == (
        frozenset({"java", "developer"}),
        frozenset({"senior"}),
    )
    assert dedupe.title_tokens("SAP S/4 HANA MM Consultant")[0] == {
        "sap",
        "s4hana",
        "mm",
        "consultant",
    }


def _fixture_fingerprints() -> dict[str, dedupe.RoleFingerprint]:
    prints = {}
    for path in sorted(DEDUPE.glob("*.txt")):
        text = path.read_text(encoding="utf-8")
        city, state = extract.posting_location(text)
        prints[path.name] = dedupe.fingerprint(
            title=extract.posting_title(text),
            city=city,
            state=state,
            end_client=extract.end_client(text),
            text=text,
        )
    return prints


def test_the_same_role_from_three_vendors_is_one_group_and_near_misses_stay_apart():
    """Done-when: the same role posted by 3 vendors shows as 1 group (every pair of copies
    matches), and none of the near misses joins a group."""
    spec = json.loads((DEDUPE / "groups.json").read_text(encoding="utf-8"))
    role = {name: f"g{i}" for i, group in enumerate(spec["groups"]) for name in group}
    role |= {name: name for name in spec["singletons"]}
    prints = _fixture_fingerprints()
    assert len(spec["groups"]) == 4 and all(len(group) == 3 for group in spec["groups"])
    missed, merged = [], []
    for a, b in itertools.combinations(sorted(prints), 2):
        alike = dedupe.similarity(prints[a], prints[b]) > 0
        if role[a] == role[b] and not alike:
            missed.append((a, b))
        elif role[a] != role[b] and alike:
            merged.append((a, b))
    assert missed == [] and merged == []
