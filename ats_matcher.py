"""Resume extraction, industrial-role gatekeeping and explainable CV matching."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

PROFILE = {
    "name": "Vinayak Suresh Boragale",
    "experience_years": 14,
    "summary": (
        "14+ years in Supplier Quality Assurance, Vendor Development and "
        "Manufacturing Quality across automotive, steel, pumps and industrial manufacturing."
    ),
    "certifications": [
        "IATF 16949:2016", "ISO 9001:2015", "ISO 14001:2015",
        "ISO 45001:2018", "IMS Internal Auditor",
        "Post-Graduate Diploma in Industrial Safety, Health & Environment",
    ],
    "skills": [
        "supplier quality", "supplier development", "vendor development",
        "supplier audit", "process audit", "product audit", "system audit",
        "APQP", "PPAP", "FAI", "8D", "SCAR", "5 why", "fishbone",
        "root cause analysis", "RCA", "CAPA", "PFMEA", "control plan",
        "MSA", "SPC", "lean", "kaizen", "castings", "forgings",
        "stamping", "fabrication", "welding", "machining", "foundry",
        "CMM", "metrology", "GD&T", "NDT", "RoHS", "REACH",
        "VDA 6.3", "PPM", "COPQ", "IATF 16949", "ISO 9001",
        "manufacturing quality", "incoming inspection", "process quality",
        "customer complaints", "continuous improvement",
    ],
}

# Role gate: reject unrelated sectors/functions before calculating any score.
BLOCK_TERMS = [
    "software engineer", "software developer", "web developer", "application developer",
    "data scientist", "data analyst", "devops", "cloud engineer", "cyber security",
    "IT support", "information technology", "pharma", "pharmaceutical",
    "clinical", "food safety", "food technologist", "restaurant", "sales manager",
    "business development executive", "account executive", "telecaller",
    "medical representative", "marketing executive",
]
INDUSTRIAL_TERMS = [
    "supplier quality", "supplier development", "supplier assurance",
    "vendor quality", "vendor development", "quality assurance",
    "quality manager", "quality engineer", "manufacturing quality",
    "industrial quality", "plant quality", "supplier industrialization",
    "supplier performance", "supplier audit", "sqe", "sqa",
]
INDUSTRY_TERMS = [
    "manufacturing", "automotive", "automobile", "steel", "foundry", "casting",
    "forging", "fabrication", "welding", "machining", "industrial",
    "engineering", "pump", "heavy equipment", "construction equipment",
    "aerospace", "railway", "energy", "oil and gas", "power",
]
CORE_DUTIES = [
    "supplier audit", "supplier development", "supplier quality",
    "root cause", "corrective action", "8d", "ppap", "apqp",
    "process improvement", "ppm", "incoming quality", "vendor performance",
    "customer complaint", "quality management", "continuous improvement",
]
COMMODITY_GROUPS = {
    "Castings / Foundry": ["casting", "castings", "foundry", "moulding", "molding"],
    "Forgings": ["forging", "forgings", "forged"],
    "Fabrication / Welding": ["fabrication", "welding", "welded", "sheet metal"],
    "Machining": ["machining", "cnc", "turning", "milling", "precision machining"],
    "Stamping": ["stamping", "press shop", "pressed components"],
    "Automotive": ["automotive", "automobile", "vehicle", "tier 1", "tier-1"],
    "Industrial equipment": ["pump", "industrial equipment", "heavy equipment", "machinery"],
}
EXPERIENCE_RE = re.compile(r"(\d{1,2})\s*\+?\s*(?:years|yrs)", re.I)


def extract_resume_text(uploaded_file: Any) -> str:
    """Extract text from a Streamlit upload or filesystem path (PDF, DOCX, TXT)."""
    name = getattr(uploaded_file, "name", str(uploaded_file))
    suffix = Path(name).suffix.lower()
    if hasattr(uploaded_file, "getvalue"):
        data = uploaded_file.getvalue()
    else:
        data = Path(uploaded_file).read_bytes()

    if suffix == ".pdf":
        from io import BytesIO
        from pypdf import PdfReader
        reader = PdfReader(BytesIO(data))
        return "\n".join(page.extract_text() or "" for page in reader.pages).strip()
    if suffix == ".docx":
        from io import BytesIO
        from docx import Document
        doc = Document(BytesIO(data))
        return "\n".join(p.text for p in doc.paragraphs).strip()
    if suffix in {".txt", ".text"}:
        return data.decode("utf-8", errors="replace").strip()
    raise ValueError("Unsupported resume format. Upload PDF, DOCX or TXT.")


def _normalise(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").lower()).strip()


def assess_role(title: str, description: str = "", location: str = "") -> Dict[str, Any]:
    """Return whether a role belongs to industrial/manufacturing Supplier Quality."""
    combined = _normalise(" ".join([title, description, location]))
    title_text = _normalise(title)
    blocked = [term for term in BLOCK_TERMS if term in combined]
    role_hits = [term for term in INDUSTRIAL_TERMS if term in title_text or term in combined]
    industry_hits = [term for term in INDUSTRY_TERMS if term in combined]
    is_industrial = bool(role_hits and (industry_hits or any(
        term in title_text for term in INDUSTRIAL_TERMS[:]
    )))
    accepted = not blocked and is_industrial
    reason = (
        "Accepted: industrial/manufacturing quality role."
        if accepted else
        ("Blocked unrelated function/sector: " + ", ".join(blocked[:4]) if blocked else
         "Rejected: insufficient evidence of an industrial Supplier Quality / Manufacturing Quality role.")
    )
    return {
        "accepted": accepted, "reason": reason,
        "role_hits": role_hits, "industry_hits": industry_hits,
        "blocked_terms": blocked,
    }


def _contains(text: str, term: str) -> bool:
    return term in text if " " in term or "/" in term else bool(
        re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", text)
    )


def match_job(title: str, description: str = "", location: str = "",
              resume_text: Optional[str] = None,
              experience_years: Optional[int] = None) -> Dict[str, Any]:
    """Weighted score: role/India bridge 25, technical 45, duties 20, experience 10."""
    jd = _normalise(" ".join([title, description, location]))
    profile_text = _normalise(resume_text) if resume_text else _normalise(
        PROFILE["summary"] + " " + " ".join(PROFILE["skills"]) + " " +
        " ".join(PROFILE["certifications"])
    )
    gate = assess_role(title, description, location)
    skills = PROFILE["skills"]
    matched = [s for s in skills if _contains(jd, s)]
    missing = [s for s in skills if s not in matched]

    # Technical match is grouped to avoid rewarding repeated synonyms excessively.
    groups = {
        "SQA systems": ["supplier quality", "supplier development", "vendor development",
                        "supplier audit", "APQP", "PPAP", "FAI", "VDA 6.3"],
        "Problem solving": ["8D", "SCAR", "5 why", "fishbone", "root cause analysis", "CAPA"],
        "Quality planning/control": ["PFMEA", "control plan", "MSA", "SPC", "IATF 16949"],
        "Commodities": [term for values in COMMODITY_GROUPS.values() for term in values],
        "Inspection/compliance": ["CMM", "metrology", "GD&T", "NDT", "RoHS", "REACH"],
        "Performance/CI": ["PPM", "COPQ", "lean", "kaizen", "continuous improvement"],
    }
    group_hits = sum(1 for terms in groups.values() if any(_contains(jd, t) for t in terms))
    technical = min(45.0, 45.0 * group_hits / len(groups))
    duty_hits = sum(1 for term in CORE_DUTIES if _contains(jd, term))
    duties = min(20.0, 20.0 * duty_hits / 7.0)

    years = experience_years if experience_years is not None else PROFILE["experience_years"]
    year_matches = [int(x) for x in EXPERIENCE_RE.findall(jd)]
    required_years = max(year_matches) if year_matches else None
    if required_years is None or required_years <= years:
        experience_score = 10.0
    elif required_years <= years + 2:
        experience_score = 6.0
    elif required_years <= years + 4:
        experience_score = 3.0
    else:
        experience_score = 0.0

    # Role/India bridge: role evidence plus whether India-based eligibility is explicit/likely.
    role_component = 15.0 if gate["accepted"] else 0.0
    india_terms = ["india", "india-based", "based in india", "work from india",
                   "remote", "global remote", "relocation", "visa sponsorship"]
    bridge_component = 10.0 if any(t in jd for t in india_terms) else 5.0
    role_fit = role_component + bridge_component
    raw_score = role_fit + technical + duties + experience_score
    score = round(raw_score if gate["accepted"] else 0.0, 1)

    # For a custom resume, report skills found in the supplied CV; baseline otherwise.
    if resume_text:
        profile_skills = [s for s in skills if _contains(profile_text, s)]
        missing = [s for s in profile_skills if not _contains(jd, s)]
        matched = [s for s in profile_skills if _contains(jd, s)]
    return {
        "score": score, "accepted": gate["accepted"], "gate": gate,
        "components": {
            "role_india_bridge": round(role_fit, 1),
            "technical_commodity": round(technical, 1),
            "core_sqa_duties": round(duties, 1),
            "experience": round(experience_score, 1),
        },
        "matched_skills": matched, "missing_skills": missing,
        "required_years_detected": required_years,
        "candidate_years": years,
        "recommendation": (
            "Strong match" if score >= 85 else
            "Good match" if score >= 70 else
            "Review carefully" if score >= 50 else "Low match"
        ),
    }


def generate_cover_note(title: str, company: str, description: str,
                        score_result: Dict[str, Any]) -> str:
    matched = ", ".join(score_result.get("matched_skills", [])[:9]) or "supplier and manufacturing quality"
    return f"""Dear Hiring Team,

I am writing to express my interest in the {title} position at {company or "your organisation"}. I bring more than 14 years of experience in Supplier Quality Assurance, Supplier Development and Manufacturing Quality across industrial manufacturing, automotive, steel and pump environments.

My experience includes supplier audits and development, APQP, PPAP, FAI, 8D problem solving, SCAR, CAPA, PFMEA, Control Plans, MSA, SPC and continuous improvement. I have worked with manufacturing commodities including castings, forgings, stamping, fabrication, welding and machining. My quality approach is focused on practical root-cause elimination, supplier process capability, customer satisfaction and measurable PPM/COPQ improvement, including annual defect reductions of approximately 20–30%.

I am a certified internal auditor for IATF 16949:2016, ISO 9001:2015, ISO 14001:2015 and ISO 45001:2018. The role's relevant areas—{matched}—align with my background, and I would welcome the opportunity to discuss how I can contribute to your supplier and manufacturing quality objectives.

Regards,
Vinayak Suresh Boragale
+91 9890897235 | vboragale@gmail.com
"""
