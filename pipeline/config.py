"""Configuration for the job search pipeline.

Edit this file to tune search criteria, filters, and output paths.
Secrets (API keys) live in `.env` at the project root, not here.
"""
from __future__ import annotations

import os
from pathlib import Path

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
# Project root resolves to the repo root by default. Override with
# JOB_SEARCH_ROOT if you want to point the pipeline at a different directory
# (e.g. ~/job_search on the Mac mini after pulling the repo).
PROJECT_ROOT = Path(
    os.environ.get("JOB_SEARCH_ROOT", Path(__file__).resolve().parent.parent)
).expanduser().resolve()

PROFILE_DIR = PROJECT_ROOT / "profile"
RESULTS_DIR = PROJECT_ROOT / "results"
LOGS_DIR = PROJECT_ROOT / "logs"

# ---------------------------------------------------------------------------
# Search criteria
# ---------------------------------------------------------------------------
SEARCH_TERMS = [
    "Senior Business Intelligence Analyst",
    "Senior Data Analyst",
    "BI Manager",
    "Analytics Manager",
    "Business Systems Manager",
    "Senior Analyst Analytics",
    "AI Operations Lead",
    "AI Strategy Lead",
    "AI Enablement Lead",
    "AI Transformation",
    "Data Product Manager",
    "Senior Business Analyst",
]

# Each search term is run against every entry below. Two entries are provided:
# Chicago metro (on-site/hybrid) and remote-USA. Add more if you want.
LOCATION_MODES = [
    {"label": "chicago", "location": "Chicago, IL", "is_remote": False},
    {"label": "remote_usa", "location": "USA", "is_remote": True},
]

SITES = ["linkedin", "indeed", "glassdoor", "zip_recruiter"]

HOURS_OLD = 48          # Last 2 days
RESULTS_PER_SEARCH = 25  # Per (term, location, site) combination
COUNTRY_INDEED = "USA"   # jobspy needs this for indeed/glassdoor

# Throttling: pause between scrape calls to reduce rate-limiting (esp. LinkedIn).
SCRAPE_DELAY_SECONDS = 4

# ---------------------------------------------------------------------------
# Hard filters
# ---------------------------------------------------------------------------
# Title MUST match this pattern (seniority signal).
TITLE_MUST_INCLUDE_PATTERN = r"Senior|Sr\.?|Lead|Manager|Principal|II|III|Director"

# Title MUST NOT match this pattern. ("Associate" is intentionally excluded
# from this list — the salary floor handles junior-Associate roles, and we
# don't want to drop "Associate Director" titles.)
TITLE_MUST_NOT_INCLUDE_PATTERN = r"Junior|Jr\.?|Intern|Coordinator|Entry"

# Annual compensation floor. A job is dropped only when min_amount is
# present, the interval is yearly, and min_amount < MIN_COMP. Jobs with
# missing comp or non-yearly intervals are kept.
MIN_COMP = 110_000

EXCLUDED_COMPANIES: list[str] = []

# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------
OUTPUT_COLUMNS = [
    "title",
    "company",
    "location",
    "job_url",
    "description",
    "date_posted",
    "source",
    "min_amount",
    "max_amount",
    "currency",
    "is_remote",
]
