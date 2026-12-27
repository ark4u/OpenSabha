# Government spending, audit, procurement and grievance data sources: what exists, in what form

Research date: 2026-12-27. Every source in the reference list at the end was accessed on 2026-12-27, unless its entry says otherwise. Claims carry reference tags like [G12]. They start with G so they can't be confused with the [R…] tags of `parliament-data-sources.md`.

Scope: facts about what official bodies of the Union government publish on spending, MPLADS, audit, procurement, schemes and grievances: in what format, how fresh, how far back, and under what terms. For Parliament itself, only what `parliament-data-sources.md` does not already say. No product decisions.

## How this was checked

- **Primary sources first.** I fetched each site's public pages with `curl`, with no login and a browser-like User-Agent, and read the HTML, spreadsheets, PDFs and public JavaScript bundles. Where a bundle names an endpoint I did not call, this note says so.
- **What I did not do.** I did not sign in, request an OTP, solve or bypass a CAPTCHA, use an API key or token found in a bundle, turn off TLS certificate checks, or call any endpoint behind those controls. I did not decode the obfuscated MPLADS scripts (section 2).
- **One network, one day.** "Unreachable" means a timeout or refused connection from one network on 2026-12-27. The site may work elsewhere, for example from inside India. I did not test that.
- **Web search** was used only to find pages. A claim that rests on search-result text alone is marked unverified.
- **Licence notes are not legal advice.** They quote or summarise what each site says about its own content.

**General caveat.** Of these sites, data.gov.in is the only one I found advertising a public API, and it needs a key. Everything else here is a web page, a file, or an undocumented internal call. None carries a contract, so any of them can change without notice.

### Confidence levels

- **High:** I fetched the data itself and read its contents.
- **Medium:** I read the page or file that holds the data, but some fact that matters is unverified.
- **Low:** I saw only the entry point, or the data sits behind a gate.

---

## Summary table

| Source | Owning body | Format | Freshness / lag (observed) | History depth | Reuse terms | Personal data | Confidence |
|---|---|---|---|---|---|---|---|
| Union Budget, Expenditure Profile and Expenditure Budget [G1][G2] | Ministry of Finance (Budget Division) | PDF; most tables also XLSX | Yearly, 1 February; one revision a year (Revised Estimates) | Archive links to 1996-97 on the site; 1947-1995 linked to dea.gov.in, not reached | **Reproduction needs the Ministry's permission** [G6] | None seen | High (data); reuse blocked without permission |
| Output Outcome Monitoring Framework [G5] | Ministry of Finance, with DMEO (NITI Aayog) | PDF, 302 pages | Yearly, with the Budget | From 2017-18, by its own preface | as the Budget | None seen | High (targets); no results found in it |
| CGA monthly accounts [G7][G8] | Controller General of Accounts, Ministry of Finance | HTML exported from Word | End of the following month | Monthly pages from 1998-99 listed; by Demand checked for Sep 2017 on | "All rights reserved"; no reuse terms found [G10] | None seen | High |
| PFMS [G11] | Controller General of Accounts | Unknown | Unknown | Unknown | Unknown | Payment look-ups are about individuals | **Unreachable** |
| MPLADS eSAKSHI dashboard [G13] | Ministry of Statistics and Programme Implementation (MoSPI) | HTML dashboard; obfuscated scripts | "Real time", from users' own entries | From 1 Apr 2023 only | None found | Work records may show vendors and photographs (unverified) | Medium (definitions); Low (machine access) |
| CAG audit reports [G16][G17] | Comptroller and Auditor General of India | HTML list; PDF reports | Listed by the date tabled | Union list: 516 entries; older than 2009 on a separate page | **Free reproduction** with accuracy and acknowledgement [G19] | Reports can name officials and firms (unverified) | High (list); Medium (quality) |
| Committee reports, Lok Sabha side [G20] | Lok Sabha Secretariat | JSON list; PDF reports | A report presented 23 Dec 2026 was listed by 27 Dec | Public Accounts Committee: 641 reports over all Lok Sabhas | Lok Sabha terms, see `parliament-data-sources.md` section 11 | None in the list | High |
| Committee reports, Rajya Sabha side [G21] | Rajya Sabha Secretariat | JSON (one call checked) | Unverified | Unverified | Rajya Sabha terms, same section | Unverified | Medium |
| GeM statistics page [G22] | Government e Marketplace (Section 8 company, Department of Commerce) | HTML, six headline figures | Page says "Last Updated: 27-Dec-2026"; figures carry no date of their own | Last and current financial year only | **Prior written permission** needed [G24] | None | High |
| GeM contract search [G23] | as above | HTML form | Contracts older than 2 days | Unverified | as above | Seller and buyer details likely (unverified) | **CAPTCHA-gated** |
| CPPP tenders and awards (now "GeM-CPPP") [G25] | NIC, with the Department of Expenditure | JavaScript app | Unverified | Unverified | Permission of the publishing organisation needed [G26] | Bidder and winner names (unverified) | **CAPTCHA-gated** |
| CPGRAMS dashboard [G27] | Department of Administrative Reforms and Public Grievances (DARPG) | HTML table | Runs to the day before; figures moved within the hour | Current calendar year only | Two of its pages disagree [G30] | None in the table | High |
| CPGRAMS monthly reports [G28][G29] | DARPG, through PIB | PDF; press release HTML | About a month or more after month end | Monthly since May 2022 (inferred from numbering) | as above, unverified for the PDFs | **Yes: names and cases of complainants** | High |
| DISHA [G31] | Ministry of Rural Development | JavaScript app with Power BI | Unverified | Unverified | Not read | Unverified | **Login and CAPTCHA in the app** |
| NITI Aayog portals [G33] | NITI Aayog | HTML and JavaScript apps | Unverified | Unverified | Free after asking permission by mail [G34] | None seen | Low |
| data.gov.in [G35] | NIC, Ministry of Electronics and IT | CSV/XLS/API (key needed) | Varies by dataset; often one-time uploads | Varies | GODL-India; robots.txt disallows all crawling | Excluded by the licence | Medium |
| RBI database and Handbook [G36][G37] | Reserve Bank of India | App (DBIE); XLSX (Handbook) | Handbook yearly; files stamped 31 Jul 2026 | Unverified | **Free reproduction** with acknowledgement, unmodified [G38] | None | Medium |
| myScheme [G39] | Digital India Corporation | HTML app | Unverified | Current only | Copyright tab not readable without a browser | None in scheme pages | Low |

---

## 1. Union Budget and expenditure

### Union Budget (`indiabudget.gov.in`)

- **What is there.** The home page links every Budget document for 2026-27 as a file [G1]. The ones that hold expenditure figures are:
  - Budget at a Glance (`doc/Budget_at_Glance/bag*.pdf` and `.xls`);
  - the Expenditure Profile (`doc/eb/stat*.pdf` and `.xlsx`), whose **Statement 3** is "Expenditure of Ministries and Departments", 4A is Centrally Sponsored Schemes and 4B is Central Sector Schemes;
  - the Expenditure Budget by Demand (`doc/eb/sbe1` to `sbe102`, PDF and XLSX), and the whole as `allsbe.pdf`;
  - the Demands for Grants as presented (`doc/eb/alldg.pdf`), which is PDF only;
  - Budget Highlights (`doc/bh1.pdf`), PDF only.
- **Shape.** Statement 3 has one block per Demand, 102 in all, in crore rupees. Each has Revenue, Capital and Total for four columns: Actuals 2024-25, Budget Estimates 2025-26, Revised Estimates 2025-26 and Budget Estimates 2026-27 [G2]. So each year's Budget also gives the final Actuals of two years before.
- **Ministry and Demand are not the same.** A Ministry can answer for several Demands, and a Demand is usually one Department. `sumsbe.xlsx` groups the Demands under their Ministries [G3].
- **PDF outranks the spreadsheet.** The site says its Excel data "has been generated from System" and that "in case of any inconsistency, pdf files will be treated as final" [G6].
- **Parsing hazards [G2].**
  - Nil values are "..." rather than 0, and some numbers are text with trailing spaces.
  - The server answers 404 to an HTTP `HEAD` for the current `sbe*.xlsx` files, but 200 to a `GET` of the same address.
- **Archive [G4].** "Previous Union Budgets" links each year back to 1996-97 on the site, and 1947-1995 to `dea.gov.in`. Spreadsheets are uneven in the archive. Statement 3 was available as XLSX for 2019-20 and 2020-21, and as XLS for 2022-23. It was **PDF only** for 2024-25 and 2025-26: the archive pages name an XLSX, but fetching it gave 404.
- **Outcome Budget [G5].** From 2026-27 it is presented as the **Output Outcome Monitoring Framework**. It covers 172 schemes with an outlay of ₹500 crore or more, with outlay, output and outcome indicators and **targets**. It is a PDF of tables. I found no matching publication of the results achieved.
- **Supplementary Demands for Grants.** Parliament can add to the Budget during the year. The official documents are on `dea.gov.in`, which **could not be read**: its TLS certificate chain failed verification, and I did not bypass that [G12]. Search results say the first batch for 2026-27 was tabled on 21 Dec 2026 (unverified).
- **Reuse terms [G6].** "This contents of this website may not be reproduced partially or fully, without due permission from Ministry of Finance, Govt. of India. If referred to as a part of another publication, the source must be appropriately acknowledged." No robots.txt (404).

### CGA monthly accounts (`cga.nic.in`, also `cga.gov.in`)

- **Address.** `https://cga.nic.in/MonthlyReport/Published/{month}/{yyyy-yyyy}.aspx`, for example `/10/2026-2027.aspx` for accounts up to October 2026 [G7].
  - That page holds an `<iframe>` whose address is `/writereaddata/MonthAccount/{month}{year}/DATA{yy}{yy}.htm`.
  - Beside that file sits `TotalExpenditure{yy}{mm}.HTM`, which is **expenditure by Demand for Grant** [G8].
- **Shape of the Demand file [G8].** For each Demand: Budget Estimate, Actuals from April to the month, that as a percentage of the Budget Estimate, and the same percentage a year earlier. Each splits into Revenue and Capital. All amounts are in crore rupees, net of receipts and recoveries.
- **It matches the Budget exactly.** I compared the Budget Estimates in the October 2026 file with Statement 3 of the 2026-27 Budget. All **102 of 102 Demands** agree to within ₹0.01 crore, and the totals agree at ₹53,47,314.81 crore [G2][G8]. The Demand number is therefore a sound key between the two, within one year. Across years the numbers shift: Civil Aviation was Demand 9 in 2017-18 and is Demand 8 in 2026-27.
- **Lag, measured from the server's `Last-Modified` header [G8].** Each month's file dates from the end of the following month, between about 4 and 5 pm IST. April's fell on the first working day after it, because 31 May 2026 was a Sunday:

| Accounts up to | File last modified |
|---|---|
| Apr 2026 | 1 Jun 2026 |
| May 2026 | 30 Jun 2026 |
| Jun 2026 | 31 Jul 2026 |
| Jul 2026 | 31 Aug 2026 |
| Aug 2026 | 30 Sep 2026 |
| Sep 2026 | 30 Oct 2026 |
| Oct 2026 | 30 Nov 2026 |

  November 2026 was not out on 27 Dec 2026.
- **History.** The site's month and year picker offers 1998-99 onwards. September pages for 1999-2000, 2000-01, 2005-06, 2010-11 and 2015-16 all answered [G7]. The Demand file exists for Sep 2017, Sep 2020 and Sep 2025, and the Sep 2017 one has the same columns as today's. The older pages (1999, 2010) use a different file, `MainFile.html`, whose contents I did not parse.
- **What the figures are not [G7].**
  - "Actuals are unaudited provisional figures."
  - The CGA says a fiscal deficit shown during the year "is not necessarily an indicator of fiscal deficit for the year".
  - The Budget Estimate column stayed at the original Budget in every file from April to October. I found no sign that it follows Supplementary Demands.
  - Percentages can mislead on their own. For October 2026, Capital spending of the Department of Food and Public Distribution is shown as 221060% of its Budget Estimate, and the Cabinet Demand (no. 50) has **negative** Actuals of ₹-1,168.77 crore against ₹1,102.00 crore.
- **Parsing hazards.** The files are Word exports. Tags can split a number: Revenue Receipts for September 2026 come out as "1 756820" for 1756820. The files declare no reliable encoding, and their "last saved" metadata can be months old.
- **Annual accounts.** The home page offers Finance Accounts, Appropriation Accounts and Accounts at a Glance through form posts [G9]. Appropriation Accounts compare each grant with what was spent, after audit. I did not open them: **format and depth unverified**.
- **Reuse terms [G10].** The Terms of Use say nothing on reproducing the CGA's own content. The footer says "All rights reserved". No robots.txt (404).

### PFMS (`pfms.nic.in`)

- **Unreachable.** `pfms.nic.in`, `www.pfms.nic.in` and `elekha.nic.in` timed out or refused connections [G11].
- A related public page, `gifmis.cga.gov.in/SitePages/SchemeListing.aspx`, answered. It searches scheme names and codes by grant, scheme type and financial year [G11]. I did not submit the form.
- Its menu shows what PFMS offers the public: "Know Your Payment", "Track NSP Payments" and "DBT Status Tracker". These look up **one person's payments**.
- Whether any spending report is public without a login is **unverified**.

## 2. MPLADS (`mplads.mospi.gov.in`, eSAKSHI)

- **Address.** The old `mplads.gov.in` is unreachable [G15]. The Scheme's portal is `https://mplads.mospi.gov.in/`, with a public dashboard at `/digigov/dashboard.html`, "revamped" in March 2026 [G13][G14].
- **What the dashboard shows.** For each House: Allocated Limit, Works Recommended, Works Sanctioned, Works Completed and Total Expenditure [G13]. The press release says it has drill-down tabs [G14]. How far they go (Member, Constituency, single work) is **unverified**.
- **What each figure means, in MoSPI's own words [G13].**

| Figure | Who enters it | What it is |
|---|---|---|
| Allocated | MoSPI | The Member's entitlement, ₹5 crore a year since 2011-12 |
| Recommended | The Member | Works recommended. MoSPI says this "indicates the utilisation of the allocated amounts" |
| Sanctioned | The District Authority | Works approved after feasibility checks |
| Completed | The Implementing Agency | Only works the agency has marked complete on the portal |
| Expenditure | Implementing Agencies, who raise the payment requests | "total vendor payments released against completed/ongoing works" |

  So sanction, completion and payment are the acts of district officials and agencies, not of the Member.
- **History [G13].** eSAKSHI began on 1 April 2023. For the 17th Lok Sabha only 2023-24 is there, and nothing before 2023-24 for Rajya Sabha Members. The Scheme was suspended from 6 April 2020 to 9 November 2021. The whole of the 18th Lok Sabha falls inside eSAKSHI.
- **Machine access: unverified.** The dashboard's own scripts (`preLoginDashboard.js`, `loksaba.js`, `rajyasaba.js`) are **deliberately obfuscated** [G13]. I did not decode them, so I name no endpoint. The CAPTCHA and OTP on the site's home page belong to the citizen login. I found no download, API or robots.txt (the address returns a login page).
- **Reuse terms.** None found. The footer says "Content Owned by Ministry of Statistics and Programme Implementation", and that Tata Consultancy Services maintains the site.
- **Other routes.**
  - data.gov.in may hold older MPLADS datasets. I did not confirm one.
  - `mospi.gov.in/dashboard/dashboard/mplads` is a JavaScript page. Search text says it still shows 16th Lok Sabha figures (unverified).
  - Dataful resells constituency-level MPLADS tables. It is secondary.
- **Personal data.** Agencies upload photographs and sanction orders, and payments go to vendors [G13]. A work-level record could name private vendors. The contact address on the site is an office one.

## 3. Audit and parliamentary oversight

### CAG audit reports (`cag.gov.in`)

- **List.** `https://cag.gov.in/en/audit-report` shows 2,800 reports, 10 to a page. Adding `?gt=50` keeps the Union ones: **516 on 52 pages** [G16]. Filters cover government, Union department, sector, report type (Compliance, Financial, Performance) and year. The rest are for States and local bodies.
- **Fields on a report's page [G17].** Title, date tabled, date sent to the government (blank in the one I read), government type, Union department, sector, and a PDF. The PDFs are served from `d1jmc0u14z2tmp.cloudfront.net`, not from a government domain.
- **No Ministry field.** "Union Department" is a coarse audit category (Civil, Commercial, Railways, Defence, Direct Tax and so on). The Ministry appears only in some titles, such as "Union Government Ministry of Finance Report No. 6 of 2026".
- **Data quality [G16].** The live list contained **test entries** on 27 Dec 2026, titled "DEmo", "dfbgdfbgdbgd" and "rfggtrgtrg". Some reports appear twice, and some Union entries have no PDF or date.
- **Tabling status [G18].** `https://cag.gov.in/en/status-of-audit-reports` lists reports with the date sent to the government and the date tabled, or "Yet to be tabled". Every row I saw was for a State or Union Territory; I found no Union row.
- **Findings are prose.** Amounts and recommendations are inside the PDFs. I found no structured list of findings or of the government's replies. The CGA's Audit Para Monitoring System (`apms.nic.in`) was unreachable [G11].
- **Reuse terms [G19].** "Material featured on CAG website may be reproduced free of charge", accurately, not in a derogatory or misleading context, with the source prominently acknowledged. Third-party material is excluded. robots.txt disallows only the admin paths.

### Committee reports on `sansad.in`

**Lok Sabha side [G20].** The page `sansad.in/ls/committee/financial-committees/…` calls a JSON list with no login:

`GET https://sansad.in/api_ls/committee/lsRSAllReports?house=L&lsNo=18&committeeCode=26&…&page=1&size=10&locale=en`

- **Fields:** `reportNo`, `SubjectOfTheReport`, `CommitteeName` (padded with spaces), `Loksabha`, `PresentedInLS`, `LaidInRS`, `PresentedToSpeaker`, `url` and `urlH` (PDFs). There is **no Ministry field**, though the call takes a `departmentId`.
- **Counts for the 18th Lok Sabha:** 595 reports in all, of which Public Accounts (code 26) 59 and Estimates (code 10) 10. Public Accounts has 641 over all Lok Sabhas.
- **Freshness:** Public Accounts report no. 59 was presented on 23 Dec 2026 and was listed on 27 Dec.
- **Follow-through is published, but as free text.** A committee issues a second report on what the government did about the first. Its subject reads, for example, "Action Taken by the Government on the Observations/Recommendations of the Public Accounts Committee contained in their One Hundred and Eighth Report (Seventeenth Lok Sabha) on …". The earlier report's number is **in words, inside the title**. The replies themselves (accepted, not accepted, awaited) are inside the PDF.
- **Other calls:** `committee/allCommittee` (names and codes) and `committee/lokSabha?commCode=26` (each committee's yearly terms) answered. The bundle also names `committee/schedule` (meetings) and `committee/subjects`, which I did not call.

**Rajya Sabha side [G21].** The bundle calls `https://integration.rajyasabha.digital/committee-integration/api/v1/web/…`, marked as needing no authorisation. I called one, `GetcommitteeCategory`, and it answered 200. `committee-reports` and `get-ministry-reports` are named but **unverified**.

## 4. Public procurement and contracts

### GeM (`gem.gov.in`)

- **Statistics page [G22].** `https://gem.gov.in/statistics` gives platform totals as plain HTML. On 27 Dec 2026 it showed:

| Figure | Last financial year | Current financial year |
|---|---|---|
| Order volume | 75,76,591 | 47,88,398 |
| Order value (₹ crore) | 5,02,613 | 4,07,776 |

  It also gives the number of buyers and categories and the share of order value from small enterprises. There is **no breakdown by Ministry** and no date beside the figures.
- **Contract search [G23].** `https://gem.gov.in/view_contracts` searches by category, buyer, organisation and date, for contracts more than 2 days old. **Every search form asks for a CAPTCHA.** I did not go past it.
- **Reuse terms [G24].** "Contents of this website may not be reproduced partially or fully without due permission in writing in advance". Direct links are allowed without permission, and GeM asks to be told of them. robots.txt disallows only `/cgi-bin/` and `/resources/` for general crawlers.

### CPPP (`eprocure.gov.in`)

- `https://eprocure.gov.in/cppp/` is now a JavaScript app titled **GeM-CPPP** [G25]. Its bundle has public pages for active tenders, results of tenders (Award of Contract, or "AoC") and historical AoC search.
- **CAPTCHA-gated.** The code of all three pages includes a server-checked CAPTCHA. I called no search endpoint.
- **Useful reports are not marked public.** The bundle has pages for organisation-wise tenders and awards, single-bid tenders and quarterly spend. Unlike the public pages, none is marked "anonymous". Whether they open without a login is **unverified**.
- **Tender cycle time.** It would need each tender's publication date and award date. Both seem to sit behind the CAPTCHA. **I found no open source for it.**
- **Reuse terms [G26].** Free reproduction only "after taking proper permission from the respective Organisation / Department". No robots.txt (404).
- **Personal data.** Awards name the winning bidder, who can be a sole proprietor. Debarment lists name firms and people. Field-level contents are unverified.

## 5. Schemes and dashboards

- **DISHA [G31].** `https://disha.gov.in/` is the Ministry of Rural Development's site for the District Development Coordination and Monitoring Committees. Its bundle has login, OTP and CAPTCHA calls and an embedded Power BI view. Public pages exist for schemes, circulars and nominated members. Which dashboards are open is **unverified**. `rural.nic.in` and `dashboard.rural.nic.in` were unreachable.
- **MGNREGA [G32].** `https://nrega.dord.gov.in/` answered and links to national reports and to **muster rolls**. By their name these are lists of individual workers; I did not open them. `nrega.nic.in` gave 503.
- **NITI Aayog [G33].** `nitiforstates.gov.in`, `sdgindiaindex.niti.gov.in` and `ndap.niti.gov.in` (the National Data and Analytics Platform) answered, but only as JavaScript shells. Their data, dates and access rules are **unverified**. `dmeo.gov.in` gave HTTP 500. The SDG India Index, as its name says, is a composite index.
  - **Reuse terms [G34]:** free "after taking proper permission by sending a mail to us".
- **data.gov.in [G35].**
  - The licence is GODL-India, described in `parliament-data-sources.md` section 11.
  - Its API needs a key from a registered account.
  - robots.txt still says `User-agent: *` / `Disallow: /`.
  - On 27 Dec 2026 the API page listed "0 of 0 API(s)", and the footer called the site "a sandbox environment created for testing and demonstration purposes only". Both may be temporary.
  - **GODL covers what is published there.** I found no statement applying GODL to any other site in this note.
- **myScheme [G39].** `https://www.myscheme.gov.in/` describes Central and State schemes and who is eligible. It holds no spending or delivery figures that I found. robots.txt allows crawling. Its copyright text loads only in a browser, so I did not read it.
- **Ministries' annual reports.** Each Ministry publishes its own on its own site, usually as a PDF. I found no common index and did not survey them: **unverified**.

## 6. Grievances and macro indicators

### CPGRAMS

- **Dashboard [G27].** `https://pgportal.gov.in/darpgdashboard` is a plain HTML table, open to the public. For each department it gives grievances received, disposed, percent disposed, and pending for 0-60, 60-180, 180-365 days and more than a year. A second table covers States and Union Territories.
  - It covers 1 January to the day before. The figures still moved between two fetches within the hour (Rural Development received went from 78,119 to 78,120).
  - **The percentage has a trap.** A footnote says "Disposals include the carry forward receipts of the previous year(s)", so disposed is not a share of the same grievances received.
  - Rows are departments, and some are parts of one ("Financial Services (Banking Division)"). They do not match Ministry names one to one.
  - A count of grievances follows the size of the public a department serves. The largest is Labour and Employment, at 3,76,860.
- **Monthly reports [G28][G29].** DARPG issues one for Central Ministries and one for States, as PDFs on `static.pib.gov.in` with a PIB press release. The June 2026 Central report has 66 pages. July 2026 was the 51st; search text mentions a 53rd, for September 2026 (unverified). I found none for October or November 2026.
  - They include a ranking: the **Grievance Redressal Assessment and Index (GRAI)**, a weighted score from 11 indicators. It is a composite score made by the government itself.
  - **Personal data:** the "Success Stories" name individual complainants, with their home State and details of their case, including sums paid to them.
- **Reuse terms conflict [G30].** The Website Policies page allows free reproduction with acknowledgement. The Disclaimer page says the same, but "after taking proper permission by sending a mail to us". No robots.txt (404).

### RBI

- **DBIE [G36].** `https://data.rbi.org.in/` answered as a JavaScript app. The old `dbie.rbi.org.in` did not. The bundle calls internal gateway services and includes CAPTCHA code. I called none of them: **unverified**.
- **Handbook of Statistics on Indian Economy [G37].** The page links each table as an XLSX on `rbidocs.rbi.org.in`, with names stamped 31 July 2026. I did not open the tables.
- **Reuse terms [G38].** RBI website material "may be reproduced accurately and without modification, subject to appropriate acknowledgement".
- **Level.** These are figures for the whole economy or government, not for a Ministry or Constituency.

## 7. Rajya Sabha: what this adds

`parliament-data-sources.md` already covers Rajya Sabha Members, sittings, debates, Questions, Bills and Attendance. New here:

- Committee reports have their own service (section 3) [G21].
- MPLADS treats the Houses differently. A Rajya Sabha Member recommends works in one or more districts of the State that elected them, and a nominated Member in districts of any one State [G13]. A Rajya Sabha Member's MPLADS record has **no Constituency**.
- `https://sansad.in/rs/robots.txt` was found to say `Disallow: /` on 2026-12-18 [R55 in that note]. I did not recheck it.

## 8. Reuse terms side by side

| Terms | Sources |
|---|---|
| Free reproduction, with accuracy and acknowledgement | CAG [G19]; RBI [G38]; GODL-India datasets on data.gov.in [G35] |
| Free, but the site also asks for permission by mail | CPGRAMS (its pages disagree) [G30]; NITI Aayog [G34] |
| Permission needed first | Union Budget [G6]; GeM [G24]; CPPP [G26] |
| Non-commercial research, review and news reporting without permission | Both Houses' Secretariats (`parliament-data-sources.md` section 11) |
| Nothing found on reuse | CGA [G10]; MPLADS [G13]; DISHA, myScheme (not read) |

---

## Biggest unknowns and what to check next

1. **Union Budget permission.** The site's policy requires it. Whether publishing single figures with a link counts as "reproducing" its contents is a legal question this note can't answer.
2. **MPLADS machine access.** Whether the dashboard has a stable, permitted way to read figures for each Member. Asking MoSPI is the only route that needs no decoding of obfuscated scripts.
3. **Supplementary Demands.** Whether `dea.gov.in` publishes them in a form that can be read by Demand number.
4. **Appropriation Accounts.** Format, depth and lag of the audited figures.
5. **Action-taken links.** How reliably a committee's follow-up report can be matched to the earlier one from its title.
6. **Procurement by Ministry.** Whether GeM or CPPP publishes any breakdown by Ministry without a CAPTCHA.
7. **Reachability from India.** Recheck `pfms.nic.in`, `mplads.gov.in`, `rural.nic.in`, `apms.nic.in` and `dea.gov.in` from an Indian network.
8. **CPGRAMS history.** Whether the dashboard keeps past years anywhere, or shows only the current one.

---

## References (all accessed 2026-12-27)

- [G1] `https://www.indiabudget.gov.in/` (document links for 2026-27); `https://www.indiabudget.gov.in/robots.txt` → 404
- [G2] `https://www.indiabudget.gov.in/doc/eb/stat3a.xlsx` (downloaded and read); `https://www.indiabudget.gov.in/doc/eb/sbe25.xlsx`; `HEAD` and `GET` compared on `sbe1.xlsx`, `sbe2.xlsx` and `allsbe.xlsx`
- [G3] `https://www.indiabudget.gov.in/doc/eb/sumsbe.xlsx`
- [G4] `https://www.indiabudget.gov.in/previous_union_budget.php`; `https://www.indiabudget.gov.in/budget{year}/doc/eb/stat3a.{xlsx|xls|pdf}` for 2019-20, 2020-21, 2022-23, 2024-25 and 2025-26
- [G5] `https://www.indiabudget.gov.in/doc/OutcomeBudgetE2026_2027.pdf` (302 pages; preface and contents read)
- [G6] `https://www.indiabudget.gov.in/website-policies.php`
- [G7] `https://cga.nic.in/MonthlyReport/Published/10/2026-2027.aspx`, also `/9/2026-2027.aspx`, `/11/2026-2027.aspx` (no accounts yet) and September of 1999-2000, 2000-2001, 2005-2006, 2010-2011, 2015-2016, 2020-2021 and 2025-2026
- [G8] `https://cga.nic.in/writereaddata/MonthAccount/102026/TotalExpenditure2610.HTM`, and the same file for Apr to Sep 2026, Sep 2025, Sep 2020 and Sep 2017
- [G9] `https://cga.nic.in/index.aspx` (Accounting Information form)
- [G10] `https://cga.nic.in/Page/Terms-of-Use.aspx`; `https://cga.nic.in/Page/Privacy.aspx`; `https://cga.nic.in/robots.txt` → 404
- [G11] Timeout or refused connection: `https://pfms.nic.in/`, `https://www.pfms.nic.in/`, `https://elekha.nic.in/`, `https://apms.nic.in/`. Answered: `https://gifmis.cga.gov.in/SitePages/SchemeListing.aspx`
- [G12] `https://dea.gov.in/` → TLS error "unable to get local issuer certificate". The tabling date of the Supplementary Demands comes from web-search text only (unverified)
- [G13] `https://mplads.mospi.gov.in/` and `https://mplads.mospi.gov.in/digigov/dashboard.html`; scripts under `https://mplads.mospi.gov.in/libs/simplegrid/`
- [G14] PIB, "Revamped public dashboard of MPLADS eSAKSHI portal", 6 Mar 2026: `https://www.pib.gov.in/PressReleasePage.aspx?PRID=2235932`
- [G15] `https://mplads.gov.in/`, `https://www.mplads.gov.in/mplads/Default.aspx` (no connection)
- [G16] `https://cag.gov.in/en/audit-report`; `https://cag.gov.in/en/audit-report?gt=50`; `https://cag.gov.in/robots.txt`
- [G17] `https://cag.gov.in/en/audit-report/details/125867` (Union Report No. 35 of 2026)
- [G18] `https://cag.gov.in/en/status-of-audit-reports`
- [G19] `https://cag.gov.in/en/page-copyright`; `https://cag.gov.in/en/page-terms-conditions`
- [G20] `https://sansad.in/api_ls/committee/lsRSAllReports` with `house=L`, `lsNo=18` or empty, `committeeCode=26`, `10` or empty, and the app's other parameters left empty; `https://sansad.in/api_ls/committee/allCommittee?locale=en`; `https://sansad.in/api_ls/committee/lokSabha?commCode=26`; page bundles under `https://sansad.in/ls/_next/static/chunks/pages/committee/`
- [G21] `https://integration.rajyasabha.digital/committee-integration/api/v1/web/GetcommitteeCategory` → 200; page bundles under `https://sansad.in/rs/_next/static/chunks/pages/committees/`
- [G22] `https://gem.gov.in/statistics`
- [G23] `https://gem.gov.in/view_contracts` (form read, not submitted)
- [G24] `https://gem.gov.in/websitePolicies`; `https://gem.gov.in/robots.txt`
- [G25] `https://eprocure.gov.in/cppp/` and its bundle `js/app.07fa5968.js` with page chunks 3321, 4942 and 5877
- [G26] The "Terms and Condition" text in the same bundle; `https://eprocure.gov.in/robots.txt` → 404
- [G27] `https://pgportal.gov.in/darpgdashboard` (fetched twice)
- [G28] CPGRAMS monthly report, Central Ministries, June 2026: `https://static.pib.gov.in/WriteReadData/specificdocs/documents/2026/jul/doc2026729936301.pdf`; States/UTs, July 2026: `https://static.pib.gov.in/WriteReadData/specificdocs/documents/2026/aug/doc_9751_20260831_16175301.pdf`
- [G29] PIB, 51st monthly report (July 2026), 31 Aug 2026: `https://www.pib.gov.in/PressReleasePage.aspx?PRID=2304959`. The 53rd report is known from web-search text only (unverified)
- [G30] `https://pgportal.gov.in/Home/WebsitePolicies`; `https://pgportal.gov.in/Home/Disclaimer`; `https://pgportal.gov.in/robots.txt` → 404
- [G31] `https://disha.gov.in/` and its bundle; no connection: `https://rural.nic.in/`, `https://dashboard.rural.nic.in/`
- [G32] `https://nrega.dord.gov.in/` (home page links only); `https://nrega.nic.in/` → 503; `https://nreganarep.nic.in/` (no connection)
- [G33] `https://www.niti.gov.in/`, `https://www.nitiforstates.gov.in/`, `https://sdgindiaindex.niti.gov.in/`, `https://ndap.niti.gov.in/`; `https://dmeo.gov.in/` → 500; `https://www.niti.gov.in/robots.txt` → 403
- [G34] `https://www.niti.gov.in/copyright-policy`
- [G35] `https://www.data.gov.in/`, `https://www.data.gov.in/terms-of-use`, `https://www.data.gov.in/apis`, `https://www.data.gov.in/robots.txt`
- [G36] `https://data.rbi.org.in/` and its bundle; `https://dbie.rbi.org.in/` (no connection)
- [G37] `https://www.rbi.org.in/Scripts/AnnualPublications.aspx?head=Handbook%20of%20Statistics%20on%20Indian%20Economy`
- [G38] `https://www.rbi.org.in/Scripts/Disclaimer.aspx`
- [G39] `https://www.myscheme.gov.in/`, `https://www.myscheme.gov.in/terms-conditions`, `https://www.myscheme.gov.in/robots.txt`
