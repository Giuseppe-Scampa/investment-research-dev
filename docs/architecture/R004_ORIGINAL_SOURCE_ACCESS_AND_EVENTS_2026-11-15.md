# R-004 — Real historic index sourcing: confirmed access gates (15 Nov 2026)

## Actual access review (DO NOT imply original bytes acquired)

| Provider | Relevant original material | Evidence | Legal/technical action | Gate |
|---|---|---|---|---|
| Borsa Italiana / FTSE MIB | Month-end June 2021 *BORSA SHARES CAPITALISATION – 30 JUNE 2021* original PDF has a distinct **BASKET = FTSE MIB** column for historic individual securities | https://www.borsaitaliana.it/borsaitaliana/statistiche/statistiche-storiche/capitalizzazioni/2021/202106/capitalizzazionedelleazioniquotatecopycopy.pdf | Review original downloaded PDF in `data/private`, reconcile dated document publication time, historic ISIN and licence/rights, never ingest late July data into July 1 | **UNVERIFIED**, original PDF not imported as operator-reviewed original file |
| STOXX / DAX | Historical DAX composition 2021 month ZIP files listed in its public End of Day Data page | https://www.stoxx.com/end-of-the-day-data | STOXX conditions classify composition lists, component-level data and archived index adjustments as potentially **Restricted Data**; do not scrape protected archives, bypass authentication or assume availability conveys licence | **BLOCKED_ACCESS_RIGHTS**, original files not imported |
| Euronext / CAC40 | Official historical index-review notices; historical daily constituents and adjustment data offered via Index Weightings product | https://www.euronext.com/en/products-services/euronext-index-weightings | Official product explicitly says past history is available **subject to a separate subscription**; website index data rights restrict unauthorized reuse and trading reliance | **BLOCKED_ACCESS_RIGHTS**, June 2021 complete primary membership baseline not acquired |
| S&P500 USA | Pinned pre-existing reconstructed historic ticker intervals in public B | https://github.com/kitata2/8765_sp500_pit | Need stable historical ISIN/CIK mapping, license review and delisted terminal settlement; no survivorship exception | **BLOCKED_IDENTITY_AND_PAYOUT** |

Official source/access rules (read before requests):
- STOXX site conditions: https://stoxx.com/legal/stoxx-conditions-of-use/
- STOXX guest vs registered/licensed guide: https://www.stoxx.com/help
- STOXX licence access contact form: https://www.stoxx.com/license-agreement-form
- Euronext index usage terms: https://live.euronext.com/en/products/indices/data-use
- Euronext historical constituent subscription product: https://www.euronext.com/en/products-services/euronext-index-weightings
- Euronext official index data contact: https://live.euronext.com/en/products/indices/contact
- LSEG / FTSE Russell historical constituents service: https://www.lseg.com/en/ftse-russell/index-resources/indices-subscribe-data

## Offline event reconstruction software

`investresearch-b pit-membership-events` tests an **operator-provided** complete baseline and original dated ADD/REMOVE notices, using exact original/transcription SHA-256. It enforces:
- source publication before event effectiveness;
- event effectiveness before the simulated V3 date;
- deterministic ADD/REMOVE replay independent of CSV action order;
- removal identity and issuer/venue reconciliation;
- complete source/coverage declaration for a specified interval;
- no assumption that source availability or operator claims establish licensed rights;
- output only in a NEW ignored private path, never actual prices.

Source pack schema `R004_PIT_MEMBERSHIP_EVENTS_V1`, field `market` one of `USA,ITALY,GERMANY,FRANCE`, `baseline` and `events` (notices) each have:
`source_url,original_published_on,original_effective_on,usage_rights,source_kind,original_path,original_sha256,transcription_path,transcription_sha256`.

`completeness_review` requires:
`all_notices_accounted_for_operator_claim: true`,
`coverage_end: ISO date`, `reviewer_reference: nonempty reference`.
**Completeness remains unverified externally.**

Original baseline CSV schema:
`security_key,isin,venue,sector,asset_type,oil_exposure,listing_date`.

Official notice transcription CSV schema:
`action,security_key,isin,venue,sector,asset_type,oil_exposure,listing_date`
with `action = ADD | REMOVE`.

Manual operator (only after explicit rights review):

    investresearch-b pit-membership-events \
      --pack data/private/pit/ORIGINAL_HISTORIC_EVENT_PACK.json \
      --private-root data/private/pit \
      --first-anchors 12 \
      --output data/private/pit/HISTORIC_EVENT_REPLAY_01.json

It **does not** output research-grade selections, independent PIT attestation, retested V3 portfolio statistics or V4 approval. Output `trade_ready=false` always.

## Ready-to-send enquiry for source rights

Subject: Historic index constituent data (2021–2026) — individual non-commercial research permission

Dear Index Data team,

I am conducting private, non-commercial historical research for personal investment decision support, using a reproducible, offline backtesting framework. The raw vendor data would remain private and would not be redistributed or published; the software code is separate.

Could you confirm (a) whether a historical point-in-time constituent register for [FTSE MIB / DAX / CAC 40] covering July 2021–2026 is available; (b) whether it includes contemporaneous ISINs, historical effective admission/removal dates and corporate actions, including delisted constituents; (c) whether a no-cost individual evaluation/research licence is offered; and (d) precisely which rights permit private storage, reproducible research, internal automated processing and investment decision support?

Please distinguish public documents from licensed historical feeds and state if an access fee or subscription is mandatory. No paid subscription will be activated without express approval.

Kind regards

Contacts/routes: Euronext historical index data `indexEOD@euronext.com` (official published contact), STOXX licence enquiry form above, LSEG FTSE Russell data request form above. No email has been sent by the software.

**Research decision:** Do not mutate frozen V3, do not preregister V4 until feasible authentic PIT membership+original price+corporate-action rights are demonstrated, do not count the fictional 32-name pilot as real-market evidence, do not execute trades.
