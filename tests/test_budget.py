"""Regression tests for the Gift Budget agent.

These cover the three parsing cases that broke in production on 12 Dec 2026.
Run with:  pytest -q
"""

from agent import parse_budget, run_task

AGENT_PREFIX = (
    "@agent1qvjty6nk8j7uc7cshyxznhz62nq9s232jqza3ywf8q7me2yx7wzc6v3c8a6"
)


def test_agent_address_prefix_is_not_read_as_budget():
    """ASI:One prefixes every message with the agent's own address.

    The "1" in "agent1..." used to be parsed as the budget, so every reply
    said "budget 1". The address must be stripped before parsing.
    """
    amount, currency = parse_budget(f"{AGENT_PREFIX} هدية لصاحب بيحب القهوة، 1000 جنيه")
    assert amount == 1000.0
    assert currency == "EGP"


def test_arabic_indic_digits():
    amount, currency = parse_budget("هدية بـ ١٥٠٠ جنيه لحد بيحب القهوة")
    assert amount == 1500.0
    assert currency == "EGP"


def test_missing_currency_returns_none():
    amount, currency = parse_budget("هدية بـ 5000 لحد بيحب القهوة")
    assert amount == 5000.0
    assert currency is None


def test_zero_budget_is_refused():
    result = run_task("ميزانية ٠ جنيه لحد بيحب القهوة", sender="test")
    assert "صفر" in result["text"]


def test_card_is_compact():
    """The ASI:One card carries three short lines per idea and no badges."""
    from agent import build_card_payload, order_items

    items = order_items("mid", "هدية لحد بيحب القهوة")
    payload = build_card_payload(1000, "EGP", 20.0, "حد بيحب القهوة", "عيد ميلاد",
                                 items, "https://example.invalid/s/1", True)
    blocks = payload["root"]["children"]
    groups = [b for b in blocks if b.get("type") == "group"]
    assert len(groups) == 5
    for g in groups:
        assert len(g["children"]) == 3, g["children"]
        assert all(c["type"] == "text" for c in g["children"])
    flat = str(payload)
    assert "badge" not in flat
