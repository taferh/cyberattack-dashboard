# 0033: Leak-site history since 2020 and the HHS breach portal as structured sources

- Status: accepted
- Date: 2026-12-20

## Context

The first build read only the leak-site tracker's latest listings (`recentvictims`), so the graph had a few
weeks of extortion listings, not the history since 2020 that ADR 0002 asks for. Healthcare is the sector with
the best official disclosure: under HIPAA a US organisation must report a breach of health information affecting
500 or more people to the HHS Office for Civil Rights, which lists it publicly with the number of people
affected and the report date. Both were on the source list (docs/sources.md) but not collected.

## Decision

- **Leak-site history.** ransomware.live is read month by month since January 2020
  (`feeds.ransomware_live_months`). Each month is cached in the private work folder with listing metadata only
  (no descriptions, screenshots or leak-site links); past months are fetched once, the last two again on every
  run because listings arrive late. A month that fails is reported in the run report and retried next run.
  The claims stay `claimed` with the attacker as speaker, so these victims stay anonymous unless another source
  names them (ADR 0021).
- **HHS OCR breach portal.** The current list and the archive are exported as CSV through the portal's form
  (`feeds.hhs_breaches`) and converted by `converters/hhs_breach.py`:
  - only rows whose type of breach includes "Hacking/IT Incident", submitted since 2020;
  - the covered entity is the victim, in the US, named: the report is the organisation's own, published by a
    regulator, so the claims are `confirmed` with the victim as speaker;
  - names that look like a person (individual practitioners report too) are dropped, never stored;
  - "Individuals Affected" becomes `cy:recordsLeaked`. It counts people, not records; the methods page says so;
  - the submission date becomes `cy:disclosureDate`. The portal has no attack date, so the merge step's
    60-day window (ADR 0011) matches it to news reports of the same attack only when those are near the report;
  - business associates get no sector, since many are not health firms; the free-text description is not read.

## Consequences

- The dashboard covers extortion listings since 2020 and gains a large set of named, confirmed US healthcare
  attacks with impact figures, which makes the impact and disclosure views (questions 3 and 4) much less empty.
- It also adds a strong reporting bias: US healthcare is over-represented because the law makes it visible.
  The methods page says so; the views do not correct for it.
- The first run after this change fetches about 84 months from ransomware.live; later runs fetch two.
- Both sites are reached by URL shapes and a form that can change. A change fails that source only, with the
  reason in the run report.
