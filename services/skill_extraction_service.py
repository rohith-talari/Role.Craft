"""
SkillExtractionService — Categorized skill taxonomy with strict word-boundary
matching and exact preservation of distinct technologies (e.g., JavaScript vs
TypeScript, SQL vs PostgreSQL, React vs Next.js).
"""

import re
from services.ai_client import generate_json
from services.prompts import SKILL_EXTRACTION_SYSTEM, build_skill_extraction_prompt

TAXONOMY = {
    "programming_languages": [
        "Python", "JavaScript", "TypeScript", "Java", "C", "C++", "C#", "Go",
        "Rust", "Ruby", "PHP", "Swift", "Kotlin", "Scala", "R", "SQL", "HTML",
        "CSS", "Bash", "Shell", "PowerShell", "MATLAB", "Dart", "Solidity",
    ],
    "frameworks_libraries": [
        "React", "Next.js", "Vue.js", "Nuxt.js", "Angular", "Svelte", "Redux",
        "Tailwind CSS", "Bootstrap", "Sass", "Flask", "Django", "FastAPI",
        "Node.js", "Express", "NestJS", "Spring Boot", "ASP.NET", "Ruby on Rails",
        "Laravel", "GraphQL", "REST API", "gRPC", "WebSockets", "Microservices",
        "TensorFlow", "PyTorch", "Keras", "Scikit-learn", "Pandas", "NumPy",
        "Matplotlib", "OpenCV", "LangChain", "Hugging Face", "Flutter", "React Native",
        "SQLAlchemy", "Prisma", "Hibernate", "Celery",
    ],
    "databases": [
        "PostgreSQL", "MySQL", "SQLite", "MongoDB", "Redis", "Firebase",
        "Firestore", "Supabase", "DynamoDB", "Elasticsearch", "Oracle",
        "SQL Server", "Cassandra", "Neo4j", "BigQuery", "Snowflake",
    ],
    "developer_tools": [
        "Git", "GitHub", "GitLab", "Bitbucket", "Docker", "Kubernetes",
        "Terraform", "Ansible", "CI/CD", "GitHub Actions", "Jenkins", "Linux",
        "Nginx", "Apache", "AWS", "GCP", "Google Cloud", "Azure", "Vercel",
        "Netlify", "Cloudflare", "Heroku", "Postman", "Swagger", "OpenAPI",
        "Jira", "Confluence", "Figma", "Webpack", "Vite", "Pytest", "Jest",
        "Mocha", "Cypress", "Playwright", "Selenium", "JUnit", "Power BI",
        "Tableau", "Excel", "Jupyter", "Airflow", "Kafka", "RabbitMQ", "Spark",
        "Hadoop", "Sentry", "Prometheus", "Grafana", "OAuth", "JWT",
    ],
    "soft_skills": [
        "Leadership", "Communication", "Teamwork", "Collaboration",
        "Problem Solving", "Critical Thinking", "Project Management",
        "Product Management", "Mentoring", "Stakeholder Management",
        "Presentation", "Strategic Planning", "Analytical Thinking",
        "Time Management", "Adaptability", "Ownership", "Agile", "Scrum",
        "Kanban", "Cross-functional",
    ],
}

# Maps into display buckets used by the existing UI
DISPLAY_CATEGORIES = {
    "programming_languages": "Languages",
    "frameworks_libraries": "Frameworks & Libraries",
    "databases": "Databases",
    "developer_tools": "Cloud & Developer Tools",
    "soft_skills": "Soft Skills & Practices",
}

# Narrow unambiguous aliases only (never conflating distinct tech!)
ALIASES = {
    "js": "JavaScript",
    "ts": "TypeScript",
    "py": "Python",
    "postgres": "PostgreSQL",
    "psql": "PostgreSQL",
    "k8s": "Kubernetes",
    "node": "Node.js",
    "nodejs": "Node.js",
    "reactjs": "React",
    "nextjs": "Next.js",
    "vuejs": "Vue.js",
    "tailwindcss": "Tailwind CSS",
    "sklearn": "Scikit-learn",
    "rest apis": "REST API",
    "restful api": "REST API",
    "restful apis": "REST API",
    "github actions": "GitHub Actions",
    "ci-cd": "CI/CD",
    "cicd": "CI/CD",
    "ml": "Machine Learning",
    "nlp": "NLP",
    "llm": "LLM",
    "llms": "LLM",
    "genai": "Generative AI",
    "gen ai": "Generative AI",
}

# Extra AI/Data concepts tracked as technical skills
EXTRA_TECHNICAL = [
    "Machine Learning", "Deep Learning", "NLP", "Computer Vision",
    "Data Analysis", "Data Visualization", "Data Engineering", "Statistics",
    "LLM", "Generative AI", "Prompt Engineering", "RAG", "Fine-tuning",
    "System Design", "TDD", "Unit Testing", "Integration Testing",
    "Accessibility", "WCAG", "Responsive Design", "ETL", "MLOps",
    "HTML5", "CSS3", "Object-Oriented Programming", "OOP", "DSA",
]

ALL_SKILLS_INDEX = {}
_PATTERNS = []

for bucket, items in TAXONOMY.items():
    for skill in items:
        ALL_SKILLS_INDEX[skill.lower()] = (skill, bucket)
        esc = re.escape(skill.lower())
        # Strict boundaries: avoid matching 'C' inside 'CSS' or 'C++', 'Java' inside 'JavaScript', 'Git' inside 'digital'
        if skill == "C":
            pat = re.compile(r"(?<![a-z0-9_+#])c(?![a-z0-9_+#.])", re.IGNORECASE)
        else:
            pat = re.compile(rf"(?<![a-z0-9]){esc}(?![a-z0-9])", re.IGNORECASE)
        _PATTERNS.append((skill, bucket, pat))

for skill in EXTRA_TECHNICAL:
    if skill.lower() not in ALL_SKILLS_INDEX:
        bucket = "technical_concepts"
        ALL_SKILLS_INDEX[skill.lower()] = (skill, bucket)
        esc = re.escape(skill.lower())
        _PATTERNS.append((skill, bucket, re.compile(rf"(?<![a-z0-9]){esc}(?![a-z0-9])", re.IGNORECASE)))

_ALIAS_PATTERNS = [
    (re.compile(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", re.IGNORECASE), canonical)
    for alias, canonical in ALIASES.items()
]


def canonicalize_skill(raw):
    """Normalize casing of a skill string without merging distinct technologies."""
    clean = (raw or "").strip()
    if not clean:
        return ""
    low = clean.lower()
    if low in ALL_SKILLS_INDEX:
        return ALL_SKILLS_INDEX[low][0]
    if low in ALIASES:
        return ALIASES[low]
    return clean


def parse_skills_list(raw_skills):
    """Parse comma/newline/semicolon-separated skills into deduplicated list."""
    if not raw_skills:
        return []
    if isinstance(raw_skills, (list, tuple, set)):
        tokens = [str(s) for s in raw_skills]
    else:
        tokens = re.split(r"[,;\n•|]+", str(raw_skills))

    seen = set()
    out = []
    for tok in tokens:
        s = tok.strip()
        if not s:
            continue
        key = s.lower()
        if key not in seen:
            seen.add(key)
            out.append(s)
    return out


class SkillExtractionService:
    """Deterministic + optional AI skill extraction service."""

    @staticmethod
    def extract_structured(text, use_ai=False):
        """Return skills grouped into canonical taxonomy buckets."""
        result = {
            "programming_languages": [],
            "frameworks_libraries": [],
            "databases": [],
            "developer_tools": [],
            "soft_skills": [],
            "technical_concepts": [],
        }
        if not text:
            return result

        source = str(text)
        seen_per_bucket = {k: set() for k in result}

        for skill, bucket, pat in _PATTERNS:
            if pat.search(source):
                key = skill.lower()
                if key not in seen_per_bucket[bucket]:
                    seen_per_bucket[bucket].add(key)
                    result[bucket].append(skill)

        # Narrow unambiguous aliases
        for pat, canonical in _ALIAS_PATTERNS:
            if pat.search(source):
                info = ALL_SKILLS_INDEX.get(canonical.lower())
                bucket = info[1] if info else "technical_concepts"
                key = canonical.lower()
                if key not in seen_per_bucket[bucket]:
                    seen_per_bucket[bucket].add(key)
                    result[bucket].append(canonical)

        if use_ai and len(source) >= 40:
            ai_data, _ = generate_json(
                SKILL_EXTRACTION_SYSTEM,
                build_skill_extraction_prompt(source),
                validator=lambda d: isinstance(d, dict),
                endpoint="/api/skills/extract",
            )
            if ai_data:
                for bucket in ("programming_languages", "frameworks_libraries", "databases", "developer_tools", "soft_skills"):
                    for raw in ai_data.get(bucket, []) if isinstance(ai_data.get(bucket), list) else []:
                        # Only accept AI skills that actually appear in the source text (anti-hallucination!)
                        cand = canonicalize_skill(str(raw))
                        if cand and re.search(rf"(?<![a-z0-9]){re.escape(cand.lower())}(?![a-z0-9])", source, re.IGNORECASE):
                            if cand.lower() not in seen_per_bucket[bucket]:
                                seen_per_bucket[bucket].add(cand.lower())
                                result[bucket].append(cand)

        return result

    @staticmethod
    def extract_flat(text):
        """Return a flat deduplicated list of detected skills."""
        grouped = SkillExtractionService.extract_structured(text)
        seen = set()
        out = []
        for bucket in (
            "programming_languages",
            "frameworks_libraries",
            "databases",
            "developer_tools",
            "technical_concepts",
            "soft_skills",
        ):
            for s in grouped.get(bucket, []):
                if s.lower() not in seen:
                    seen.add(s.lower())
                    out.append(s)
        return out

    @staticmethod
    def categorize_for_display(skills):
        """Group any skill list into clean human-readable display categories."""
        grouped = {}
        for s in skills:
            clean = (s or "").strip()
            if not clean:
                continue
            info = ALL_SKILLS_INDEX.get(clean.lower())
            if info:
                canonical, bucket = info
                cat_label = DISPLAY_CATEGORIES.get(bucket, "Technical & Concepts")
            else:
                canonical = clean
                cat_label = "Other Skills"
            grouped.setdefault(cat_label, [])
            if canonical.lower() not in {x.lower() for x in grouped[cat_label]}:
                grouped[cat_label].append(canonical)
        return grouped
