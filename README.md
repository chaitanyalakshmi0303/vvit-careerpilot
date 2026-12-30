# VVIT CareerPilot

**AI-Powered Placement & Technical Interview Preparation Platform** built with Python, Streamlit, Google Gemini, Judge0 CE, Plotly, and SQLite.

## Live Demo

- **Live Website:** https://vvit-careerpilot-app.streamlit.app/
- **Status:** Deployed & Verified on Streamlit Community Cloud (HTTPS)
- **GitHub Repository:** https://github.com/chaitanyalakshmi0303/vvit-careerpilot

---

## Features

| Module | What It Does |
| --- | --- |
| **Readiness Dashboard** | Tracks DSA, Core CS, SQL, AI/ML stack, OA coding, interview practice, resume ATS score, and real DB-backed activity streaks with zero fabricated baseline numbers. |
| **AI Mock Interview** | Multi-turn conversational technical interviewer & career coach powered by Google Gemini (`google-genai` SDK + REST fallback) with model failover, Interview Mode (feedback + rubric + follow-ups), Coaching Mode, persistent memories, and saved sessions. |
| **Multilingual Voice Agent** | Browser-based Speech-to-Text (`SpeechRecognition`) and Text-to-Speech (`speechSynthesis`) across English and 12 Indic languages (Telugu, Hindi, Tamil, Kannada, Malayalam, Bengali, Marathi, Gujarati, Punjabi, Odia, Urdu, Assamese) with script detection, capability checks, explicit mic/TTS error notices, missing-voice warnings, and Copy Transcript fallback. |
| **Secure Coding Judge & SQL Lab** | Remote sandboxed execution via **Judge0 CE API** for **Python, Java, C++, and JavaScript** across 6 verified DSA problems (sample + hidden test suites, compilation/runtime/TLE diagnostics). Never executes arbitrary user code on the app server. Includes a 3-problem read-only in-memory SQLite SQL Sandbox. |
| **Timed OA Simulation** | Multi-section timed exam combining Coding, Core CS MCQs (OS, CN, DBMS, OOP), SQL tasks, and Role Technical MCQs (`SDE`, `AI/ML Engineer`, `Data Scientist`, `System Design`) with saved attempt history. |
| **Resume Auditor** | PDF text extraction (`pypdf`), role-specific keyword & section coverage audit, plus AI resume critique via Gemini. |
| **DSA Prep Tracker** | SQLite-persisted topic mastery tracker paired with curated pattern-based curricula. |
| **Company Intelligence** | Curated reference directory of **128 companies** with official careers portals, multi-filter search, comparison matrix (up to 4 side-by-side), persistent watchlist, and on-demand **AI Interview Prep Briefs**. Unverified live job counts and salary claims are intentionally excluded. |
| **Authentication & Profiles** | Email/password auth (`PBKDF2-HMAC-SHA256`, 200k iterations), optional **GitHub OAuth 2.0** with HMAC-signed CSRF state verification, anonymous Guest Workspace mode, and editable candidate profiles persisted in SQLite. |

---

## Architecture

```mermaid
flowchart LR
    U["Candidate Browser (Desktop / Mobile)"] --> S["Streamlit UI (app.py)"]
    S --> A["auth_manager.py (PBKDF2 + OAuth CSRF + SQLite)"]
    S --> I["interview_engine.py (Memory + Mock Flow)"]
    I --> G["ai_service.py (Gemini SDK + REST Failover)"]
    G --> GEM["Google Gemini API"]
    S --> V["voice_agent_component.py (Web Speech STT/TTS)"]
    S --> AE["assessment_engine.py (Problem Banks + Read-Only SQL)"]
    AE --> OJ["online_judge_engine.py (Judge0 CE Client)"]
    OJ --> J0["Judge0 CE Sandbox API"]
    S --> C["company_db.py (128 Curated Profiles)"]
    S --> R["readiness_engine.py (Real Metrics + Streak)"]
    A --> DB[("SQLite (users.db)")]
    I --> DB
    AE --> DB
```

---

## Technology Stack

- **Frontend / App Framework:** Streamlit (`>=1.38.0`), custom responsive CSS (`Plus Jakarta Sans`)
- **AI / LLM:** Google Gemini via `google-genai` SDK + REST fallback (`gemini-3.6-flash` → `gemini-3.5-flash` → `gemini-3.5-flash-lite` → `gemini-4-hydrogen`)
- **Secure Code Execution:** Judge0 CE REST API (`https://ce.judge0.com`, RapidAPI, or self-hosted)
- **Data Visualization:** Plotly
- **Document Parsing:** `pypdf`
- **Database:** SQLite with WAL mode (configurable via `CAREERPILOT_DB_PATH`)
- **Authentication:** `PBKDF2-HMAC-SHA256` local auth + GitHub OAuth 2.0 with HMAC-signed state tokens
- **Voice:** Browser Web Speech API (`SpeechRecognition` & `speechSynthesis`)

---

## Local Development

### 1. Clone & install dependencies

```bash
git clone https://github.com/chaitanyalakshmi0303/vvit-careerpilot.git
cd vvit-careerpilot
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS / Linux:
source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Configure environment variables

Copy `.env.example` to `.env` (never commit `.env` or `.streamlit/secrets.toml`):

```bash
cp .env.example .env
```

| Variable | Required | Purpose |
| --- | --- | --- |
| `GEMINI_API_KEY` | For AI features | Google AI Studio key enabling Mock Interviews, Resume Critique, and Company Prep Briefs. |
| `GEMINI_TEXT_MODEL` | Optional | Primary Gemini model (default: `gemini-3.6-flash`). |
| `JUDGE0_API_URL` | Optional | Judge0 CE base URL (default: `https://ce.judge0.com`). |
| `JUDGE0_API_KEY` | Recommended for prod | RapidAPI key when using `https://judge0-ce.p.rapidapi.com`. |
| `JUDGE0_API_HOST` | Optional | RapidAPI host (default: `judge0-ce.p.rapidapi.com`). |
| `JUDGE0_AUTH_TOKEN` | Optional | Auth token for a self-hosted Judge0 CE instance. |
| `GITHUB_CLIENT_ID` | Optional | Enables **Continue with GitHub** OAuth sign-in. |
| `GITHUB_CLIENT_SECRET` | Optional | GitHub OAuth client secret. |
| `APP_BASE_URL` | Optional | Public callback URL for OAuth (default: `http://localhost:8501`). |
| `OAUTH_STATE_SECRET` | Optional | HMAC signing secret for OAuth CSRF state tokens. |
| `CAREERPILOT_DB_PATH` | Optional | Custom SQLite path (recommended when mounting a persistent disk). |

### 3. Run the application

```bash
streamlit run app.py
```

Open `http://localhost:8501`.

### 4. Run automated tests

```bash
python -m unittest discover -s tests -v
```

---

## Deployment

### Option A: Streamlit Community Cloud (Recommended Free Hosting)

1. Push changes to `main` on GitHub.
2. Open [share.streamlit.io](https://share.streamlit.io) → **New app**.
3. Select repository `chaitanyalakshmi0303/vvit-careerpilot`, branch `main`, main file `app.py`.
4. Under **Settings → Secrets**, paste the contents of `.streamlit/secrets.toml.example` with your real keys.
5. Deploy! HTTPS is enabled automatically (required for browser microphone access).

### Option B: Render (via `render.yaml`)

1. Connect `chaitanyalakshmi0303/vvit-careerpilot` on [render.com](https://render.com) as a **Blueprint** or **Web Service**.
2. `render.yaml` configures build, start command, `/_stcore/health` check, and environment variables.
3. Add secret keys (`GEMINI_API_KEY`, optional `JUDGE0_API_KEY`, optional GitHub OAuth keys) in the Render dashboard.

### Option C: Docker

```bash
docker build -t vvit-careerpilot .
docker run -p 8501:8501 --env-file .env vvit-careerpilot
```

### Live Deployment

- **Platform:** Streamlit Community Cloud
- **Live URL:** https://vvit-careerpilot-app.streamlit.app/
- **Status:** Live & verified over HTTPS (all 8 views, guest entry, SQL Sandbox `3/3`, Company Intelligence `128` profiles, and Judge0 CE / Gemini AI integrations active)

---

## License

MIT License — see [LICENSE](LICENSE).
