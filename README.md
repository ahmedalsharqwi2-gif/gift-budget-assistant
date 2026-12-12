# Gift Budget Assistant

A uAgent that turns a gift budget into five concrete gift ideas, sized to the money you actually have and written for the person you are buying for.

- **Agent name:** Gift Budget Assistant
- **Agentverse address:** `agent1qvjty6nk8j7uc7cshyxznhz62nq9s232jqza3ywf8q7me2yx7wzc6v3c8a6`
- **Agentverse profile:** https://agentverse.ai/agents/details/agent1qvjty6nk8j7uc7cshyxznhz62nq9s232jqza3ywf8q7me2yx7wzc6v3c8a6/profile
- **Chat on ASI:One:** https://asi1.ai/ai/agent1qvjty6nk8j7uc7cshyxznhz62nq9s232jqza3ywf8q7me2yx7wzc6v3c8a6
- **Built for:** Merry Shipmas 2026, Fetch.ai challenge ("Get your agent hired")

## Talking to it on ASI:One

**Type `@gift-budget-assistan` before your question.** ASI:One routes a message without an @mention to your personal AI, not to this agent, so the agent never sees it.

```
@gift-budget-assistan هدية لصاحب بيحب القهوة، ١٠٠٠ جنيه
@gift-budget-assistan gift for 45 EUR, birthday, for someone who reads
```

Deployed commit: `2e3ff38`.

## What it does

You send one message: a budget, a currency, and who the gift is for. The agent:

1. Converts the budget with a live exchange rate (`open.er-api.com`, no API key).
2. Shows an editorial gift card: who it is for, the occasion, and the budget in the currency you wrote in and in USD.
3. Returns **five gift ideas**, each with a price sized to your budget, a one-line reason tied to the person and the occasion, the best version to buy, and one practical caution.
4. Marks a top pick and a bolder pick.
5. Posts the same list to a share page and returns a link you can send to someone who knows the recipient.

It replies in the language you wrote in: Egyptian Arabic or English.

## Example

Input:

```
هدية بـ 800 جنيه لحد بيحب القهوة والكتب، عيد ميلاد
```

Output (excerpt):

```
GIFT BUDGET ASSISTANT
٥ أفكار هدية
لمناسبة عيد ميلاد · ميزانية 800 جنيه
≈ $14.75 بسعر الصرف الحي

1. كوب قهوة خزفي مصنوع بإيد — حوالي 360 جنيه
   ليه دي مناسبة؟ لأنه بيحب القهوة فعلًا، فدي مش هدية شكلية؛ دي حاجة هيستخدمها كل يوم ويفتكرك مع أول فنجان.
   أحسن نسخة منها: لون هادي وسعة متوسطة، من غير شعارات كبيرة.
   خلي بالك: اتأكد إنه مناسب لغسالة الأطباق لو بيستخدمها.
```

Input:

```
gift for 45 EUR for someone who loves coffee
```

Output (excerpt):

```
GIFT BUDGET ASSISTANT
5 Gift Ideas
For no particular occasion · Budget €45
≈ $48.59 at the live rate

1. A handmade ceramic cup — about €20
   Why this works: Because they genuinely love coffee, this will not feel decorative. They will use it every day and think of you with the first cup.
   Best version to buy: A calm colour and medium size, without large logos.
   Watch out for: Check that it is dishwasher-safe if they use one.
```

## Edge cases

The agent asks instead of guessing:

- **No amount** in the message: it asks for a budget number.
- **No currency** (a bare number): it asks which currency to use.
- **Zero or negative budget**: it says that is not a budget to size and asks for a real number.
- **Unknown currency word**: it asks for the currency written clearly.
- **Very large budget**: it returns the list and says plainly that the budget does not need to be spent in full.

## Interactive card

Each reply carries two parts: a plain-text narration, and one ACP `MetadataContent` block that declares an ASI:One interactive card.

```json
{
  "card_protocol_version": "1",
  "requires_card_interaction": "true",
  "card_kind": "custom",
  "card_payload": "{ \"root\": { \"type\": \"section\", \"children\": [ ... ] } }"
}
```

The card is a `custom` element tree: a heading, the budget line, five idea blocks (title, price, reason, best version, caution), a top-pick badge and a bolder-pick badge, a price disclaimer, and a **Share this list** button whose `action.redirect` points at the share page.

If the payload ever fails validation, ASI:One falls back to the plain text reply, so the user still gets the answer.

## Run it locally

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env      # fill AGENT_SEED
python agent.py           # starts the agent with a mailbox
```

Test the answer logic without starting the agent:

```bash
python agent.py --local-test
```

That runs six sample messages (Arabic, English, and the four edge cases) and prints the reply and latency for each.

## Environment

| Variable | Purpose |
| --- | --- |
| `AGENT_SEED` | Seed phrase for the agent identity. Required for a stable address. |
| `AGENT_NAME` | Agent name, default `gift-budget-specialist`. |
| `AGENT_MAILBOX` | `true` to run with a mailbox (needed for ASI:One). |
| `MS_INGEST_KEY` | Merry Shipmas telemetry key. Hashes the sender and counts unique users. Optional; the agent runs without it. |
| `GB_SHARE_BASE` | Base URL of the share page service. When unset, replies have no share link. |
| `GB_SHARE_KEY` | Shared secret sent as `X-Share-Key` on `POST /api/share`. |

No key is committed to this repository. `.env` is ignored.

## How it is built

- `uagents` Agent with the Agent Chat Protocol (`chat_protocol_spec`), immediate `ChatAcknowledgement`, and a hard SLA guard (`AGENT_SLA_SECONDS`, default 15 s).
- One live FX call per request, cached per message only. If the rate service is down, ideas are sized to the stated budget without a conversion line, and the reply says so.
- A curated bilingual catalogue of 15 gift ideas across three budget bands; ideas are ordered by the interests detected in the message.
- Telemetry is fire-and-forget and never blocks the reply.

## License

MIT. See [LICENSE](LICENSE).
