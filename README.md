# Supplier Quality Job Finder

A Streamlit dashboard for skills-first discovery of industrial Supplier Quality,
Supplier Development and Manufacturing Quality roles, with SQLite application
tracking and a daily GitHub Actions scan.

## Candidate baseline

The built-in profile reflects the supplied 14+ year Supplier Quality and
Manufacturing Quality background. Upload a current PDF, DOCX or TXT CV in the
sidebar to refine the manual JD comparison.

## Run locally

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

## Configure API keys

Set environment variables locally, or add secrets in Streamlit Community Cloud:

```toml
SERPER_API_KEY = "your-serper-key"
ADZUNA_APP_ID = "your-adzuna-app-id"
ADZUNA_APP_KEY = "your-adzuna-app-key"
```

Serper is the primary discovery source. Remotive is queried as a remote-job
fallback. Adzuna is optional. The application runs without any keys; the
diagnostics panel explains which sources were skipped.

## GitHub Actions

1. Push the repository to GitHub.
2. In **Settings → Secrets and variables → Actions**, add `SERPER_API_KEY`.
3. Optionally add `ADZUNA_APP_ID` and `ADZUNA_APP_KEY`.
4. Enable Actions and run **Daily Supplier Quality Job Scan** manually once.
5. The workflow runs daily at 03:00 UTC (08:30 IST) and commits `data/job_scan.json`.

The workflow needs repository contents write permission. If branch protection
prevents direct pushes, configure an allowed bot/PR workflow or adjust branch
rules.

## Streamlit Community Cloud

Deploy the repository with `app.py` as the entry point. Add the API keys under
App settings → Secrets. SQLite storage is local to the running app and may not
persist across restarts/redeployments on ephemeral hosting; use a persistent
database service if durable multi-instance production tracking is required.

## Matching model

- 25% Role & India-bridge fit
- 45% Technical / commodity skill match
- 20% Core Supplier Quality duties
- 10% Experience-years check

The role gate rejects clearly unrelated IT/software, pharma, food and sales
roles and requires industrial/manufacturing quality evidence. Scores are
heuristic ATS-style estimates, not employer ATS scores. Job descriptions may
be incomplete, and candidates should verify eligibility, posting date and
application links on the original employer site.

## Data and privacy

The candidate baseline is stored in source code as requested. Do not publish
private resume files, API keys, or the SQLite application database in a public
repository. Add keys only through GitHub/Streamlit secrets.
