# Rolecraft — Dynamic Resume Generator

A Flask-based AI-powered Dynamic Resume Generator & JD Optimization Platform.

## Key Features
- **Authentic Neubrutalist UI + Dark Mode:** Thick black borders, zero-blur offset shadows, flat high-contrast palette, `Syne` / `Space Grotesk` / `Inter` / `Space Mono` typography, and cyber-brutalism dark mode toggle.
- **Instant Live A4 Preview:** Zero-latency split-screen preview synced to your form entries, with the resume paper forced to light mode for print accuracy.
- **3 Export-Ready PDF Templates + 6 Accent Colors:**
  - `Neubrutalist` — Bold graphic header, pill tags, hard borders
  - `Executive ATS` — Single-column classic layout built for strict ATS scanners
  - `Modern Split` — Two-column accent sidebar + structured experience column
- **Real-Time Effectiveness Audit (0–100):** Scores contact completeness, summary length, experience detail, quantified metrics, action verbs, skills, education, and projects.
- **Target Job Description Keyword Match:** Paste any JD to see matched vs missing keywords live and add missing skills with one click.
- **Auto-Saved Draft & Sample Loader:** Drafts persist in `localStorage`, plus a 1-click Sample Resume to test immediately.
- **Smart Job Board Matching:** Categorized skill profile (120+ skills with word-boundary regex matching), best-fit role suggestions, optional Adzuna live API support (`ADZUNA_APP_ID`, `ADZUNA_APP_KEY`), and direct multi-board search links (LinkedIn, Indeed, Wellfound, Glassdoor).
- **Dual PDF Export:** Server-side A4 PDF via `pdfkit` / `wkhtmltopdf` plus built-in browser **Print / Save as PDF** fallback.

## Tech Stack
- **Backend:** Python, Flask, `pdfkit` (`wkhtmltopdf`), `spaCy` (optional lazy-load), `requests`, `beautifulsoup4`
- **Frontend:** Vanilla HTML5, CSS3 (neubrutalism.com design tokens), Vanilla JS (zero frameworks/build steps)

## How to Run
1. Install Python dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. *(Optional for live Adzuna job listings)* Set environment variables:
   ```powershell
   $env:ADZUNA_APP_ID="your_app_id"
   $env:ADZUNA_APP_KEY="your_api_key"
   ```
3. Run the app:
   ```bash
   python app.py
   ```
4. Open `http://127.0.0.1:5000` in your browser.
   ## License

Copyright © 2026 Rohith Talari.

Role.Craft is proprietary software. All rights reserved.

Unauthorized copying, modification, redistribution, or commercial
use is prohibited without prior written permission.

See the [LICENSE](LICENSE) file for details.
