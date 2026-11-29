"""Streamlit dashboard for live job discovery, ATS assessment and application tracking."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd
import streamlit as st

from ats_matcher import PROFILE, extract_resume_text, match_job, generate_cover_note
from database import init_db, list_jobs, save_job, update_application

ROOT = Path(__file__).resolve().parent
SCAN_FILE = ROOT / "data" / "job_scan.json"
STATUSES = ["Saved", "Applied", "Interview", "Offer", "Rejected", "Not Interested"]

st.set_page_config(page_title="Supplier Quality Job Finder", page_icon="🔎",
                   layout="wide", initial_sidebar_state="expanded")
init_db()


def load_scan() -> Dict[str, Any]:
    if not SCAN_FILE.exists():
        return {"jobs": [], "diagnostics": ["No scan file yet. Run a scan or the GitHub workflow."]}
    try:
        return json.loads(SCAN_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"jobs": [], "diagnostics": ["job_scan.json could not be read. Run a fresh scan."]}


def is_india(job: Dict[str, Any]) -> bool:
    scope = str(job.get("country_scope", "")).lower()
    location = str(job.get("location", "")).lower()
    return scope == "india" or any(x in location for x in ["india", "maharashtra", "pune", "nashik", "mumbai", "bengaluru", "bangalore", "chennai", "hyderabad", "gurugram", "gurgaon", "delhi", "kolkata", "noida"])


def job_age_hours(posted_at: str) -> float:
    if "past 24 hours" in str(posted_at).lower():
        return 12.0
    try:
        dt = datetime.fromisoformat(str(posted_at).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0.0, (datetime.now(timezone.utc) - dt.astimezone(timezone.utc)).total_seconds() / 3600)
    except (ValueError, TypeError):
        return 99999.0


def safe_link(url: str) -> str:
    return url if str(url).startswith(("https://", "http://")) else ""


st.title("🔎 Supplier Quality Job Finder")
st.caption("Skills-first job discovery for industrial Supplier Quality, Supplier Development and Manufacturing Quality roles.")
with st.sidebar:
    st.header("Candidate baseline")
    st.write(f"**{PROFILE['name']}**")
    st.write("14+ years | Supplier Quality | Manufacturing")
    st.caption("Baseline profile is built in. Upload your latest CV to refine the manual JD assessment.")
    resume_upload = st.file_uploader("Optional CV (PDF / DOCX / TXT)", type=["pdf", "docx", "txt"], key="resume")
    resume_text = None
    if resume_upload:
        try:
            resume_text = extract_resume_text(resume_upload)
            st.success(f"Resume text extracted ({len(resume_text):,} characters).")
        except Exception as exc:
            st.error(f"Resume extraction failed: {exc}")

tab_scan, tab_jd = st.tabs(["Live 24h Job Scanner & Tracker", "Paste JD to Score & Draft Cover Note"])

with tab_scan:
    st.subheader("Live job scanner")
    scan_data = load_scan()
    jobs = scan_data.get("jobs", [])
    c1, c2, c3 = st.columns(3)
    c1.metric("Qualifying jobs", len(jobs))
    c2.metric("Strong matches (85%+)", sum(1 for j in jobs if float(j.get("score", 0)) >= 85))
    c3.metric("Last scan (UTC)", str(scan_data.get("generated_at", "Not scanned"))[:19].replace("T", " "))
    with st.sidebar:
        st.divider()
        st.subheader("Job filters")
        age_filter = st.selectbox("Posting Age", ["Last 24 hours", "Last 48 hours", "Any time"])
        location_filter = st.selectbox("Location", ["India", "Outside India"])
        mode_filter = st.multiselect("Work Mode", ["Remote", "Hybrid", "Onsite", "Unspecified"],
                                     default=["Remote", "Hybrid", "Onsite", "Unspecified"])
        min_score = st.slider("Minimum CV Match %", 0, 100, 70, 5)
    search_col1, search_col2 = st.columns([1, 1])
    with search_col1:
        st.markdown("[LinkedIn — Supplier Quality, past 24 hours](https://www.linkedin.com/jobs/search/?keywords=Supplier%20Quality%20Supplier%20Development&f_TPR=r86400)")
    with search_col2:
        st.markdown("[Naukri — Supplier Quality search](https://www.naukri.com/supplier-quality-jobs)")
    if st.button("🔄 Scan Fresh 24h Jobs Now", type="primary"):
        with st.spinner("Collecting and screening job listings..."):
            try:
                from job_collector import scan_jobs
                scan_data = scan_jobs()
                jobs = scan_data.get("jobs", [])
                st.success(f"Scan complete. {len(jobs)} qualifying recent roles found.")
                st.rerun()
            except Exception as exc:
                st.error(f"Scan failed: {exc}")
    with st.expander("Diagnostics & scan notes"):
        st.write(f"Scan file: `{SCAN_FILE}`")
        for item in scan_data.get("diagnostics", []):
            st.write(f"• {item}")
        st.info("A listing is considered recent only when its source timestamp is within 24 hours or Google returned it under the past-day filter. Verify posting date, India eligibility and application status at the original source.")

    filtered = []
    for job in jobs:
        age = job_age_hours(job.get("posted_at", ""))
        if age_filter == "Last 24 hours" and age > 24:
            continue
        if age_filter == "Last 48 hours" and age > 48:
            continue
        india = is_india(job)
        if location_filter == "India" and not india:
            continue
        if location_filter == "Outside India" and india:
            continue
        if job.get("work_mode", "Unspecified") not in mode_filter:
            continue
        if float(job.get("score", 0) or 0) < min_score:
            continue
        filtered.append(job)
    st.write(f"Showing **{len(filtered)}** of {len(jobs)} qualifying roles")
    if not filtered:
        st.warning("No jobs match these filters. Lower the match threshold, select more work modes, or run a fresh scan. Missing API keys are shown in Diagnostics.")
    for idx, job in enumerate(filtered):
        score = float(job.get("score", 0) or 0)
        with st.container(border=True):
            left, right = st.columns([5, 1])
            with left:
                st.markdown(f"**{job.get('title', 'Untitled role')}**")
                st.write(" · ".join(x for x in [job.get("company", ""), job.get("location", ""), job.get("work_mode", "Unspecified"), job.get("source", "")] if x))
                st.caption(f"Posted: {job.get('posted_at', 'Date not supplied')} | {job.get('recommendation', '')}")
            with right:
                if score >= 85:
                    st.markdown(f"<span style='background:#d1fae5;color:#065f46;padding:5px 9px;border-radius:12px;font-weight:700'>{score:.0f}% MATCH</span>", unsafe_allow_html=True)
                else:
                    st.metric("CV match", f"{score:.0f}%")
            st.write(job.get("snippet", "")[:700])
            matched = job.get("matched_skills", [])
            missing = job.get("missing_skills", [])
            st.caption("Matched: " + (", ".join(matched[:12]) if matched else "Not specified in listing snippet"))
            with st.expander("Missing skills / score breakdown"):
                st.write("Potentially relevant profile skills not seen in the listing: " + (", ".join(missing[:18]) if missing else "None"))
                st.json(job.get("components", {}))
            url = safe_link(job.get("url", ""))
            if url:
                st.markdown(f"[Open original job posting]({url})")
            if st.button("Save to application tracker", key=f"save_{idx}"):
                try:
                    save_job(job)
                    st.success("Saved to tracker.")
                except Exception as exc:
                    st.error(f"Could not save job: {exc}")

    st.divider()
    st.subheader("Application tracker")
    tracker_status = st.selectbox("Filter tracker status", ["All"] + STATUSES, key="tracker_status")
    tracked = list_jobs(tracker_status)
    if tracked:
        for item in tracked:
            with st.container(border=True):
                a, b, c = st.columns([4, 2, 2])
                a.markdown(f"**{item['title']}** — {item['company'] or 'Company not listed'}")
                a.caption(f"{item['location']} | {item['source']} | Match {item['match_score']:.0f}%")
                if item["url"]:
                    a.markdown(f"[Open posting]({item['url']})")
                current = item["status"] if item["status"] in STATUSES else "Saved"
                new_status = b.selectbox("Status", STATUSES, index=STATUSES.index(current), key=f"status_{item['id']}")
                notes = c.text_input("Notes", value=item["notes"] or "", key=f"notes_{item['id']}")
                if st.button("Update", key=f"update_{item['id']}"):
                    update_application(item["id"], new_status, notes)
                    st.success("Tracker updated.")
                    st.rerun()
    else:
        st.info("No saved applications yet. Save a job above to start tracking.")

with tab_jd:
    st.subheader("Manual job-description assessment")
    jd_title = st.text_input("Job title", placeholder="Supplier Quality Manager")
    jd_company = st.text_input("Company", placeholder="Company name")
    jd_location = st.text_input("Location / eligibility", placeholder="Pune, India / Remote from India")
    jd_text = st.text_area("Paste the complete job description", height=280,
                           placeholder="Paste responsibilities, requirements, experience and location eligibility...")
    if st.button("Score JD & Generate Tailored Cover Note", type="primary", key="score_jd"):
        if not jd_title.strip() or not jd_text.strip():
            st.error("Enter at least a job title and job description.")
        else:
            result = match_job(jd_title, jd_text, jd_location, resume_text=resume_text)
            st.session_state["jd_result"] = result
            st.session_state["jd_cover"] = generate_cover_note(jd_title, jd_company, jd_text, result)
    if "jd_result" in st.session_state:
        result = st.session_state["jd_result"]
        score = result["score"]
        st.metric("ATS-style skills match", f"{score:.1f}%")
        st.write(f"**Decision:** {'PASS — industrial role' if result['accepted'] else 'BLOCKED — outside target role'}")
        st.write(result["gate"]["reason"])
        st.write("**Score components**")
        st.json(result["components"])
        matched_col, missing_col = st.columns(2)
        with matched_col:
            st.markdown("**Matched skills**")
            st.write(", ".join(result["matched_skills"]) or "None identified")
        with missing_col:
            st.markdown("**Missing / not evidenced in JD**")
            st.write(", ".join(result["missing_skills"]) or "None identified")
        st.markdown("**Tailored cover note**")
        st.text_area("Edit or copy your cover note", value=st.session_state["jd_cover"], height=300)
        st.caption("ATS-style estimate, not an employer ATS score. A keyword absent from the pasted JD may still be relevant to the actual role.")
