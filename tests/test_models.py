import pytest
from pydantic import ValidationError

from reviewer.models import Category, Finding, Severity, Verdict

BASE = {"path": "a.py", "line": 1, "title": "t", "message": "m"}


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("High", Severity.high),
        ("CRITICAL", Severity.critical),
        ("moderate", Severity.medium),
        ("info", Severity.low),
        ("weird", Severity.medium),
    ],
)
def test_severity_is_normalized(raw, expected):
    f = Finding(**BASE, severity=raw, category="bug", confidence=0.9)
    assert f.severity is expected


def test_category_and_confidence_are_normalized():
    f = Finding(**BASE, severity="low", category="Performance", confidence=85)
    assert f.category is Category.performance
    assert f.confidence == 0.85


def test_verdict_severity_optional():
    assert Verdict(id=0, keep=True, severity="").severity is None
    assert Verdict(id=0, keep=True, severity="High").severity is Severity.high


def test_invalid_confidence_still_rejected():
    with pytest.raises(ValidationError):
        Finding(**BASE, severity="low", category="bug", confidence=-1)
