# Roadmap: from the 18th Lok Sabha to how the Union government spends and answers for it

**Phase 0 is decided** (spec #1). **Phases 1 to 4 are proposals** that depend on ADR 0008 being accepted. Facts about sources come from `docs/research/government-efficiency-data-sources.md` ("the research note").

Table names below are suggestions in the style of today's schema, and new terms are marked †. They go into `GLOSSARY.md` before code uses them.

**Effort** is relative to tickets already done: **S** is about one page or one loader step, **M** is about the size of Bills (#10), and **L** is several of those. No dates are given beyond Phase 0's target, because the gates depend on other people's replies.

| Phase | What a citizen gains | Effort | Risk | Gate |
|---|---|---|---|---|
| 0 | The Lok Sabha Record, live | M | Low | The maintainer's tasks (#15, #16, #17) |
| 1 | What each Ministry was given and spent; the Rajya Sabha | L | Medium | Finance Ministry permission |
| 2 | MPLADS by Constituency; audit and committee reports | L | High (MPLADS), low (reports) | MoSPI's answer on access |
| 3 | Procurement totals and grievance figures | S | Medium | GeM's written permission; DARPG's terms |
| 4 | Open downloads, an API and tools | M | Medium | Every source's terms |

## Rules for every phase

- **Finish before starting.** A phase starts when the one before it is live and its loads have run without a shape failure for a month.
- **A new source comes with** saved responses for tests, a "data up to" date, a check against a total the source prints, and an alert when its shape changes (#14).
- **Loads are gentle** and keep the raw response (ADR 0003). PDFs are linked, not kept (ADR 0004).
- **Never:** scores, rankings, performance colours, estimates, AI-written summaries, personal details, State or local-body data, or anything behind a CAPTCHA or login.

---

## Phase 0: finish and launch v1

**Target (spec #1): live before the 2027 Budget Session, usually late January.**

| Work | Issue | State on 27 Dec 2026 |
|---|---|---|
| Questions | #8 | PR #28 open |
| Debate participation | #9 | Not started |
| Today: Questions due and Bills that moved | #12 | Needs the lag log's results (#2) |
| Party pages and Party history | #13 | Not started |
| Loader failures open GitHub issues | #14 | Not started |
| Hosting account; domain and contact email; letter to the Secretariat | #15, #16, #17 | Only the maintainer can do these |
| Deploy | #18 | Blocked by #15 and #16 |
| Publishing-delay summary | #2 | Due after Session 9 ends on 30 Dec |
| Faster tests, builds and loads | PRs #29 to #36 | Open |

**Order.**

1. Merge PR #28, then the PRs #29 to #36 that still apply cleanly after it.
2. Do #14 next. Every later phase leans on it.
3. The maintainer's tasks run alongside, and #17 first, since a reply takes longest.
4. Then #18, #9, #12 and #13. If time runs short, the spec says to cut record types rather than move the date.

**Pipelines and entities:** those already designed. Questions, debate items and Party history join `member`, `person`, `ministry`, `sitting` and `party_snapshot`.

**Don't do yet:**

- No new source, table or page for Phases 1 to 4.
- No change to the About text's scope.
- Don't widen the letter in #17 to cover plans that aren't accepted.

---

## Phase 1: the Union Budget, CGA spending and the Rajya Sabha

Two separate parts. **Do 1A first:** it is small, and it adds the most to pages that already exist.

### 1A. Budget and spending on Ministry pages

**What a citizen sees.** A Ministry page shows its Demands†, each with its Budget Estimate†, its Actuals† to date, the month they run to, and the same point last year. Its Questions, Bills and Ministers are on the same page.

| Entity | Holds | Source |
|---|---|---|
| `demand` | Financial year, Demand number, name, `ministry_id` | Expenditure Budget (`sumsbe.xlsx`) |
| `budget_figure` | Demand, Revenue or Capital, kind (Budget Estimate, Revised Estimate, Actuals), amount in ₹ crore | Budget Statement 3 (`stat3a.xlsx`) |
| `monthly_account` | Demand, month, Revenue or Capital, Actuals to date | CGA `TotalExpenditure{yy}{mm}.HTM` |

**Pipeline.** Two loader steps: `budget`, once a year and after any correction, and `accounts`, daily in the last and first week of a month, since files appear at month end. Financial years 2024-25 onwards cover the 18th Lok Sabha: about 31 months of accounts so far, at two or three requests each.

**Checks on every load.** Demands sum to the printed total. Each Budget Estimate in the CGA file equals the Budget's own. In the October 2026 file all 102 Demands matched.

**Effort M. Risks:**

- **Permission.** The Budget site asks for the Ministry of Finance's permission to reproduce its contents. This is the gate. The CGA prints the same Budget Estimates and states no reuse terms, but that silence is not a licence.
- **Mapping Demands to Ministries** is by hand, and Demand numbers shift each year.
- **Archive gaps.** Statement 3 for 2024-25 and 2025-26 is PDF only. The 2026-27 file already holds Actuals for 2024-25 and both Estimates for 2025-26, so only the 2024-25 Estimates need the PDF.
- **Supplementary Demands** are not in the CGA's Budget Estimate, and their source was unreachable. The page must say so.

**Don't do yet:**

- No scheme-level spending or outcome targets: they come as PDFs, and no results are published to set beside them.
- No "unspent" figure, no projections and no comparison between Ministries.
- No PFMS, which was unreachable.

### 1B. The Rajya Sabha

**What a citizen sees.** Rajya Sabha Members with their State, term and Record, and the Rajya Sabha's own Sessions, Sittings, Questions and Bills.

**Entities.** `person` already holds a Rajya Sabha number (`rs_mpsno`). New are a Rajya Sabha membership (Person, State or "nominated", term start and end) and a House on `session`, `sitting`, `attendance` and Questions. **"Member" is defined in the glossary as holding a Constituency.** That definition must change first, because a Rajya Sabha Member has none.

**Pipeline.** A second set of steps over the endpoints listed in `parliament-data-sources.md`. Its Session numbers run in one series and don't restart, and its Members' terms have structured dates, which the Lok Sabha's lack.

**Effort L. Risks:**

- The change touches the central tables and nearly every page.
- The site's `/rs/robots.txt` says `Disallow: /`. The letter to the Rajya Sabha Secretariat should come first and ask about it.
- Its Members' ID numbers are thought to be separate from the Lok Sabha's, so people who sat in both Houses must be linked by hand.

**Don't do yet:**

- No earlier Lok Sabhas and no Rajya Sabha history before June 2024.
- No averages across the two Houses. Their work differs.
- No recorded votes (divisions).

---

## Phase 2: MPLADS, audit and committee reports

### 2A. Audit and committee reports

**This part has the clearest terms and the least risk, so it goes first.** The CAG allows free reproduction with credit, and committee reports come from the JSON on sansad.in that v1 already relies on.

**What a citizen sees.** A Ministry page lists CAG reports about it and committee reports on it, by title, date and link. A committee report shows its later Action Taken report† when there is one.

| Entity | Holds | Source |
|---|---|---|
| `audit_report` | Report number and year, title, type, date tabled, link | CAG list, Union reports only |
| `committee` | Name, House, code | `committee/allCommittee` |
| `committee_report` | Committee, Lok Sabha, number, subject, dates presented and laid, links, and the report it follows up | `committee/lsRSAllReports` |
| `report_ministry` | Which Ministries a report concerns, and how that was decided | Title, or by hand |

**Effort M. Risks:**

- Neither source names the Ministry in a field. A report whose Ministry is unclear appears only in the full list, never under a guess.
- The follow-up link is written in words inside the title. The loader links only an exact match and reports the rest, as ADR 0007 does for names.
- The CAG's live list held test entries. A report needs a number, a tabled date and a PDF before it is shown.

**Don't do yet:**

- No findings, amounts or "loss to the exchequer" figures from audit PDFs. They need judgement, and an error would be serious.
- No count of recommendations accepted or rejected: it is only in the PDFs.
- No committee attendance and no State audits.

### 2B. MPLADS by Constituency and Member

**What a citizen sees.** On a Constituency's page and its Member's, four figures as of a date: entitlement, recommended, sanctioned and paid. Each says who is responsible for it.

| Entity | Holds | Source |
|---|---|---|
| `mplads_snapshot` | `member_id`, date read, entitlement, amount and number of works recommended, sanctioned and completed, and amount paid | eSAKSHI dashboard |

The portal shows only the present, so history starts when loading starts, as with Party history (ADR 0003). A Vacancy and a new Member after a by-election need their own rule, since works begun by one Member are finished under the next. A Rajya Sabha Member's figures hang on their State, not on a Constituency.

**Effort M once access is settled. Risk high.** The dashboard's scripts are obfuscated, no endpoint is known, and no reuse terms were found. So the first step is a letter to MoSPI, not code. If there is no answer, the page links to the dashboard and shows no figures.

**Don't do yet:**

- No decoding of the dashboard's scripts and no driving it with a browser.
- No single works, vendors, photographs or sanction orders.
- No House average, no "percent used" and no sorting of Members by it.
- Not Dataful's tables, which are secondary (ADR 0002).

---

## Phase 3: procurement and grievances

**What a citizen sees.** A Ministry page shows grievances received, disposed and pending, for the departments it answers for. A single page shows GeM's order volume and value for the whole government.

| Entity | Holds | Source |
|---|---|---|
| `grievance_snapshot` | Department as named there, `ministry_id`, period, received, disposed, pending by age | CPGRAMS public dashboard |
| `procurement_total` | Financial year, date read, order volume and value | GeM statistics page |

**Pipeline.** Monthly reads are enough for both. The dashboard shows only the current year, so a reading on 1 January may miss the last days of December. Whether the year's final figures stay up is unknown.

**Effort S. Risks:**

- GeM requires written permission even for part of its contents. CPGRAMS's own two pages disagree on whether it does.
- CPGRAMS departments don't match Ministry names one to one.
- Its "% disposed" counts cases carried over from earlier years, so we show the counts and that note.
- The figures describe the size of the public served as much as the service. The page must not imply otherwise.

**Don't do yet:**

- No tenders, contracts or tender cycle time from GeM or CPPP: their searches need a CAPTCHA. Cycle time waits until an official open source exists.
- No names of sellers, bidders, debarred firms or complainants. The "Success Stories" in the monthly reports name people, so those reports are only linked.
- No GRAI rank or score.
- No DISHA or MGNREGA data: the first has login and CAPTCHA in its app, and the second leads to lists of individual workers.

---

## Phase 4: downloads, a public API and citizen tools

**What a citizen gains.** Bulk files of what the site shows, a documented read-only API, and simple tools: a page for "my Constituency" that gathers its Member, Record, MPLADS and Vacancies, and a permanent link to any figure with its source and date.

**Pipeline.** A nightly export from Postgres to CSV and JSON files, each with its source, reading date and terms. The API is the existing FastAPI service with versioned, rate-limited routes. No new store.

**Licence.** Exports can carry GODL-style attribution (provider, source, licence and link), but **we can't put GODL on data that isn't ours**. Of the sources above, only datasets on data.gov.in are published under GODL. So a record type is exported only where its source allows redistribution. On today's evidence that clears the CAG's list and nothing else for certain. Parliament's data allows non-commercial reuse only, which open-data licences don't.

**Effort M. Risks:** hosting cost and heavy automated use; people combining our figures into the scores we decline to make, which open data can't prevent.

**Don't do yet:**

- No accounts, alerts or "follow", which would mean storing personal data.
- No "compare" or "rank" tool, and no embeddable widget that drops the explanation beside a figure.
- No chatbot or AI summary over the data.
- No re-hosting of official PDFs.

---

## Decisions needed before Phase 1

1. **Accept, change or reject ADR 0008**, including bringing MPLADS back.
2. **Permission from the Ministry of Finance.** Write now, or first take advice on whether linked single figures need it?
3. **What to do while waiting.** Build 1A but keep it unpublished, or start with 1B or 2A?
4. **The Rajya Sabha's place.** This roadmap puts it after Budget and spending. Is that right?
5. **Hosting.** Phases 1 to 3 assume the small server of #18, not a free database tier.
