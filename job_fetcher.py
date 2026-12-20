import os
import time
from urllib.parse import quote_plus
import requests


def _build_search_links(query, location="India"):
    """Build direct, live job-search portal links for a role/skill query."""
    q = quote_plus(query)
    loc = quote_plus(location or "India")
    loc_slug = quote_plus((location or "india").lower().replace(",", ""))
    return [
        {"board": "LinkedIn", "url": f"https://www.linkedin.com/jobs/search/?keywords={q}&location={loc}"},
        {"board": "Indeed", "url": f"https://in.indeed.com/jobs?q={q}&l={loc}"},
        {"board": "Wellfound", "url": f"https://wellfound.com/jobs?q={q}"},
        {"board": "Glassdoor", "url": f"https://www.glassdoor.co.in/Job/jobs.htm?sc.keyword={q}&locKeyword={loc_slug}"},
    ]


def fetch_jobs_adzuna(skills, location="India", max_results=6):
    """
    Fetch live jobs using Adzuna API if ADZUNA_APP_ID and ADZUNA_APP_KEY
    environment variables are configured.
    """
    app_id = os.environ.get("ADZUNA_APP_ID", "").strip()
    api_key = os.environ.get("ADZUNA_API_KEY", "").strip()
    if not app_id or not api_key:
        return []

    jobs = []
    country = os.environ.get("ADZUNA_COUNTRY", "in").strip() or "in"
    for skill in list(skills)[:3]:
        try:
            url = f"https://api.adzuna.com/v1/api/jobs/{country}/search/1"
            params = {
                "app_id": app_id,
                "app_key": api_key,
                "what": skill,
                "where": location,
                "results_per_page": 4,
            }
            response = requests.get(url, params=params, timeout=8)
            if response.status_code == 200:
                data = response.json()
                for job in data.get("results", []):
                    title = job.get("title", "Open Role")
                    jobs.append({
                        "title": title,
                        "company": job.get("company", {}).get("display_name", "Hiring Company"),
                        "location": job.get("location", {}).get("display_name", location),
                        "skills_required": [skill],
                        "url": job.get("redirect_url", "#"),
                        "source": "Adzuna Live API",
                        "salary": job.get("salary_max") or "Not disclosed",
                        "boards": _build_search_links(title, location),
                    })
                    if len(jobs) >= max_results:
                        return jobs
            time.sleep(0.25)
        except Exception:
            continue
    return jobs


def fetch_jobs_simple(skills, location="India", max_results=6, title=""):
    """
    Return live Adzuna jobs when API keys are set, otherwise generate curated
    multi-board search tracks tailored to the user's title and detected skills.
    """
    skill_list = [s for s in skills if s]
    if not skill_list and title:
        skill_list = [title]
    if not skill_list:
        skill_list = ["Software Developer"]

    live_jobs = fetch_jobs_adzuna(skill_list, location=location, max_results=max_results)
    if live_jobs:
        return live_jobs

    jobs = []
    # 1. Role-first track combining user title + top 2 skills
    top_pair = skill_list[:2]
    if title:
        combined_query = f"{title} {' '.join(top_pair)}".strip()
        jobs.append({
            "title": f"{title} Roles",
            "company": "Live Multi-Board Search",
            "location": location or "India",
            "skills_required": skill_list[:4],
            "url": _build_search_links(combined_query, location)[0]["url"],
            "source": "Live Search Track",
            "boards": _build_search_links(combined_query, location),
        })

    # 2. Skill-specific job tracks across real boards
    for skill in skill_list:
        if len(jobs) >= max_results:
            break
        query = f"{skill} Developer" if len(skill.split()) == 1 else skill
        jobs.append({
            "title": f"{skill} Specialist / Developer",
            "company": "Live Multi-Board Search",
            "location": location or "India",
            "skills_required": [skill] + [s for s in top_pair if s.lower() != skill.lower()][:2],
            "url": _build_search_links(query, location)[0]["url"],
            "source": "Live Search Track",
            "boards": _build_search_links(query, location),
        })

    return jobs[:max_results]


def match_jobs_to_user(user_skills, jobs):
    """Score and sort job tracks by overlapping skills (0-100%)."""
    user_lower = {s.lower() for s in user_skills if s}
    matched_jobs = []
    for job in jobs:
        req = job.get("skills_required", [])
        req_lower = {s.lower() for s in req if s}
        overlap = len(req_lower.intersection(user_lower))
        total_req = max(1, len(req_lower))
        enriched = dict(job)
        enriched["match_score"] = overlap
        enriched["match_total"] = len(req_lower)
        enriched["match_pct"] = round((overlap / total_req) * 100) if user_lower else 50
        matched_jobs.append(enriched)

    matched_jobs.sort(key=lambda x: (x.get("match_pct", 0), x.get("match_score", 0)), reverse=True)
    return matched_jobs


if __name__ == "__main__":
    sample_skills = ["Python", "Flask", "JavaScript"]
    found = match_jobs_to_user(sample_skills, fetch_jobs_simple(sample_skills, title="Full-Stack Developer"))
    print(f"Generated {len(found)} job tracks. Top: {found[0]['title']} ({found[0]['match_pct']}%)")
