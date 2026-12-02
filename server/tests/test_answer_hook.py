"""Validate the Dial U argument contract with nodus-answer's ARG1."""

import re
from pathlib import Path


def test_dial_answer_subroutine_receives_cdr_id_as_first_argument():
    template = Path(__file__).resolve().parents[2] / "deploy/asterisk/extensions.conf.tpl"
    body = template.read_text(encoding="utf-8")
    dial = next(line for line in body.splitlines() if "U(nodus-answer" in line)
    expanded = dial.replace("${NODUS_CDR}", "86")
    match = re.search(r"U\(([^()]*)\)", expanded)
    assert match and match[1].split("^") == ["nodus-answer", "86"]
    assert "ringanswer,${ARG1},${CHANNEL(endpoint)}" in body
