"""
SkillMatchingService — Dedicated 5-bucket skill matching engine:
A. exact_matches       — Explicitly present in candidate profile
B. semantic_matches    — Closely related, NOT equivalent (e.g., JavaScript <-> TypeScript)
C. missing_skills      — Required/mentioned in JD with no exact or semantic match
D. preferred_skills    — Nice-to-have skills from JD (flagged matched vs missing)
E. verified_experience — Skills backed by actual projects, internships, or work experience
"""

from services.candidate_profile_service import CandidateProfileService

# Explicit relatedness graph: entries are RELATED, never treated as identical/equivalent!
RELATED_SKILLS = {
    "javascript": [("typescript", "Strongly typed superset of JavaScript")],
    "typescript": [("javascript", "Underlying dynamic language of TypeScript")],
    "sql": [
        ("postgresql", "Specific relational SQL database engine"),
        ("mysql", "Specific relational SQL database engine"),
        ("sqlite", "Embedded SQL database engine"),
        ("sql server", "Enterprise relational SQL database"),
    ],
    "postgresql": [("sql", "Query language used by PostgreSQL"), ("mysql", "Related relational SQL database")],
    "mysql": [("sql", "Query language used by MySQL"), ("postgresql", "Related relational SQL database")],
    "sqlite": [("sql", "Query language used by SQLite"), ("postgresql", "Related relational SQL database")],
    "react": [
        ("next.js", "Full-stack framework built on React"),
        ("vue.js", "Related component-based UI framework"),
        ("angular", "Related frontend web framework"),
        ("redux", "State management often paired with React"),
    ],
    "next.js": [("react", "Core UI library powering Next.js")],
    "vue.js": [("react", "Related component-based UI framework"), ("nuxt.js", "Meta-framework built on Vue.js")],
    "flask": [("django", "Related Python web framework"), ("fastapi", "Related Python API framework")],
    "django": [("flask", "Related Python web framework"), ("fastapi", "Related Python API framework")],
    "fastapi": [("flask", "Related Python web framework"), ("django", "Related Python web framework")],
    "node.js": [("express", "Web framework running on Node.js"), ("nestjs", "Framework built on Node.js")],
    "express": [("node.js", "Runtime powering Express")],
    "docker": [("kubernetes", "Container orchestration often paired with Docker")],
    "kubernetes": [("docker", "Containerization runtime commonly used with Kubernetes")],
    "aws": [("gcp", "Comparable cloud platform"), ("azure", "Comparable cloud platform"), ("google cloud", "Comparable cloud platform")],
    "gcp": [("aws", "Comparable cloud platform"), ("azure", "Comparable cloud platform")],
    "google cloud": [("aws", "Comparable cloud platform"), ("azure", "Comparable cloud platform")],
    "azure": [("aws", "Comparable cloud platform"), ("gcp", "Comparable cloud platform")],
    "ci/cd": [("github actions", "CI/CD automation tool"), ("jenkins", "CI/CD automation tool")],
    "github actions": [("ci/cd", "Delivery practice implemented via GitHub Actions"), ("jenkins", "Alternative CI/CD tool")],
    "jenkins": [("ci/cd", "Delivery practice implemented via Jenkins"), ("github actions", "Alternative CI/CD tool")],
    "tensorflow": [("pytorch", "Comparable deep learning framework"), ("keras", "High-level API on TensorFlow")],
    "pytorch": [("tensorflow", "Comparable deep learning framework")],
    "mongodb": [("firebase", "Related NoSQL document database"), ("firestore", "Related NoSQL document database")],
    "git": [("github", "Git hosting platform"), ("gitlab", "Git hosting platform")],
    "github": [("git", "Underlying version control system")],
    "gitlab": [("git", "Underlying version control system")],
    "rest api": [("graphql", "Alternative API architecture"), ("grpc", "Alternative RPC API architecture")],
    "graphql": [("rest api", "Alternative API architecture")],
    "tailwind css": [("css", "Underlying styling language"), ("bootstrap", "Alternative CSS framework")],
    "bootstrap": [("css", "Underlying styling language"), ("tailwind css", "Alternative CSS framework")],
    "pytest": [("unit testing", "Testing practice"), ("jest", "JS testing equivalent")],
    "jest": [("unit testing", "Testing practice"), ("pytest", "Python testing equivalent")],
    "agile": [("scrum", "Agile delivery framework"), ("kanban", "Agile workflow method")],
    "scrum": [("agile", "Broader iterative methodology")],
}


class SkillMatchingService:
    """Compares parsed JD requirements against candidate master profile."""

    @staticmethod
    def match(profile, parsed_jd):
        corpus = CandidateProfileService.build_evidence_corpus(profile)
        cand_skills = corpus["all_skills"]
        cand_map = {s.lower(): s for s in cand_skills}
        verified_exp_keys = corpus["verified_experience_skill_keys"]

        jd_mandatory = list(parsed_jd.get("mandatory_skills") or [])
        jd_tech = list(parsed_jd.get("technical_skills") or [])
        jd_soft = list(parsed_jd.get("soft_skills") or [])
        jd_preferred = list(parsed_jd.get("preferred_skill_tags") or [])
        pref_lower = {s.lower() for s in jd_preferred}

        # Combined required pool (technical + mandatory + soft) excluding preferred-only
        seen_req = set()
        required_pool = []
        for s in jd_mandatory + jd_tech + jd_soft:
            k = s.lower()
            if k not in seen_req and k not in pref_lower:
                seen_req.add(k)
                required_pool.append(s)

        exact_matches = []
        semantic_matches = []
        missing_skills = []
        verified_experience = []

        for req in required_pool:
            req_low = req.lower()
            if req_low in cand_map:
                exact_matches.append(req)
                if req_low in verified_exp_keys:
                    verified_experience.append(req)
                continue

            # Look for explicit semantic relatedness (NEVER classified as exact!)
            related_found = None
            for cand_key, relation in RELATED_SKILLS.get(req_low, []):
                if cand_key in cand_map:
                    related_found = {
                        "jd_skill": req,
                        "candidate_skill": cand_map[cand_key],
                        "relation": relation,
                        "equivalent": False,
                    }
                    break
            if related_found:
                semantic_matches.append(related_found)
            else:
                missing_skills.append(req)

        # Evaluate preferred skills separately
        preferred_report = []
        seen_pref = set()
        for pref in jd_preferred:
            pk = pref.lower()
            if pk in seen_pref:
                continue
            seen_pref.add(pk)
            status = "exact" if pk in cand_map else "missing"
            if status == "missing":
                for cand_key, relation in RELATED_SKILLS.get(pk, []):
                    if cand_key in cand_map:
                        status = "semantic"
                        break
            preferred_report.append({
                "skill": pref,
                "status": status,
                "verified_in_experience": pk in verified_exp_keys,
            })

        total_req = len(required_pool)
        # Exact counts 1.0, semantic counts 0.35 (clearly never equivalent!)
        weighted_score = (len(exact_matches) + 0.35 * len(semantic_matches)) / total_req if total_req else 0.0
        match_percentage = round(min(100, weighted_score * 100)) if total_req else 0

        return {
            "exact_matches": exact_matches,
            "semantic_matches": semantic_matches,
            "missing_skills": missing_skills,
            "preferred_skills": preferred_report,
            "verified_experience": verified_experience,
            "total_required": total_req,
            "exact_match_pct": round((len(exact_matches) / total_req) * 100) if total_req else 0,
            "match_percentage": match_percentage,
            "note": "Related technologies (e.g., JavaScript vs TypeScript, SQL vs PostgreSQL, React vs Next.js) are listed as semantic matches and never treated as exact equivalents.",
        }
