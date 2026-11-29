"""Collect recent job leads from Serper, Remotive and optional Adzuna."""
from __future__ import annotations

import json
import os
import re
import hashlib
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

from ats_matcher import assess_role, match_job

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
OUTPUT_FILE = DATA_DIR / "job_scan.json"
SERPER_URL = "https://google.serper.dev/search"
TIMEOUT = 25
LOG = logging.getLogger("job_collector")
SEARCH_QUERIES = [
    'site:linkedin.com/jobs/view ("Supplier Quality" OR "Supplier Development" OR "Supplier Quality Engineer") manufacturing',
    'site:naukri.com/job-listings ("Supplier Quality" OR "Supplier Development" OR "Vendor Quality")',
    '("Supplier Quality Manager" OR "Supplier Quality Engineer" OR "Supplier Development") manufacturing India',
]


def get_secret(name: str, default: Optional[str] = None) -> Optional[str]:
    value = os.getenv(name)
    if value:
        return value
    try:
        import streamlit as st
        value = st.secrets.get(name)
        if value:
            return str(value)
    except Exception:
        pass
    return default


def _job_key(url: str, title: str, company: str) -> str:
    seed = url.strip() or f"{title}|{company}"
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:24]


def _guess_mode(text: str) -> str:
    t = text.lower()
    if "hybrid" in t:
        return "Hybrid"
    if "remote" in t or "work from home" in t:
        return "Remote"
    if "onsite" in t or "on-site" in t:
        return "Onsite"
    return "Unspecified"


def _guess_location(text: str) -> str:
    # Use source-provided location text only; do not infer an exact city.
    match = re.search(r"(?:location|based in)\s*[:\-]?\s*([A-Z][A-Za-z .,'/-]{2,55})", text)
    return match.group(1).strip(" .,-") if match else ""


def _serper_search(api_key: str, query: str) -> List[Dict[str, Any]]:
    response = requests.post(
        SERPER_URL,
        headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
        json={"q": query, "tbs": "qdr:d", "gl": "in", "num": 20},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    payload = response.json()
    return payload.get("organic", []) or []


def collect_serper(api_key: str) -> List[Dict[str, Any]]:
    found: List[Dict[str, Any]] = []
    for query in SEARCH_QUERIES:
        try:
            results = _serper_search(api_key, query)
            for item in results:
                url = str(item.get("link", "")).strip()
                if not url.startswith(("https://", "http://")):
                    continue
                title = str(item.get("title", "Untitled role")).strip()
                snippet = str(item.get("snippet", "")).strip()
                combined = f"{title} {snippet}"
                source = "LinkedIn" if "linkedin.com" in url else (
                    "Naukri" if "naukri.com" in url else "Google/Employer"
                )
                found.append({
                    "title": title, "company": "",
                    "location": _guess_location(combined),
                    "work_mode": _guess_mode(combined), "source": source,
                    "url": url, "posted_at": "Past 24 hours (Google date filter)",
                    "snippet": snippet, "country_scope": "India",
                })
        except requests.RequestException as exc:
            LOG.warning("Serper query failed: %s", exc)
        except (ValueError, TypeError) as exc:
            LOG.warning("Could not parse Serper response: %s", exc)
    return found


def collect_remotive() -> List[Dict[str, Any]]:
    """Fallback feed. The API has no guaranteed 24h filter; dates are checked locally."""
    try:
        response = requests.get("https://remotive.com/api/remote-jobs",
                                params={"search": "supplier quality"}, timeout=TIMEOUT)
        response.raise_for_status()
        jobs = response.json().get("jobs", [])
    except (requests.RequestException, ValueError, TypeError) as exc:
        LOG.warning("Remotive fallback unavailable: %s", exc)
        return []
    output = []
    for item in jobs:
        output.append({
            "title": item.get("title", ""),
            "company": item.get("company_name", ""),
            "location": item.get("candidate_required_location", "Remote"),
            "work_mode": "Remote", "source": "Remotive",
            "url": item.get("url", ""),
            "posted_at": item.get("publication_date", ""),
            "snippet": re.sub(r"<[^>]+>", " ", item.get("description", ""))[:1600],
            "country_scope": "Outside India",
        })
    return output


def collect_adzuna(app_id: str, app_key: str,
                   countries: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    output = []
    for country in countries or ["in", "gb", "us", "au", "ca"]:
        url = f"https://api.adzuna.com/v1/api/jobs/{country}/search/1"
        try:
            response = requests.get(url, params={
                "app_id": app_id, "app_key": app_key, "results_per_page": 30,
                "what": "supplier quality OR supplier development",
                "content-type": "application/json",
            }, timeout=TIMEOUT)
            response.raise_for_status()
            results = response.json().get("results", [])
        except (requests.RequestException, ValueError, TypeError) as exc:
            LOG.warning("Adzuna %s unavailable: %s", country, exc)
            continue
        for item in results:
            loc = item.get("location", {}).get("display_name", "")
            output.append({
                "title": item.get("title", ""),
                "company": item.get("company", {}).get("display_name", ""),
                "location": loc, "work_mode": _guess_mode(loc + " " + item.get("description", "")),
                "source": f"Adzuna ({country.upper()})",
                "url": item.get("redirect_url", ""),
                "posted_at": item.get("created", ""),
                "snippet": re.sub(r"<[^>]+>", " ", item.get("description", ""))[:1800],
                "country_scope": "India" if country.lower() == "in" else "Outside India",
            })
    return output


def _is_recent(posted_at: str) -> bool:
    if not posted_at:
        return False
    if "past 24 hours" in posted_at.lower():
        return True
    try:
        dt = datetime.fromisoformat(posted_at.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        age_hours = (datetime.now(timezone.utc) - dt.astimezone(timezone.utc)).total_seconds() / 3600
        return 0 <= age_hours <= 24
    except (ValueError, TypeError):
        return False


def scan_jobs() -> Dict[str, Any]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    collected: List[Dict[str, Any]] = []
    diagnostics = []
    serper_key = get_secret("SERPER_API_KEY")
    adzuna_id, adzuna_key = get_secret("ADZUNA_APP_ID"), get_secret("ADZUNA_APP_KEY")

    if serper_key:
        before = len(collected)
        collected.extend(collect_serper(serper_key))
        diagnostics.append(f"Serper: {len(collected) - before} raw results")
    else:
        diagnostics.append("Serper skipped: SERPER_API_KEY not configured.")

    before = len(collected)
    collected.extend(collect_remotive())
    diagnostics.append(f"Remotive: {len(collected) - before} raw results")

    if adzuna_id and adzuna_key:
        before = len(collected)
        collected.extend(collect_adzuna(adzuna_id, adzuna_key))
        diagnostics.append(f"Adzuna: {len(collected) - before} raw results")
    else:
        diagnostics.append("Adzuna skipped: ADZUNA_APP_ID / ADZUNA_APP_KEY not configured.")

    deduped = {}
    for job in collected:
        url = str(job.get("url", "")).strip()
        if not url.startswith(("https://", "http://")):
            continue
        title, description = job.get("title", ""), job.get("snippet", "")
        gate = assess_role(title, description, job.get("location", ""))
        if not gate["accepted"]:
            continue
        if not _is_recent(job.get("posted_at", "")):
            continue
        result = match_job(title, description, job.get("location", ""))
        job.update(result)
        job["job_key"] = _job_key(url, title, job.get("company", ""))
        deduped[url] = job

    jobs = sorted(deduped.values(), key=lambda x: x.get("score", 0), reverse=True)
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "scan_window_hours": 24,
        "jobs": jobs,
        "diagnostics": diagnostics + [
            f"Accepted recent industrial Supplier Quality roles: {len(jobs)}",
            "Note: Google date filtering and source publication timestamps are best-effort; verify dates on the employer page.",
        ],
    }
    OUTPUT_FILE.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return payload


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    result = scan_jobs()
    print(f"Saved {len(result['jobs'])} qualifying jobs to {OUTPUT_FILE}")
    for line in result["diagnostics"]:
        print("-", line)
