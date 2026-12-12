# Share service (Cloudflare Worker)

The public result page behind every share link the agent returns:
`https://gift-budget-share.alsharqwi4.workers.dev/s/<id>`.

`worker.js` is the exact bundle deployed on 12 Dec 2026. It is kept here because the
Worker had no source of record anywhere else.

- `SHARE_KEY` is a Worker secret (comma-separated list of accepted keys), never a value
  in this file. `POST /api/share` requires the `X-Share-Key` header.
- `STORE` is a Durable Object namespace (`ShareStore`) that holds the stored card.
- `PUBLIC_ORIGIN` is a plain-text variable; empty means "use the request origin".
- Card pages are `noindex, nofollow` and show only the occasion and the ideas: no names,
  no contact details, no images.

To deploy a change: `PUT /accounts/<account_id>/workers/scripts/gift-budget-share` with
`metadata` (main_module `worker.js`, compatibility date, the `PUBLIC_ORIGIN` and `STORE`
bindings) plus the `worker.js` part.
