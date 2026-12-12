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
