"""The same role from several vendors: deciding that two requirements are one role.

Vendors forward a prime vendor's job description with their own greeting, rate, contact and
signature, and reorder, trim or reword the bullets. So the wording test compares the sets of
content words (stop words, recruiting boilerplate, names, emails, links and figures removed):
the share of the shorter posting's words found in the longer one. Word order doesn't matter.

Title, location, seniority and end client are gates: a "SAP SD Consultant" is not a "SAP MM
Consultant", a "Python Developer" on a vendor's usual template is not its "Java Developer",
and the same title in another city or for another named client is another role.

Pure functions; service.py loads the recent requirements to compare against.
"""

import re
from dataclasses import dataclass

from app.ai.grounding import ascii_fold
from app.modules.candidates import normalize

MIN_WORDS = 20  # below this a description is too short to compare on wording alone
# Share of the shorter posting's content words found in the other. At STRONG_TEXT the
# wording decides alone (titles vary: "SFMC Developer" is a "Salesforce Marketing Cloud
# Developer"); from SAME_TEXT the titles must also be the same role.
STRONG_TEXT = 0.7
SAME_TEXT = 0.6
# Enough when both titles are the same role and both name the same end client.
SAME_CLIENT_TEXT = 0.45
SAME_TITLE = 0.75  # share of the shorter title's role words found in the other

_NOISE = re.compile(r"\S+@\S+|https?://\S+|www\.\S+|\+?\d[\d\s().-]{6,}\d", re.IGNORECASE)
# A word has a letter in it ("4hana", "c++"); bare figures (rates, years) are left out.
_WORD = re.compile(r"[a-z0-9]*[a-z][a-z0-9+#]*")
_S4HANA = re.compile(r"\bs\s*/?\s*4\s*/?\s*hana\b")
# Words every requirement email has, whatever the role.
_STOP_WORDS = frozenset(
    """a an the and or of to in on for with at by from as is are be been will this that these
    you we our your us it its have has had not no but if into over under per all any can may
    must should would could shall also both each more most other such than then there their
    they them who what which when where how about after before during out up down off very
    please hi hello thanks thank regards best dear hope doing well good morning afternoon
    partner partners team find below above attached requirement requirements resume resumes
    profile profiles candidate candidates consultant consultants share send reply revert
    forward email mail phone direct cell mobile contact visa visas rate rates location
    duration months month week weeks days day hybrid onsite remote office job title role
    position positions description skills skill required requires need needed plus years
    year experience strong work working using use including etc interview round rounds
    c2c w2 hr hour immediate immediately urgent asap client clients end vendor vendors
    implementation prime disclaimer confidential intended recipient unsubscribe remove
    subject re fw fwd dice indeed apply application opportunity overview responsibilities
    qualifications preferred nice have must good great excellent ability knowledge""".split()  # noqa: SIM905
)
_TITLE_ALIASES = {
    "sr": "senior", "snr": "senior", "jr": "junior", "dev": "developer", "devs": "developer",
    "engg": "engineer", "eng": "engineer", "mgr": "manager", "admin": "administrator",
    "arch": "architect",
}  # fmt: skip
# Words in a title or subject line that say nothing about the role itself.
_TITLE_NOISE = frozenset(
    """need needed urgent urgently hiring requirement req position role opening immediate hot
    c2c w2 1099 remote hybrid onsite contract only local locals for a an the with and or of in
    to at job opportunity fte c2h new""".split()  # noqa: SIM905
)
_SENIORITY = frozenset({"senior", "junior", "lead", "principal", "staff", "entry", "mid"})


@dataclass(frozen=True, slots=True)
class RoleFingerprint:
    title: frozenset[str]
    seniority: frozenset[str]
    state: str | None
    city: str | None
    end_client: str | None
    words: frozenset[str]


def _lower(text: str) -> str:
    """Lowercase ASCII, with the spellings of SAP S/4HANA made one word."""
    return _S4HANA.sub("s4hana", ascii_fold(text).lower())


def content_words(text: str) -> frozenset[str]:
    cleaned = _NOISE.sub(" ", _lower(text))
    return frozenset(
        word for word in _WORD.findall(cleaned) if len(word) > 1 and word not in _STOP_WORDS
    )


def title_tokens(title: str | None) -> tuple[frozenset[str], frozenset[str]]:
    """(role words, seniority words): 'Sr. Java Dev (Remote)' -> ({'java', 'developer'},
    {'senior'})."""
    if not title:
        return frozenset(), frozenset()
    words = [_TITLE_ALIASES.get(w, w) for w in _WORD.findall(_lower(title))]
    words = [w for w in words if w not in _TITLE_NOISE]
    seniority = frozenset(w for w in words if w in _SENIORITY)
    return frozenset(w for w in words if w not in _SENIORITY), seniority


def fingerprint(
    *,
    title: str | None,
    city: str | None,
    state: str | None,
    end_client: str | None,
    text: str | None,
) -> RoleFingerprint:
    role, seniority = title_tokens(title)
    city_name = normalize.clean_text(city)
    return RoleFingerprint(
        title=role,
        seniority=seniority,
        state=normalize.normalize_state(state),
        city=city_name.lower() if city_name else None,
        end_client=(normalize.company_key(end_client) or None) if end_client else None,
        words=content_words(text or ""),
    )


def _overlap(a: frozenset[str], b: frozenset[str]) -> float:
    """Share of the smaller set found in the larger one."""
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))


def _titles_conflict(a: RoleFingerprint, b: RoleFingerprint) -> bool:
    """Each title has a word the other posting never uses: "Java Developer" and "Python
    Developer" from one vendor template. "SFMC Developer" doesn't conflict with "Salesforce
    Marketing Cloud Developer" when its text spells out Salesforce Marketing Cloud."""
    if not (a.title and b.title):
        return False
    return any(word not in b.words for word in a.title - b.title) and any(
        word not in a.words for word in b.title - a.title
    )


def similarity(a: RoleFingerprint, b: RoleFingerprint) -> float:
    """0 when the two can't be the same role; otherwise how alike their wording is (0..1)."""
    if a.state and b.state and a.state != b.state:
        return 0.0
    if a.city and b.city and a.city != b.city:
        return 0.0
    if a.end_client and b.end_client and a.end_client != b.end_client:
        return 0.0
    if a.seniority and b.seniority and not (a.seniority & b.seniority):
        return 0.0  # a senior role and a junior one
    if _titles_conflict(a, b):
        return 0.0
    if min(len(a.words), len(b.words)) < MIN_WORDS:
        return 0.0
    text = _overlap(a.words, b.words)
    if text >= STRONG_TEXT:
        return text
    # A title each side doesn't know passes; two known titles must name the same role.
    same_role = not (a.title and b.title) or _overlap(a.title, b.title) >= SAME_TITLE
    if text >= SAME_TEXT and same_role:
        return text
    same_client = a.end_client is not None and a.end_client == b.end_client
    if same_client and same_role and a.title and b.title and text >= SAME_CLIENT_TEXT:
        return text
    return 0.0
