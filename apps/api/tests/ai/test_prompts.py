import pytest

from app.ai.prompts import Prompt, PromptFormatError, load_prompt, parse_prompt

VALID = """---
name: resume_parse
version: 3
---
Extract fields from the resume of $candidate.
Return JSON like {"name": "..."}.
"""


def test_parse_reads_the_header_and_text():
    prompt = parse_prompt(VALID)
    assert (prompt.name, prompt.version) == ("resume_parse", 3)
    assert prompt.id == "resume_parse@v3"
    assert prompt.text.startswith("Extract fields")
    assert len(prompt.sha256) == 64


def test_render_fills_placeholders_and_leaves_json_braces_alone():
    rendered = parse_prompt(VALID).render(candidate="Ana")
    assert "resume of Ana." in rendered
    assert '{"name": "..."}' in rendered
    with pytest.raises(KeyError):
        parse_prompt(VALID).render()


@pytest.mark.parametrize(
    "raw",
    [
        "no header",
        "---\nname: x\nversion: 1\nno closing line",
        "---\nversion: 1\n---\ntext",
        "---\nname: x\nversion: one\n---\ntext",
        "---\nname: x\nversion: 0\n---\ntext",
        "---\nname: x\nversion: 1\n---\n   ",
    ],
)
def test_malformed_prompts_are_rejected(raw):
    with pytest.raises(PromptFormatError):
        parse_prompt(raw)


def test_load_prompt_checks_the_file_name(tmp_path):
    (tmp_path / "resume_parse.md").write_text(VALID, encoding="utf-8")
    (tmp_path / "wrong_name.md").write_text(VALID, encoding="utf-8")
    assert load_prompt("resume_parse", tmp_path) == Prompt(
        "resume_parse", 3, parse_prompt(VALID).text
    )
    with pytest.raises(PromptFormatError):
        load_prompt("wrong_name", tmp_path)
    with pytest.raises(ValueError):
        load_prompt("../secrets", tmp_path)
