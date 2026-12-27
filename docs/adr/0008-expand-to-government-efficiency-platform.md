# Expand from the 18th Lok Sabha to how the Union government spends and answers for it

**Status: Proposed** (27 Dec 2026). Nothing here is decided until the maintainer accepts it. Until then ADR 0001 and ADR 0002 stand as written.

After v1, Open Sabha would also show what the Union government budgeted and spent, what MPLADS money was recommended, sanctioned and paid, what auditors and parliamentary committees reported, and what procurement and grievance figures official bodies publish. The Lok Sabha Record stays the core, and new facts hang on pages that already exist: the Ministry, the Constituency and the Member. We would do this because Parliament's main work beyond passing Bills is to approve spending and check it, and a Ministry page that shows its Questions but not its Budget tells half of that.

"Efficiency" is a word for this document, not for the site. The site would show pairs of official figures and let the reader judge. It would never publish an efficiency figure, score or verdict.

What each source holds, and its terms, is in `docs/research/government-efficiency-data-sources.md`.

## What this changes in earlier ADRs

- **ADR 0001 (18th Lok Sabha only): extended, and one line reversed.** The Rajya Sabha was always due after v1. New is everything outside Parliament. MPLADS, which ADR 0001 drops, comes back, because eSAKSHI now publishes it officially and covers the whole of the 18th Lok Sabha. Development projects, the press-release timeline and social-media sentiment stay dropped. **State assemblies stay out of scope for good**, and so do State and local-body spending and audits.
- **ADR 0002 (no scores, rankings or invented figures): kept whole, and extended to Ministries.** Its rule was written for Members. It would now cover every Ministry, scheme and Constituency too.
- **ADR 0003 (load from sansad.in's page data): extended.** The new sources are spreadsheets, HTML tables and PDFs on other sites. Its method stays: keep every raw response, go gently, fail loudly when a shape changes.
- **ADR 0004, 0005 and 0006: unchanged.** ADR 0004's permission step repeats for each new source, because their terms differ.

## What does not change

- Every figure links to the official primary source it came from, with its own "data up to" date.
- No figure is invented, estimated, filled in or guessed by AI. A gap is shown as a gap.
- No ads, no paid tier, no trackers.
- No personal details: no complainant, beneficiary, worker, or individual vendor or bidder is stored or shown.
- An Indian, neutral, plainly unofficial look, with the name Open Sabha.
- Postgres, FastAPI, Next.js and the Python loader. No new service.
- No CAPTCHA, login or other access control is bypassed, and no obfuscated code is decoded to reach data. A source we can't read openly is linked, not loaded.

## How spending facts are shown

Each fact is a pair of official figures side by side, with what each one means and who is responsible for it.

| Shown | Official pair | What must be said beside it |
|---|---|---|
| Budget and spending of a Ministry, by Demand | Budget Estimate and Actuals to date (CGA) | Unaudited and provisional; how far through the financial year it is; the Budget Estimate excludes Supplementary Demands |
| MPLADS of a Member's Constituency | Entitlement, recommended, sanctioned, paid (eSAKSHI) | Who does each step: the Member only recommends, the District Authority sanctions, the Implementing Agency completes |
| Audit | Reports tabled on a Ministry, with the date sent and date tabled (CAG) | Title and link only; no summary of findings |
| Committee follow-through | A committee's report and its later Action Taken report (sansad.in) | Title, dates and link; whether the government accepted a recommendation is in the report, not on our page |
| Procurement | Order volume and value (GeM) | Whole platform only, as published |
| Grievances | Received, disposed and pending by department (CPGRAMS) | Disposals include cases carried over from earlier years |
| Parliament | Sittings, Questions and Bills | As in v1 |

The rules behind the table:

1. **A percentage only where the source gives it, or as a plain division of two figures shown beside it.** The CGA's own file shows 221060% for one Department's Capital spending, so a percentage never stands alone.
2. **No sorting, colouring or labelling by performance.** Lists run by name or Demand number. No red and green, no "best" or "worst", and no "unspent" as a verdict: low spending in October can be the plan.
3. **No comparison of unlike things.** There is no average across Ministries, whose work differs. MPLADS gets no House average at first, because sanction and payment are not the Member's acts.
4. **No official score is republished either.** DARPG's GRAI ranking of departments and the SDG India Index are official but are still composite scores. We link to the report and don't show the rank.
5. **"Not published" is said out loud.** Tender cycle time, for example, is a fair measure, but its dates sit behind a CAPTCHA. The page says so rather than using a substitute.

We rejected a composite efficiency score, a Ministry league table and a "money wasted" total. Any weighting is disputable, and none has an official source. We also rejected a separate site for spending, which would lose the link between a Ministry, its Minister, its Questions and its money, and secondary sources such as PRS or Dataful, for the reason in ADR 0002.

## Scope, in phases

Each phase starts only when the one before it is live and its own permission gate is settled. Details are in `docs/roadmap.md`.

| Phase | In scope | Gate |
|---|---|---|
| 0 | Finish and launch v1 | None: already decided |
| 1 | Union Budget and CGA spending on Ministry pages; the Rajya Sabha | Ministry of Finance permission, or advice that single linked figures don't need it |
| 2 | MPLADS; CAG and committee reports | MoSPI confirms a permitted way to read the dashboard |
| 3 | GeM totals; CPGRAMS by department | GeM's written permission; DARPG says which of its two terms applies |
| 4 | Public API and bulk downloads | Each source's terms allow redistribution |

If a gate fails, that part ships as links to the official page, or not at all. The phase's other parts go ahead. If this ADR is accepted, the glossary gains the new terms (Demand, Budget Estimate, Actuals and the like) before any code uses them.

## Consequences

- **Storage grows little if we choose what to load.** The heaviest routine item is the raw archive. A month of CGA files is under 1 MB, so the 18th Lok Sabha's term so far is some 25 MB, and the whole Expenditure Budget is one 1.9 MB spreadsheet a year. A daily copy of the CPGRAMS table would add about 50 MB a year. Audit and committee PDFs are never kept, as in ADR 0007.
- **Loader load stays small.** The Budget is yearly and the CGA monthly. CAG and committee lists need a few requests a day. The Rajya Sabha is the exception: its back-fill is likely to be about as large as the Lok Sabha's.
- **Parsing gets harder.** CGA pages are Word exports whose markup can split a number in two. So every load checks its rows against the total printed in the same file, and against the Budget's own figure for each Demand. In October 2026 all 102 agreed. A mismatch keeps the last good data and raises an alert.
- **Demand and Ministry must be mapped by hand, once a year.** Demand numbers shift between years, one Ministry can answer for several, and CPGRAMS and the CAG each use other names.
- **More permissions to ask for and to track.** v1 needs one letter. This needs up to five, and some may be refused or never answered.
- **More upkeep for one maintainer.** Seven more sites can change without notice. Each new source needs its saved responses, its tests and its alert (#14) before it is shown.
- **Free hosting is not enough for all of it.** v1 already needs a scheduler, off-server backups and an Indian region (#15, #18). Free database tiers cap storage, and the raw archive only grows. Phases 1 to 3 should fit the small server planned in #18, though this is an estimate from file sizes, not a measurement. Phase 4's downloads and API could outgrow it, and need rate limits first.
- **Neutrality gets harder to keep.** Spending figures are quoted out of context more easily than Attendance is. The explanation beside each figure is part of the feature, not decoration.
- **The site's scope statement changes.** Its About text, and the letters to the Secretariats (#17), describe a record of Parliament. Both must be updated before Phase 1 is published, since permission given for one site may not cover the other. The v1 spec (#1) also lists Committees, MPLADS and a public API as out of scope, so later phases need their own spec.
