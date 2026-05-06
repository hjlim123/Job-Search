# Job Search Pipeline

Daily-running automation that scrapes job boards, scores matches against a master profile, and tailors resumes/cover letters for the highest-ranked roles.

This README covers **Phase 1 only**: scraping + filtering. Phases 2 (scoring) and 3 (tailoring) will be added once Phase 1 is verified.

---

## Layout

```
.
├── pipeline/
│   ├── config.py          # Edit search criteria here
│   ├── scrape.py          # Phase 1: scrape + filter + dedupe
│   └── requirements.txt
├── profile/               # (Phase 2/3) master_profile.md, master_resume.md, scoring_rubric.md
├── results/
│   └── YYYY-MM-DD/
│       └── all_jobs.csv   # Filtered, deduped daily output
└── logs/
    └── YYYY-MM-DD.log
```

By default the pipeline resolves the project root from the location of `config.py`. If you've cloned the repo somewhere other than `~/job_search/` and want to override, set `JOB_SEARCH_ROOT`:

```bash
export JOB_SEARCH_ROOT="$HOME/job_search"
```

---

## First-time setup (Mac mini, Python 3.11+)

```bash
# 1. Move/clone the repo to ~/job_search (or anywhere you like)
cd ~/job_search

# 2. Create the virtualenv
python3.11 -m venv .venv
source .venv/bin/activate

# 3. Install dependencies
pip install --upgrade pip
pip install -r pipeline/requirements.txt
```

If pinned versions in `requirements.txt` fail to resolve, run:

```bash
pip install python-jobspy pandas
pip freeze > pipeline/requirements.txt
```

---

## Run Phase 1 manually

From the project root, with the venv active:

```bash
python -m pipeline.scrape
```

What you'll see:

* Per-combination progress lines (e.g. `[37/96] scraping site=indeed term='BI Manager' mode=remote_usa  -> 18 rows`).
* Per-stage filter counts (`Title filter: 412 -> 138`).
* A final summary block.

Outputs:

* `results/YYYY-MM-DD/all_jobs.csv` — filtered, deduped jobs.
* `logs/YYYY-MM-DD.log` — full log of the run.

---

## What the filtering does

In order:

1. **Title must include** one of: `Senior | Sr | Lead | Manager | Principal | II | III | Director`.
2. **Title must not include**: `Junior | Jr | Intern | Coordinator | Entry`.
   *(Note: "Associate" is not in the exclusion list — the salary floor below is what filters out junior-Associate roles.)*
3. **Salary floor**: drop a job only when `min_amount` is present, the interval is `yearly`, and `min_amount < MIN_COMP` (default `$110,000`). Jobs without comp data, or with hourly/non-yearly intervals, are kept.
4. **Excluded companies**: dropped if `company` matches an entry in `EXCLUDED_COMPANIES`.
5. **Dedup** by `job_url` (URL-only — same role posted to multiple sites with different URLs survives as multiple rows).

Output columns (in order):

```
title, company, location, job_url, description, date_posted,
source, min_amount, max_amount, currency, is_remote
```

---

## Tuning

Everything tunable lives in `pipeline/config.py`:

| Setting | Purpose |
|---|---|
| `SEARCH_TERMS` | Job titles to query |
| `LOCATION_MODES` | Chicago + remote-USA by default |
| `SITES` | linkedin / indeed / glassdoor / zip_recruiter |
| `HOURS_OLD` | How fresh postings need to be (default 48h) |
| `RESULTS_PER_SEARCH` | Per `(term, location, site)` combo |
| `SCRAPE_DELAY_SECONDS` | Sleep between calls — bump if you see rate-limiting |
| `TITLE_MUST_INCLUDE_PATTERN` / `TITLE_MUST_NOT_INCLUDE_PATTERN` | Title regex filters |
| `MIN_COMP` | Annual salary floor |
| `EXCLUDED_COMPANIES` | Hard company blacklist |

---

## Failure handling

Each `(site, term, location)` scrape is wrapped in `try/except`. A single failure logs and the pipeline continues. After the run, the log will tell you which sites failed and how often. LinkedIn is the most aggressive about rate-limiting; if you see lots of LinkedIn failures, raise `SCRAPE_DELAY_SECONDS`.
