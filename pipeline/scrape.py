"""Phase 1: scrape jobs from LinkedIn / Indeed / Glassdoor / ZipRecruiter,
apply hard filters, dedupe, and write a daily CSV.

Run from the project root:
    python -m pipeline.scrape

Output:
    <project_root>/results/YYYY-MM-DD/all_jobs.csv
    <project_root>/logs/YYYY-MM-DD.log
"""
from __future__ import annotations

import logging
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import pandas as pd
from jobspy import scrape_jobs

from . import config as cfg


log = logging.getLogger("pipeline.scrape")


# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
def setup_logging(date_str: str) -> Path:
    cfg.LOGS_DIR.mkdir(parents=True, exist_ok=True)
    log_path = cfg.LOGS_DIR / f"{date_str}.log"

    root = logging.getLogger()
    root.setLevel(logging.INFO)
    # Clear handlers in case of repeated invocations in the same process
    root.handlers.clear()

    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    fh = logging.FileHandler(log_path, mode="a", encoding="utf-8")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    root.addHandler(fh)
    root.addHandler(sh)
    return log_path


# ---------------------------------------------------------------------------
# Scrape
# ---------------------------------------------------------------------------
def _scrape_one(site: str, term: str, mode: dict) -> pd.DataFrame | None:
    """Single (site, term, location-mode) scrape. Raises on failure."""
    df = scrape_jobs(
        site_name=[site],
        search_term=term,
        location=mode["location"],
        is_remote=mode["is_remote"],
        results_wanted=cfg.RESULTS_PER_SEARCH,
        hours_old=cfg.HOURS_OLD,
        country_indeed=cfg.COUNTRY_INDEED,
        verbose=0,
    )
    if df is None or df.empty:
        return None
    df = df.copy()
    df["__search_term"] = term
    df["__location_mode"] = mode["label"]
    return df


def run_scrape() -> tuple[pd.DataFrame, list[dict]]:
    """Run all (term, location-mode, site) combinations.

    Each combination is wrapped in try/except — failures are logged and the
    pipeline continues. After SCRAPE_DELAY_SECONDS between calls, full-site
    failures still don't abort the run; the spec calls for "throttle, then
    fall back" behavior.
    """
    frames: list[pd.DataFrame] = []
    attempts: list[dict] = []
    site_failures: dict[str, int] = {s: 0 for s in cfg.SITES}

    total = len(cfg.SEARCH_TERMS) * len(cfg.LOCATION_MODES) * len(cfg.SITES)
    i = 0

    for term in cfg.SEARCH_TERMS:
        for mode in cfg.LOCATION_MODES:
            for site in cfg.SITES:
                i += 1
                stat = {
                    "site": site,
                    "term": term,
                    "mode": mode["label"],
                    "count": 0,
                    "error": None,
                }
                log.info(
                    "[%d/%d] scraping site=%s term=%r mode=%s",
                    i, total, site, term, mode["label"],
                )
                try:
                    df = _scrape_one(site, term, mode)
                    if df is not None:
                        frames.append(df)
                        stat["count"] = len(df)
                        log.info("  -> %d rows", len(df))
                    else:
                        log.info("  -> 0 rows")
                except Exception as e:  # noqa: BLE001 — broad on purpose
                    stat["error"] = repr(e)
                    site_failures[site] = site_failures.get(site, 0) + 1
                    log.warning("  -> FAILED: %s", e)
                attempts.append(stat)
                time.sleep(cfg.SCRAPE_DELAY_SECONDS)

    for site, fails in site_failures.items():
        if fails:
            log.warning("Site %s had %d failed scrapes", site, fails)

    if not frames:
        return pd.DataFrame(), attempts
    raw = pd.concat(frames, ignore_index=True)
    return raw, attempts


# ---------------------------------------------------------------------------
# Filter
# ---------------------------------------------------------------------------
def filter_jobs(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df

    # jobspy returns column `site`; spec calls it `source`.
    if "site" in df.columns and "source" not in df.columns:
        df = df.rename(columns={"site": "source"})

    title = df["title"].fillna("").astype(str)
    include_re = re.compile(cfg.TITLE_MUST_INCLUDE_PATTERN, re.IGNORECASE)
    exclude_re = re.compile(cfg.TITLE_MUST_NOT_INCLUDE_PATTERN, re.IGNORECASE)

    include_mask = title.apply(lambda s: bool(include_re.search(s)))
    exclude_mask = title.apply(lambda s: bool(exclude_re.search(s)))

    before = len(df)
    df = df[include_mask & ~exclude_mask]
    log.info("Title filter: %d -> %d", before, len(df))

    # Salary: drop only when min_amount is present, interval is yearly, and
    # min_amount < MIN_COMP. Missing comp / hourly / non-yearly intervals
    # are kept.
    if {"min_amount", "interval"}.issubset(df.columns):
        before = len(df)
        interval = df["interval"].astype(str).str.lower()
        below_floor = (
            df["min_amount"].notna()
            & interval.eq("yearly")
            & (pd.to_numeric(df["min_amount"], errors="coerce") < cfg.MIN_COMP)
        )
        df = df[~below_floor]
        log.info("Salary filter: %d -> %d", before, len(df))

    if cfg.EXCLUDED_COMPANIES and "company" in df.columns:
        before = len(df)
        excluded = {c.lower() for c in cfg.EXCLUDED_COMPANIES}
        company = df["company"].fillna("").astype(str).str.lower()
        df = df[~company.isin(excluded)]
        log.info("Excluded-company filter: %d -> %d", before, len(df))

    before = len(df)
    df = df.drop_duplicates(subset=["job_url"], keep="first")
    log.info("URL dedup: %d -> %d", before, len(df))

    return df.reset_index(drop=True)


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------
def write_output(df: pd.DataFrame, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "all_jobs.csv"

    cols = [c for c in cfg.OUTPUT_COLUMNS if c in df.columns]
    if df.empty:
        empty = pd.DataFrame(columns=cfg.OUTPUT_COLUMNS)
        empty.to_csv(out_path, index=False)
    else:
        df[cols].to_csv(out_path, index=False)
    return out_path


def print_summary(df: pd.DataFrame, attempts: list[dict]) -> None:
    total_attempts = len(attempts)
    failed = sum(1 for a in attempts if a["error"])
    raw_rows = sum(a["count"] for a in attempts)

    log.info("=" * 60)
    log.info("SUMMARY")
    log.info("=" * 60)
    log.info("Scrape combinations: %d total, %d failed", total_attempts, failed)
    log.info("Raw rows scraped:    %d", raw_rows)
    log.info("After filter+dedup:  %d", len(df))
    if not df.empty and "source" in df.columns:
        by_source = df["source"].value_counts().to_dict()
        log.info("By source:           %s", by_source)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> int:
    date_str = datetime.now().strftime("%Y-%m-%d")
    log_path = setup_logging(date_str)
    log.info("Job-search pipeline (Phase 1) starting for %s", date_str)
    log.info("Project root: %s", cfg.PROJECT_ROOT)
    log.info("Log file:     %s", log_path)

    raw, attempts = run_scrape()
    filtered = filter_jobs(raw)

    out_dir = cfg.RESULTS_DIR / date_str
    out_path = write_output(filtered, out_dir)
    log.info("Wrote %s", out_path)

    print_summary(filtered, attempts)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
