/**
 * The written methodology of the portal: what each area reads, how each figure is defined and what it cannot say.
 *
 * KEEP THIS FILE UP TO DATE. It is the page «Methodology & data quality» (/methodology):
 *  - change a definition, a source, a threshold or a limit of an area → edit that area here and move its `reviewed` date;
 *  - add an area (an entry of `MODULES` in modules.ts) → add its entry here AND its live checks in backend/app/methodology.py.
 * A backend test (tests/test_methodology_sync.py) fails when an area of the hub has no entry here.
 * The live part of the page (files loaded now, data quality checks) comes from GET /api/methodology/quality; the metric dictionary and the
 * business rules come from the semantic layer (GET /api/semantic/hr/<area>, config/hr_semantic/<area>): edit THEM, not this file, to change a
 * metric, a formula or a rule. Here stay the sources, the narrative and the limits.
 */

export interface MethodTerm {
  term: string;
  text: string;
}

export interface MethodSource {
  /** What the file is. */
  what: string;
  /** Where it lives and how it is found. */
  where: string;
}

export interface MethodArea {
  /** Same id as the area in modules.ts. */
  id: string;
  name: string;
  status: "live" | "soon";
  purpose: string;
  sources: MethodSource[];
  definitions: MethodTerm[];
  /** What the area does not say, and open points. */
  limits: string[];
  /** ISO date of the last time this entry was checked against the code. */
  reviewed: string;
}

export const PRINCIPLES: MethodTerm[] = [
  { term: "Deterministic engines", text: "Every figure is calculated by an engine of its area from the rows of a file. No language model computes any number; Ask only reads the question and formats the engine's figures." },
  { term: "Traceable, never invented", text: "A figure is the sum, count or ratio of rows of a file, with the definition written here. What is estimated says so (a dynamic target is marked «~», an approximate history «approx.»); what has no source is not shown." },
  { term: "Confidential data stays local", text: "The files are read on this machine and nothing leaves it. Names of people (recruiters, candidates, leaders) are dropped when a file is read; only aggregates are shown. Files go to colleagues only through Accenture channels (Teams, SharePoint, internal e-mail)." },
  { term: "Units that are not shown", text: "Commercial and Strategy & Consulting (config/cargable/hidden_units.yaml) are never listed or named in tables, rankings, filters or Ask. Their people, hours and positions stay inside every total, so the totals reconcile with the official reports." },
  { term: "Where the files are", text: "In the usual folder, next to the project folder. Each area finds its own file by its name or its content, takes the most recent one, and notices a new file while the portal is running. Monthly files accumulate: trends appear when there are two or more months." },
  { term: "Filters and Ask", text: "Filters live in the URL and every link keeps them. Ask answers each question on its own, so the filters are inactive there. Ask understands English, Spanish and Portuguese and always answers in English; a name it does not find is refused, never ignored." },
  { term: "Semantic layer", text: "The definitions, dimensions, rules and Ask vocabulary of an area live in one place (config/hr_semantic/<area>/, read-only at GET /api/semantic/hr/<area>); Ask and the engines read it and tests compare it with the engine, so the words and the figures cannot drift apart. Chargeability, HC Plan and Talent Acquisition are on it." },
  { term: "Formats", text: "All text is in English. Numbers and dates keep the Spanish format («85,7 %», «1.200», «15 nov 2026»)." },
];

export const AREAS: MethodArea[] = [
  {
    id: "chargeability",
    name: "Chargeability",
    status: "live",
    purpose: "Utilisation of Iberia by service, country and level, reconciled to the official report: a summary, a meeting walk-through (Focus), where the hours go (Hours), what a single cut does not say (Analysis) and Ask.",
    sources: [
      { what: "Detalle_Cargable_AAMMDD.xlsx, one file per fortnightly cut (15th and month end).", where: "The usual folder. The cut date is the one in the file name; the latest is the default and all of them feed the trends." },
    ],
    definitions: [
      { term: "Filters", text: "Country, Org Unit L3 > L4 > L5 > L6, Management Level Group and, inside the chosen group, Management Level. Each Org Unit filter takes the table one level down; a node with nothing below is listed among its siblings and marked «(selected)». The Management Level options are cut to the group on screen, and changing or clearing the group clears the level with it. Rows without people, available hours and charged hours are not listed anywhere: they add up to zero." },
      { term: "Focus and Hours", text: "Focus ranks who is furthest from target by net deficit in hours, by gap in points and by monetized variance, and splits gross from net deficit. Every figure of «Where the hours go» opens Hours: for a category, where its volume is and how much it weighs on its own available hours." },
      { term: "Analysis", text: "Reads every published cut. Nodes are the two Org Unit levels below the selection with at least 30 FTE. A cut is «below» when the exact gap is worse than −1,0 pp; the sustained deficit is deficit × cuts below ÷ cuts; the trend is the mean of the last two cuts minus the mean of the first two (1,0 pp or more is a move); the noise is the sample standard deviation of the jumps between cuts. The change between the last two cuts is split into rate and mix; what does not fit is «assigned to no one»." },
      { term: "Level group and Management level", text: "Two different fields of the source, and both filter: Management Level Group (Analyst, Consultant, Manager…) and Management Level (the fine detail, 7-Manager). The extract leaves the Management Level empty for part of the population, so a cut by it holds fewer hours than its group." },
      { term: "Impact, and why it is not «vs target»", text: "Two questions that look alike and are not. «vs target» is the row against its own target, measured on its own available hours: it says whether the unit is doing what it committed to, and it cannot be added up, because every row divides by a different base — a unit of 98 people at −12,6 pp and one of 915 at −3,2 pp are not comparable that way. «Impact» is the same shortfall expressed as points of the WHOLE cut's chargeability: hours short of target ÷ available hours of every leaf of the cut, so one point of impact is 1 % of the hours the cut had. That denominator is fixed and never follows the filters, so a filter narrows the numerator only, a unit is worth the same read from the Iberia table or entered with the filter on, and the rows add up. In short: «vs target» says who is doing worst, «Impact» says whom to call first. A positive impact is a row above its target, which lifts the whole: it also means part of somebody else's shortfall is being covered, and Focus splits the gross deficit from the net for that reason. A row with no target shows a dash in both columns, never a zero. Where the rows do not add up to their total, the line under the table says so: the reason is always that they are measured against different targets (a service carries its official one, Iberia its own), never the arithmetic." },
      { term: "From the file to the published figure", text: "The data quality block prints the chain: the rows the sheet has, then what each exclusion removes — the two header rows, the footer rows with no date, the subtotal rows of the pivot (any «Total») and the rows with no Org Unit L3 or no management level — and what survives each one. What is left is the population every screen reads. The FTE of that population is then checked against the total row the sheet carries itself, a row the engine never reads as a figure. The counts come before the exclusions on purpose: a published number nobody can trace back to the raw file is a number taken on trust." },
    ],
    limits: [
      "No official target by country, by level or below L3: those cuts use the dynamic target.",
      "Because of that, the Impact column of a table does not always add up to its total on its own: the part the rows do not explain is the distance between their targets and the target of the total, and it is printed under the table instead of being hidden.",
      "PTD and QTD come as columns of the file; the year to date is chained here from the quarters already closed, and says so on screen.",
      "In some leaves the categories add up to more than 100 % of the available hours (see the live checks); the root total is within 0,6 %.",
      "Some leaves have chargeable hours and no FTE, and some have no target; they are counted and listed in the checks.",
      "Commercial appears only as a quality alert, without figures.",
      "The chain from the file stops at the published population: the hidden units, the empty rows and the filters of each screen cut below it and are not in that table.",
    ],
    reviewed: "2026-12-03",
  },
  {
    id: "hc-plan",
    name: "HC Plan",
    status: "live",
    purpose: "The headcount plan of SPP Iberia: levels, joiners, exits, promotions and attrition of the plan year against the year before, by segment, unit, level group and country, with Ask.",
    sources: [
      { what: "ATP Data Export (All Iberia MU - ATP Data Export_FYnn_as of MM-DD.xlsb).", where: "The usual folder. The most recent by the date in the file name is used; the «Data» sheet (about 370 000 rows) is read once and kept in memory." },
    ],
    definitions: [
      { term: "Current sheet", text: "Two tables. 1) The ATP variations of the team dashboard for the full year FY27 (Commitment, Current and the GAP), by group (MU SPP, ATC, GO): they are not in the ATP export, so they are read from the dashboard file (Dashboard_SPP_Iberia_FY27_*.html, the most recently saved), nothing is typed in. Without filters the table is the dashboard's. With filters every row comes from the ATP export, cut as the filters say: Commitment = the full-year FY27 plan (it equals the dashboard commitment for every group), Current = the closed part of the year (actual periods) plus the inorganic joiners of the month in progress at the export date (acquisitions already announced; nothing else of that month is counted): with the 11-20 export, the actuals of Sep-Oct plus the inorganic joiners of Nov and GAP = Current − Commitment; with an Org Unit 3 chosen, the group shown is that Org Unit 3. The dashboard's proposal columns are not shown, and ACN Construct, which has only a proposal there, is not listed. The totals are checked against the sum of their rows. The dashboard is of an earlier export date than the ATP file, so its Current need not match table 2. 2) The current plan of the ATP export for the full year (actuals until the last closed month, plan after it): hires (organic + inorganic joiners), voluntary and involuntary exits, % Org. = (hires − exits) / headcount at the start of the year, and, behind the +, delta, start and end headcount. It follows every filter of the left column (segment, Org Unit 2 > 3, Management Level Group, country); with SPP or the MU it opens by Org Unit 3." },
      { term: "Filters", text: "Segment (the five added up, the MU, ATC or GO by country, or ACN Construct (Boslan)), Org Unit 2 > Org Unit 3, Management Level Group and country. They drive the whole Summary (KPIs, segment tables and trajectory) and the Evolution sheet: each segment row keeps only the people that match every filter, and the Total row is the selection's own. With Org Unit 2 = SPP or the segment MU (SPP), the tables open by Org Unit 3 (largest first; hidden units are not listed but stay in the Total). The filters cross: with the Total, Org Unit 2 (SPP, Technology, Industry and Process; they add up to the Total) and its Org Unit 3 cut the five segments; with a segment they narrow it, and each filter only offers what still belongs to the others (SPP is the MU and Boslan, Technology the ATC lines, Industry and Process the GO lines). Hidden units are never listed as an Org Unit 3 but count in the totals." },
      { term: "ACN Construct (Boslan)", text: "A sixth line next to the five segments: the people of Org Unit 6 «Infra & Capital Projects BOSLAN» and Org Unit 5 «Boslan sales» of the MU (the export has no unit called «ACN Construct»). It lives inside the MU, so it is shown but NOT added to the Total (it would count twice). It follows the country filter." },
      { term: "Explore and Ask", text: "Explore cuts the MU by Org Unit L3, level group (most senior first) and country, and every row opens into its detail. Ask answers a «why» with a bridge start + organic joiners + V&A − voluntary − involuntary + promotions in − promotions out ± movements = end; what the export does not split is shown as «other movements»." },
    ],
    limits: [
      "The ATP export has no commitment or proposal variances (the Current sheet reads the commitment from the dashboard file, by group), no open demand or candidates, no confirmed exits and no chargeability recovery, so none of them is shown.",
      "A month of the plan year is available only for September to February; Q3 and Q4 come as quarters.",
      "Rates between units are compared only for units of 50 FTE or more.",
      "ACN Construct (Boslan) has no figures for FY26 in the export and falls from about 650 to about 50 people in October 2026 with no matching exits or movements: its people are reorganised under units the export does not name. Read it as an org change, not as attrition. Ask does not name it yet.",
    ],
    reviewed: "2026-12-06",
  },
  {
    id: "talent-acquisition",
    name: "Talent Acquisition",
    status: "live",
    purpose: "Managed demand (positions) and the candidate pipeline of SPP Iberia: the Recruiting sheet of the team's dashboard, with Ask.",
    sources: [
      { what: "Datos Dashboard <month>.xlsx: one sheet with requisitions («Demanda») and candidates («Candidatos»).", where: "The usual folder, one file per month. The report date is the last day of the month of the latest candidate status change in the file, so the file name is free; two files of the same month: the latest wins." },
    ],
    definitions: [
      { term: "Offer rejection reasons", text: "Compensation reasons (package elsewhere, insufficient compensation, counter-offer, another Accenture offer) are grouped as «Economic reasons»." },
      { term: "Partners sheet", text: "Open demand, joiners and committed accepts against the ATP, by Org Unit L3 (the Reinvention Partners and every other unit of the file), quarter, Org Unit L4 and skill, from the dashboard «Reinvention Partners FY27». It covers every Org Unit and country of the file and the left filters (Org Unit L1 > L2 > L3, country, management level) narrow it; the table lists the 25 units with the most ATP, the rest and the units of hidden_units.yaml are inside the totals. FY27 = start dates from 1 Sep to 31 Aug; open demand = positions of the requisitions in status Open (a start date after the year counts in Q4, none or before it is left out); joiners and committed accepts = candidates, one each, with a start date in the year; covered = joiners + committed accepts; pending to cover = ATP − covered; pending after open demand = ATP − covered − open demand. 10K/15K = a project Job Profile, a 10K/15K justification or, for candidates, a P10k/P15k candidate pool (the pool text, which holds recruiters' names, is used only for that and not kept); ExTeam = Management Level 5, 6 and 7; Entry / Apprentice / Expert = the Workday Job Type. The ATP, the attrition and last year's hires are not in the Recruiting file: they come from the ATP export of the HC Plan, by Org Unit L1-L3, country and quarter (ATP = Organic Joiners of the plan year, the hires to recruit, as the inorganic ones are acquisitions; attrition = voluntary + involuntary; last year's hires = Organic Joiners of the previous year), so they are «—» when that export is missing and when a level filter is on. They differ from the figures of the team dashboard, which were of an earlier plan version. The weekly comparison of the dashboard is not included." },
      { term: "Tables and filters", text: "Positions by Org Unit L3, skill, management level and city, and candidates by Org Unit L3 and level (top 10, the rest as «Remaining»). Filters: Org Unit L1 > L2 > L3, country and management level (there is no skill filter; they also narrow the Partners sheet). There is no month filter: the sheet always shows the latest file (the trend by file keeps the earlier months). Every chart of the portal uses one hue, the portal's purple, in a dark and a light shade (lib/chart-colors.ts), with greys when a chart needs more series, and no red or green in a chart. In this area: dark purple = open demand and positions, light purple = joiners and filled, pale purple = committed accepts and frozen, grey = canceled or rejected, black = the ATP." },
      { term: "Card on the home page", text: "The open positions of the whole of Iberia in the latest file, and bars by month from the start of the fiscal year: in dark green the positions closed (filled: joiners and committed accepts, by the month they start) and in light green the open positions by the month they have to be closed (the target start date of their requisition, not when they were opened; one already due before the fiscal year counts in its first month). The filled total is not shown there because new demand keeps opening, so it is not a share of anything fixed." },
      { term: "Names", text: "Recruiters, candidates and the leaders that Workday appends to each Org Unit are dropped on reading; only aggregates are kept." },
    ],
    limits: [
      "The figures of the October file differ from those of the old HTML dashboard (it used an earlier extract); the definitions are the dashboard's.",
      "Requisitions with no positions count as requisitions (ageing) but not as positions.",
      "A few rows have no Org Unit L3 or no start date; they are counted in the live checks and shown as «—» or left out of the month chart.",
      "Time to offer and the other metrics of the dashboard's hidden sections are not shown.",
    ],
    reviewed: "2026-11-30",
  },
  {
    id: "supply-demand",
    name: "Supply & Demand",
    status: "soon",
    purpose: "Where the people are against where the work is: staffability and long-term availability (Supply) and open demand (Demand). Not published yet.",
    sources: [
      { what: "AV para PPT al DD.MM.AAAA… .xlsx (availability, one row per person) and Demanda … .xlsx (one row per role).", where: "The usual folder. The engine for both exists but the portal shows nothing yet." },
    ],
    definitions: [
      { term: "Planned definitions", text: "Supply: now and coming staffable (the file's staffable detail status) and LTA (AE Status «Long Term Available»), as a share of headcount. Demand: open roles (status «Open…»), sold and not sold, overdue (target at most 8 % of open, alert at 15 % or more) and on hold apart." },
    ],
    limits: [
      "The dashboard's Supply and Demand figures could not be reproduced from the files (it used another cut and counted every role of the file as open demand), so the definitions above are the portal's own and will be documented here when the sheets are published.",
    ],
    reviewed: "2026-11-26",
  },
  {
    id: "attrition",
    name: "Attrition",
    status: "live",
    purpose: "Headcount and its growth, and voluntary, involuntary and total attrition over the last month, 3 months and 12 months, by country, Org Unit 2 to 5 (each level opens the next) and level group, with Ask.",
    sources: [
      { what: "HC & Attrition.xlsx, the flat export of the BI tool: one row per country, Org Unit 2, 3, 4, 5 and level group, with «Total» rows.", where: "The usual folder. The period is read from the filter text the tool prints under the data (for example «on or after 01/10/2026 and before 01/11/2026» is Oct 2026), or else from the name of the file. There is no history: only the latest export is shown, with no period filter or trend. A file that cannot be read is listed in the checks and does not hide a good one." },
    ],
    definitions: [
      { term: "The export", text: "Two kinds of rows are used: the stored totals of a unit (country, Org Unit 2, 3, 4 or 5, all its levels), which carry the average headcount of the unit, and the finest rows (a unit and one level group). The grand total row is only used as a check." },
      { term: "Filters", text: "Country, Org Unit 2, 3, 4 and 5 and level group cross freely. Org Unit 3 is offered once Org Unit 2 is chosen, and so on down to Org Unit 5; each level offers what lies inside the ones above (and inside the country). All Org Unit 2 of the file are available (SPP, Technology, Industry and Process)." },
      { term: "Attrition by unit", text: "The table opens the next Org Unit level down from the selection: Org Unit 2 with no filter, Org Unit 3 inside an Org Unit 2, and so on. The countries are listed beside it when no country is chosen." },
      { term: "Annualised windows", text: "The 1-month and 3-month rates are annualised (x 12 and x 4) so that the three windows can be compared with the 12-month one. Rate = separations / average active headcount; total = voluntary + involuntary." },
      { term: "Rates by level group", text: "Headcount and people who left by level group are exact (the finest rows add up to the totals, which is checked). The file gives the average headcount of a unit, not of each level group inside it, so the rate by level group uses the unit's average shared out as the finest rows share theirs: it is an estimate and is marked as such." },
      { term: "Year growth", text: "End of month headcount against the headcount at the start of the fiscal year (the export has no in-year growth column or plan figure)." },
      { term: "Card on the home page", text: "Only Org Unit 2 = SPP: the 12-month attrition of SPP, the number of people who left and the voluntary share, and one bar per level group with its own 12-month attrition (estimated, to the same scale)." },
      { term: "Names", text: "The export holds organisation names, never people; nothing below Org Unit 5 exists in it. A unit name can sit under several parents (for example Digital Core): Ask takes the one under SPP and says so." },
    ],
    limits: [
      "The file has no leaving reasons, no names and no detail below Org Unit 5, so Ask cannot say why people leave or who.",
      "An export the tool cut short («Exported data exceeded the allowed volume», 150,000 rows) is refused and explained in the checks: export only the rows that have data, or one country at a time.",
      "The average headcount of a unit is not the sum of the average headcounts of the units inside it (people move between units), so a total is always the file's own row of that unit, never added up from its parts.",
      "HC Plan reports the planned and actual exits of the ATP; the two sources are not reconciled with each other: this area reads only the HC & Attrition file.",
      "A rate on a handful of people is not meaningful: Ask compares rates between units only from 50 people of average headcount.",
      "Only the headcount and attrition columns are read; KT retention and the pyramid indexes the export may hold are not shown.",
    ],
    reviewed: "2026-11-27",
  },
  {
    id: "learning",
    name: "Learning",
    status: "soon",
    purpose: "Training and skills of the people of Iberia. Not started.",
    sources: [],
    definitions: [],
    limits: ["No data source has been chosen yet."],
    reviewed: "2026-11-26",
  },
];

export const UPDATE_RULE: string[] = [
  "Any change that affects a definition, a source file, a threshold, a filter, a hidden unit or what an area cannot say is written here in the same change.",
  "Every new area gets an entry in this file (purpose, sources, definitions, limits) and its live data quality checks in backend/app/methodology.py before it is published; a test fails if an area of the hub has no entry.",
  "Move the «reviewed» date of the entry you touched. When a figure of an area changes because a new file arrived, nothing needs editing: the live part of this page follows the files.",
];
