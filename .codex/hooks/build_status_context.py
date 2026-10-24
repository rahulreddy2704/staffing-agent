"""SessionStart hook: put the text of Build Status.docx into Claude's context.

Stdlib only. Prints nothing (and exits 0) when the document is missing or unreadable.
"""

import json
import os
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])
doc = root / "docs" / "Build Status.docx"

try:
    with zipfile.ZipFile(doc) as z:
        raw = z.read("word/document.xml")
    # Word never writes a DOCTYPE here; refusing one rules out entity-expansion tricks.
    if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
        sys.exit(0)
    body = ET.fromstring(raw)
except (OSError, KeyError, zipfile.BadZipFile, ET.ParseError):
    sys.exit(0)

lines = []
for p in body.iter(W + "p"):
    text = "".join(t.text or "" for t in p.iter(W + "t")).strip()
    if text:
        bullet = p.find(f"{W}pPr/{W}numPr") is not None
        lines.append(f"- {text}" if bullet else f"\n{text}")

context = (
    "Build Status.docx (docs/), read automatically at session start. The user requires: "
    "read it before starting any task, and update it after every finished task or commit "
    "(layout and steps: memory note build-status-doc).\n" + "\n".join(lines)
)
print(
    json.dumps(
        {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context}}
    )
)
