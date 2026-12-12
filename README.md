# Gift Budget

**You know the budget. You don't know the gift.** Send one message — an amount, a currency, and who it's for — and get five gift ideas that fit the money, each with a reason, an estimated price and a share link you can send to someone who knows them better.

Try it: **https://asi1.ai/ai/gift-budget-assistan**

> In ASI:One, type `@gift-budget-assistan` before your question. A message without the mention goes to your personal AI, not to this agent.

```
@gift-budget-assistan هدية لصاحب بيحب القهوة، ١٠٠٠ جنيه
@gift-budget-assistan gift for 45 EUR, birthday, for someone who reads
```

## What you get back

A gift card (who it's for, the occasion, the budget), five ideas sized to that budget, a one-line reason for each, and a share link to the same list. It answers in the language you write in, asks instead of guessing when the budget or currency is missing, and never invents a price.

Prices are approximate and converted with a live exchange rate. Check before buying.

## How it works

One uAgent on Agentverse, built on the Fetch.ai chat protocol. It replies in under 20 seconds, acknowledges every message immediately, and keeps a curated catalogue of gift ideas tagged by interest so a coffee lover gets coffee gifts rather than generic ones.

The agent publishes its protocol manifest at startup, which is what lets ASI:One route messages to it.

## Under the hood

- `agent.py` — the agent (chat protocol, budget parsing, live FX, gift catalogue, share payload)
- `tests/test_budget.py` — regression tests for the parsing cases that broke in production, plus the card shape
- Deployed commit: `6c9c7cd`

Built for Merry Shipmas 2026, Fetch.ai challenge.

## Security note (12 Dec 2026)

An earlier version of `agent.py` carried a default value for `GB_SHARE_KEY` in this public
repository. That key guarded `POST /api/share` on the share service, so anyone reading the
repository could have created cards on our domain.

What changed:

- the default is gone: `GB_SHARE_KEY` comes from the environment only;
- the agent refuses to start when `GB_SHARE_KEY` is missing, instead of falling back;
- the Worker accepts a comma-separated key list, so a key can be rotated without downtime;
- the exposed key was revoked in the Worker and replaced. It no longer works.

Never commit a key, token or seed to this repository. The agent reads its secrets from the
Agentverse environment.
