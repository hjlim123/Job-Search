# Automate Your Job Search: Build a Python Pipeline That Finds You Better Roles, While You Sleep

*A practical, code-along guide for analysts, managers, and technical professionals who are tired of refreshing job boards by hand.*

---

## Who this is for

You're job hunting (or about to be), you're comfortable with — or willing to learn — a little Python, and you're tired of:

- Opening five job boards every morning and scanning hundreds of stale or irrelevant postings
- Missing good roles because they got buried under "Entry Level" and "Coordinator" listings
- Re-reading the same job description three times trying to decide if it's worth your time
- Manually copy-pasting jobs into a spreadsheet to track what you've applied to

This guide walks you through building a small, reliable automation that does the first — and most tedious — 80% of a job search for you: **finding, filtering, and organizing roles that actually match what you want**, every single day, automatically.

You don't need to be a software engineer. If you can install Python and follow along, you can have this running by this weekend.

---

## What you'll build

By the end of this guide you'll have a pipeline that:

1. **Scrapes** multiple job boards (LinkedIn, Indeed, Glassdoor, ZipRecruiter) for the search terms and locations *you* define
2. **Filters out the noise** — junior roles, underpaid roles, companies you've blacklisted — using rules you control
3. **Deduplicates** postings that show up on multiple sites
4. **Writes a clean daily CSV** you can open in Excel, Google Sheets, or Notion
5. **Logs everything** so you can see what ran, what failed, and why

And — because the same architecture extends naturally — we'll cover how to take it further: scoring jobs against your own profile, and even drafting tailored resume bullet points with AI.

This isn't theoretical. It's the exact pipeline shape used to write this guide — built, run, and refined on a real job search.

---

## Part 1: Why automate this part of the search

Job searching has two very different kinds of work:

| Type | Examples | Who should do it |
|---|---|---|
| **Mechanical** | Searching boards, reading hundreds of postings, checking salary ranges, spotting duplicates, tracking what you've seen | A computer |
| **Judgment-based** | Deciding which roles excite you, tailoring your story, networking, interviewing | You |

Most job seekers spend 60–70% of their search time on the mechanical column — and it's exactly the part a script does better, faster, and without getting tired or missing things. Automating it doesn't just save time; it means you *see more of the roles that matter* because you're not burning attention on the ones that don't.

The goal of this pipeline is simple: **wake up to a short list of roles worth your attention, instead of a sea of noise you have to wade through.**

---

## Part 2: The architecture (and why it's this shape)

The pipeline has four stages, and each one is intentionally simple and separable:

```
config  →  scrape  →  filter  →  output
 (your        (pull        (apply        (clean
 rules)       raw data)    your rules)   daily file)
```

**Why split it this way?**

- **Config is separate from logic.** You should never have to touch the scraping code to change *what* you're searching for. All your tunable choices — search terms, locations, salary floor, excluded companies — live in one file you can edit in two minutes.
- **Scraping is isolated and fault-tolerant.** Job boards rate-limit, time out, and change their HTML constantly. Each `(site, search term, location)` combination runs in its own try/except block — one failure logs a warning and the run continues. You never lose an entire day's results because one site had a bad moment.
- **Filtering is declarative.** Your hard rules — "must include Senior/Lead/Manager," "must not include Junior/Intern," "drop anything under $110K" — are expressed as readable patterns and thresholds, not buried in conditional spaghetti.
- **Output is consistent and dated.** Every run produces a predictable file in a predictable place (`results/YYYY-MM-DD/all_jobs.csv`), so you can open today's file, last week's file, or write a script that compares them.

This shape will look familiar if you've used any ETL (extract-transform-load) tool — and that's the point. It's a proven pattern, scaled down to something one person can run from a laptop.

---

## Part 3: Setting up your environment

You'll need:

- **Python 3.11 or newer**
- A terminal (Terminal on Mac, PowerShell or WSL on Windows)
- About 20 minutes

```bash
# 1. Create a project folder and a virtual environment
mkdir job-search-pipeline && cd job-search-pipeline
python3.11 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

# 2. Install the scraping library and pandas
pip install --upgrade pip
pip install python-jobspy pandas
```

`python-jobspy` is an open-source library that knows how to query LinkedIn, Indeed, Glassdoor, and ZipRecruiter in a consistent way — it does the messy scraping work so you don't have to reverse-engineer each site's API.

---

## Part 4: Defining your search criteria (the config)

Everything you'll ever want to tune lives in one file. Here's a minimal version to start from:

```python
# config.py
"""Edit this file to control what the pipeline searches for and keeps."""

# --- What to search for ---
SEARCH_TERMS = [
    "Senior Data Analyst",
    "Analytics Manager",
    "Business Intelligence Manager",
    # Add your own target titles here
]

# --- Where to search ---
LOCATION_MODES = [
    {"label": "local", "location": "Chicago, IL", "is_remote": False},
    {"label": "remote_usa", "location": "USA", "is_remote": True},
]

SITES = ["linkedin", "indeed", "glassdoor", "zip_recruiter"]

HOURS_OLD = 48           # Only postings from the last 2 days
RESULTS_PER_SEARCH = 25  # How many results per (term, location, site) combo
SCRAPE_DELAY_SECONDS = 4 # Pause between calls so sites don't rate-limit you

# --- Hard filters: what gets kept ---
TITLE_MUST_INCLUDE = r"Senior|Lead|Manager|Principal|Director"
TITLE_MUST_NOT_INCLUDE = r"Junior|Intern|Coordinator|Entry"
MIN_COMP = 110_000        # Drop yearly-salary roles below this floor
EXCLUDED_COMPANIES = []   # Add company names you never want to see again
```

**The most important thing about this file: it's the only thing you should need to edit week to week.** As your search evolves — new target titles, a new city, a higher salary floor — you change values here, not code.

A few choices worth calling out, because the *reasoning* matters more than the specific values:

- **Title filters as regex patterns, not exact strings.** `"Senior|Lead|Manager"` catches "Senior Analyst," "Team Lead," and "Engineering Manager" in one rule, instead of you having to enumerate every variation.
- **Salary filter only fires when you have real data.** Many postings don't list comp, or list it hourly. A naive filter would either drop everything (too aggressive) or nothing (useless). The rule here is precise: drop a role *only* when `min_amount` is present, the interval is yearly, *and* it's below your floor. Ambiguous cases are kept — you can always reject them yourself later, but you can't un-miss a role the filter silently deleted.
- **`HOURS_OLD` keeps your results fresh.** A 48-hour window means you're seeing roles within a day or two of posting — early enough to be one of the first applicants, which measurably matters on most boards.

---

## Part 5: Writing the scraper

This is the heart of the pipeline — and it's surprisingly short, because the library does the heavy lifting:

```python
# scrape.py
import time
import pandas as pd
from jobspy import scrape_jobs
import config as cfg

def scrape_one(site, term, mode):
    """Run a single (site, term, location) search. Raises on failure."""
    df = scrape_jobs(
        site_name=[site],
        search_term=term,
        location=mode["location"],
        is_remote=mode["is_remote"],
        results_wanted=cfg.RESULTS_PER_SEARCH,
        hours_old=cfg.HOURS_OLD,
        country_indeed="USA",
        verbose=0,
    )
    if df is None or df.empty:
        return None
    df = df.copy()
    df["search_term"] = term
    df["location_mode"] = mode["label"]
    return df


def run_all():
    """Run every (term, location, site) combination. Never let one failure
    stop the whole run — log it and move on."""
    frames = []
    for term in cfg.SEARCH_TERMS:
        for mode in cfg.LOCATION_MODES:
            for site in cfg.SITES:
                try:
                    df = scrape_one(site, term, mode)
                    if df is not None:
                        frames.append(df)
                        print(f"  {site} / {term} / {mode['label']} -> {len(df)} rows")
                except Exception as e:
                    print(f"  {site} / {term} / {mode['label']} -> FAILED: {e}")
                time.sleep(cfg.SCRAPE_DELAY_SECONDS)

    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)
```

**Three design decisions worth understanding, because they're what separate a script that works once from a pipeline that works every day:**

1. **The broad `try/except` around each individual scrape is deliberate, not lazy.** In a 100-combination run, *something* will fail — a timeout, a rate limit, a malformed response. Without per-combination error handling, one bad call kills the entire run and you get nothing. With it, you might lose 2 of 100 combinations and still get a clean result.

2. **The throttle (`time.sleep`) isn't optional.** LinkedIn in particular is aggressive about rate-limiting scripted access. A few seconds of delay between calls is the difference between a pipeline that runs reliably every morning and one that gets you blocked by lunchtime. If you start seeing a lot of failures from one site, the first thing to try is raising this number — not rewriting your code.

3. **Tag every row with where it came from (`search_term`, `location_mode`).** This costs nothing now and pays off the moment you want to ask "which of my search terms is actually producing results?" — which you will, within a week.

---

## Part 6: Filtering out the noise

Raw scrape results are messy: duplicates, underpaid roles, titles that technically match a keyword but aren't what you want. This is where you encode your judgment as rules:

```python
import re

def filter_jobs(df):
    if df.empty:
        return df

    # Title must match your seniority pattern, and not match your exclusions
    title = df["title"].fillna("").astype(str)
    include = re.compile(cfg.TITLE_MUST_INCLUDE, re.IGNORECASE)
    exclude = re.compile(cfg.TITLE_MUST_NOT_INCLUDE, re.IGNORECASE)
    df = df[title.str.contains(include) & ~title.str.contains(exclude)]

    # Salary floor — only when we have real, comparable data
    if {"min_amount", "interval"}.issubset(df.columns):
        interval = df["interval"].astype(str).str.lower()
        below_floor = (
            df["min_amount"].notna()
            & interval.eq("yearly")
            & (df["min_amount"] < cfg.MIN_COMP)
        )
        df = df[~below_floor]

    # Company blacklist
    if cfg.EXCLUDED_COMPANIES:
        excluded = {c.lower() for c in cfg.EXCLUDED_COMPANIES}
        df = df[~df["company"].str.lower().isin(excluded)]

    # The same role often appears on multiple boards with different URLs —
    # but rarely with the *same* URL twice. Dedupe on that.
    df = df.drop_duplicates(subset=["job_url"], keep="first")

    return df.reset_index(drop=True)
```

Notice the pattern: **each filter step is independent, readable on its own, and logs (or could log) a before/after count.** This matters more than it sounds — when your results look "off" some week, the first thing you'll want to know is *which* filter is doing the damage. A pipeline where you can print "Title filter: 412 → 138, Salary filter: 138 → 95" is one you can actually debug. A pipeline that's one big tangled `if` statement is one you'll end up rewriting from scratch in frustration.

---

## Part 7: Writing daily output (and why dates matter)

```python
from datetime import datetime
from pathlib import Path

def write_output(df):
    date_str = datetime.now().strftime("%Y-%m-%d")
    out_dir = Path("results") / date_str
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "all_jobs.csv"

    columns = ["title", "company", "location", "job_url", "description",
               "date_posted", "source", "min_amount", "max_amount",
               "currency", "is_remote"]
    cols = [c for c in columns if c in df.columns]
    df[cols].to_csv(out_path, index=False)
    return out_path
```

Dating your output folders (`results/2026-06-08/`, `results/2026-06-09/`...) seems like a small thing, but it gives you something valuable for free: **a historical record you can compare against.** Six weeks in, you'll be able to answer questions like "is the market for my target roles shrinking or growing?" and "which week did that great role I missed first show up?" — just by looking at your own folder structure. You couldn't ask those questions if every run overwrote the last one.

---

## Part 8: Putting it together and running it

```python
# main.py
import scrape as s

def main():
    print("Scraping...")
    raw = s.run_all()
    print(f"Raw rows: {len(raw)}")

    print("Filtering...")
    filtered = s.filter_jobs(raw)
    print(f"After filtering: {len(filtered)}")

    out_path = s.write_output(filtered)
    print(f"Wrote {out_path}")

if __name__ == "__main__":
    main()
```

Run it:

```bash
python main.py
```

**Make it run itself.** On Mac/Linux, add a cron entry so it runs every morning before you wake up:

```bash
crontab -e
# Add this line to run at 6:30 AM daily:
30 6 * * * cd /path/to/job-search-pipeline && .venv/bin/python main.py >> logs/cron.log 2>&1
```

Now your morning routine becomes: open one CSV, scan a short list of pre-filtered, deduplicated, fresh roles — instead of opening five tabs and reading two hundred postings.

---

## Part 9: Where to take it next

The scrape → filter → output shape isn't the end state — it's a foundation. Once it's running reliably for a week or two, here's the natural next layer:

**1. Score roles against your own profile.**
Write up a short markdown file describing what you're looking for — your ideal title, must-have vs. nice-to-have skills, deal-breakers, comp expectations. Then add a stage that reads each job description and produces a 1–10 fit score. (This is where an LLM like Claude genuinely shines: feed it your profile and a job description, ask for a score and a one-line rationale, and you've turned "200 filtered postings" into "12 roles ranked by fit, with a reason for each.")

**2. Draft tailored application material.**
For your top-ranked roles, have an LLM draft a first-pass tailored resume summary or cover letter opening, grounded in your master resume and the specific job description. You still write the final version — but you're editing instead of staring at a blank page.

**3. Track what happens after you apply.**
Add an `applied`, `status`, and `notes` column to your daily CSV (or pipe it into a simple tracker — Notion, Airtable, a spreadsheet). Now your pipeline isn't just *finding* roles, it's the system of record for your whole search.

Each of these is a small, separable addition to the pipeline you already have — you're not starting over, you're extending a foundation that already works.

---

## Closing thought

The best job search isn't the one where you spend the most hours — it's the one where your hours go toward the things only you can do: deciding what you want, telling your story well, and building real conversations with people. Everything in this guide exists to buy you back the time and attention that mechanical searching steals, so you can spend it there instead.

Good luck out there.

---

*Questions, feedback, or want the full pipeline source as a ready-to-run package? [Reach out / link to your contact or a "Pro" bundle here.]*
