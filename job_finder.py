from urllib.parse import quote_plus
import requests
from bs4 import BeautifulSoup


def find_jobs(skill, location="India", max_results=5):
    """
    Search Indeed for a skill and return structured, XSS-safe job dictionaries.
    Falls back cleanly to direct search links when blocked or offline.
    """
    clean_skill = (skill or "").strip() or "Software Developer"
    clean_loc = (location or "India").strip()
    search_url = f"https://in.indeed.com/jobs?q={quote_plus(clean_skill)}&l={quote_plus(clean_loc)}"
    jobs = []
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        }
        response = requests.get(search_url, headers=headers, timeout=6)
        if response.status_code == 200:
            soup = BeautifulSoup(response.text, "html.parser")
            for div in soup.select("a.tapItem")[:max_results]:
                job_title = div.find("h2", class_="jobTitle")
                company = div.find("span", class_="companyName")
                location_elem = div.find("div", class_="companyLocation")
                href = div.get("href", "")
                url = href if href.startswith("http") else f"https://in.indeed.com{href}"
                jobs.append({
                    "title": job_title.get_text(strip=True) if job_title else f"{clean_skill} Role",
                    "company": company.get_text(strip=True) if company else "See listing",
                    "location": location_elem.get_text(strip=True) if location_elem else clean_loc,
                    "url": url,
                    "is_fallback": False,
                })
    except Exception:
        pass

    if not jobs:
        jobs.append({
            "title": f"Search {clean_skill} jobs on Indeed",
            "company": "Direct live board search",
            "location": clean_loc,
            "url": search_url,
            "is_fallback": True,
        })
        jobs.append({
            "title": f"Search {clean_skill} jobs on LinkedIn",
            "company": "Direct live board search",
            "location": clean_loc,
            "url": f"https://www.linkedin.com/jobs/search/?keywords={quote_plus(clean_skill)}&location={quote_plus(clean_loc)}",
            "is_fallback": True,
        })

    return jobs
