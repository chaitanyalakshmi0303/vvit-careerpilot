import os
import re
import time
import uuid
import html as html_lib
import textwrap
from typing import Dict, Any, List

import pypdf
import plotly.graph_objects as go
import streamlit as st

from ai_service import check_ai_health, AIServiceError
from auth_manager import (
    get_user_by_email,
    create_user,
    update_user_profile,
    verify_password,
    save_user_state,
    load_user_state,
    generate_oauth_state,
    get_github_auth_url,
    handle_oauth_callback,
)
from company_db import (
    COMPANY_DATABASE,
    DSA_TOPIC_CURRICULUM,
    get_all_company_names,
    get_company_data,
    get_database_stats,
    get_data_freshness_badge,
    filter_companies_by_intent,
    get_company_comparison_view_model,
)
from language_config import (
    get_language_names,
    detect_script_language,
    get_welcome_greeting,
)
from interview_engine import (
    generate_conversational_response,
    generate_company_prep_brief,
    get_user_memories,
    add_user_memory,
    delete_user_memory,
    clear_all_memories,
    save_conversation_session,
    get_user_conversation_sessions,
    get_user_interview_turn_count,
)
from voice_agent_component import render_voice_agent_console
from online_judge_engine import (
    TIME_LIMIT_SEC,
    check_judge_health,
    compute_source_hash,
)
from assessment_engine import (
    DSA_QUESTION_REGISTRY,
    CS_MCQ_BANK,
    SQL_QUESTION_BANK,
    ROLE_TECHNICAL_BANK,
    generate_multi_section_blueprint,
    select_smart_question,
    record_problem_status,
    record_oa_attempt,
    get_solved_problem_ids,
    select_cs_questions,
    execute_code_tests,
    execute_sql_query,
    get_supported_languages,
)
from readiness_engine import (
    parse_pct,
    calculate_dsa_readiness,
    calculate_core_cs_readiness,
    calculate_aiml_readiness,
    calculate_overall_readiness,
    calculate_user_streak,
    generate_dynamic_action_plan,
)

# =============================================================================
# PAGE CONFIGURATION
# =============================================================================

st.set_page_config(
    page_title="VVIT CareerPilot | AI Career Preparation Platform",
    page_icon="💼",
    layout="wide",
    initial_sidebar_state="expanded",
)

PAGES = [
    "📊 Readiness Dashboard",
    "🎙️ AI Mock Interview",
    "💻 Coding Judge & SQL Lab",
    "📝 Timed OA Simulation",
    "📄 Resume Auditor",
    "🧠 DSA Prep Tracker",
    "🏢 Company Intelligence",
    "👤 Profile & Settings",
]

ROLE_OPTIONS = ["SDE", "AI/ML Engineer", "Data Scientist", "System Engineer"]
SENSITIVE_FIELDS = {"password_hash", "salt"}

EMPTY_DSA_TRACKER: Dict[str, Dict[str, Any]] = {
    "Arrays & Hashing": {"status": "Not Started", "solved": 0, "accuracy": "0%", "weak": "Prefix Sum & Hash Maps"},
    "Two Pointers & Sliding Window": {"status": "Not Started", "solved": 0, "accuracy": "0%", "weak": "Dynamic Window"},
    "Binary Search": {"status": "Not Started", "solved": 0, "accuracy": "0%", "weak": "Binary Search on Answer"},
    "Trees & Binary Search Trees": {"status": "Not Started", "solved": 0, "accuracy": "0%", "weak": "DFS & LCA"},
    "Graphs": {"status": "Not Started", "solved": 0, "accuracy": "0%", "weak": "BFS / Topological Sort"},
    "Dynamic Programming": {"status": "Not Started", "solved": 0, "accuracy": "0%", "weak": "1D / 2D State Transitions"},
}

TRACK_KEYWORDS = {
    "SDE": [
        "data structures", "algorithms", "java", "python", "c++", "sql", "git",
        "api", "oop", "operating system", "dbms", "system design", "docker", "aws",
        "spring", "react",
    ],
    "AI/ML Engineer": [
        "machine learning", "deep learning", "pytorch", "tensorflow", "scikit-learn",
        "nlp", "llm", "pandas", "numpy", "python", "mlops", "docker", "sql", "transformers",
    ],
    "Data Scientist": [
        "statistics", "python", "pandas", "numpy", "sql", "machine learning",
        "visualization", "tableau", "power bi", "regression", "hypothesis", "scikit-learn",
    ],
    "System Engineer": [
        "linux", "networking", "shell", "bash", "sql", "java", "python", "cloud",
        "monitoring", "troubleshooting", "git", "ci/cd", "docker",
    ],
}

SECTION_HINTS = {
    "Education": ["education", "b.tech", "b.e", "bachelor", "university", "college"],
    "Projects": ["project"],
    "Experience": ["experience", "internship", "intern "],
    "Skills": ["skills", "technologies", "tech stack"],
}


def esc(value: Any) -> str:
    return html_lib.escape("" if value is None else str(value))


def safe_profile(record: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in (record or {}).items() if k not in SENSITIVE_FIELDS}


def clone_empty_tracker() -> Dict[str, Dict[str, Any]]:
    return {k: dict(v) for k, v in EMPTY_DSA_TRACKER.items()}


def load_user_workspace(email: str) -> None:
    """Hydrates persisted per-user state from SQLite on sign-in."""
    saved_tracker = load_user_state(email, "dsa_tracker")
    st.session_state.dsa_tracker = (
        saved_tracker if isinstance(saved_tracker, dict) and saved_tracker else clone_empty_tracker()
    )
    saved_watchlist = load_user_state(email, "company_watchlist")
    st.session_state.company_watchlist = saved_watchlist if isinstance(saved_watchlist, list) else []
    saved_oa = load_user_state(email, "last_oa_scores")
    st.session_state.last_oa_scores = saved_oa if isinstance(saved_oa, dict) else None
    saved_audit = load_user_state(email, "audit_result")
    st.session_state.audit_result = saved_audit if isinstance(saved_audit, dict) else None
    saved_comp = load_user_state(email, "selected_company")
    st.session_state.selected_company = saved_comp if saved_comp in COMPANY_DATABASE else None
    st.session_state.workspace_loaded_for = email


def persist_state(key: str, value: Any) -> None:
    email = (st.session_state.get("user_profile") or {}).get("email", "")
    provider = (st.session_state.get("user_profile") or {}).get("auth_provider", "")
    if email and provider != "guest":
        save_user_state(email, key, value)


def get_active_target() -> tuple[str, str]:
    user = st.session_state.get("user_profile") or {}
    company_keys = get_all_company_names()
    company = (
        st.session_state.get("selected_company")
        or (user.get("target_company") if user.get("target_company") in COMPANY_DATABASE else None)
        or ("Amazon" if "Amazon" in COMPANY_DATABASE else (company_keys[0] if company_keys else "Amazon"))
    )
    role = user.get("target_role") or "SDE"
    return company, role


# =============================================================================
# MODERN SAAS DESIGN SYSTEM (RESPONSIVE CSS)
# =============================================================================

st.markdown("""
<style>
  @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');

  header[data-testid="stHeader"] {
    background: transparent !important;
    height: 2.5rem !important;
  }
  footer { visibility: hidden !important; }

  html, body, [class*="css"] {
    font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif;
  }

  .stApp {
    background: radial-gradient(circle at 12% 8%, #0F172A 0%, #030712 58%, #020617 100%);
    color: #F8FAFC;
  }

  section[data-testid="stSidebar"] {
    background: rgba(9, 14, 28, 0.96) !important;
    border-right: 1px solid rgba(255, 255, 255, 0.08);
  }

  .block-container {
    max-width: 1400px !important;
    padding: 0.75rem 1.75rem 3.5rem 1.75rem !important;
  }

  .hero-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 1rem;
    flex-wrap: wrap;
    background: rgba(15, 23, 42, 0.78);
    border: 1px solid rgba(255, 255, 255, 0.09);
    border-radius: 14px;
    padding: 0.9rem 1.35rem;
    margin-bottom: 1.15rem;
    backdrop-filter: blur(14px);
    box-shadow: 0 8px 28px rgba(0, 0, 0, 0.32);
  }
  .brand-title {
    font-size: 1.25rem;
    font-weight: 800;
    letter-spacing: -0.02em;
    background: linear-gradient(135deg, #38BDF8 0%, #818CF8 55%, #C084FC 100%);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
  }
  .brand-sub {
    color: #94A3B8;
    font-size: 0.8rem;
    font-weight: 500;
    margin-top: 2px;
  }
  .user-pill {
    display: inline-flex;
    align-items: center;
    gap: 0.55rem;
    background: rgba(30, 41, 59, 0.78);
    border: 1px solid rgba(255, 255, 255, 0.12);
    padding: 0.4rem 0.9rem;
    border-radius: 999px;
    font-size: 0.82rem;
    color: #E2E8F0;
  }

  .glass-card {
    background: rgba(15, 23, 42, 0.68);
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 12px;
    padding: 1.15rem 1.25rem;
    backdrop-filter: blur(8px);
    margin-bottom: 0.9rem;
  }

  .kpi-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(132px, 1fr));
    gap: 10px;
    margin-bottom: 1rem;
  }
  .kpi-card {
    background: rgba(15, 23, 42, 0.72);
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 12px;
    padding: 0.85rem 0.65rem;
    text-align: center;
  }
  .kpi-label { font-size: 0.68rem; color: #94A3B8; font-weight: 700; letter-spacing: 0.04em; text-transform: uppercase; }
  .kpi-value { font-size: 1.4rem; font-weight: 800; margin: 0.25rem 0 0.15rem 0; }
  .kpi-sub { font-size: 0.7rem; color: #CBD5E1; }

  .task-box {
    background: rgba(30, 41, 59, 0.5);
    border-left: 3px solid #38BDF8;
    padding: 0.7rem 0.95rem;
    margin-bottom: 0.55rem;
    border-radius: 0 10px 10px 0;
    font-size: 0.88rem;
  }

  .case-pass {
    background: rgba(16, 185, 129, 0.1);
    border-left: 3px solid #34D399;
    padding: 0.5rem 0.85rem;
    border-radius: 6px;
    margin-bottom: 0.45rem;
    font-size: 0.83rem;
  }
  .case-fail {
    background: rgba(239, 68, 68, 0.1);
    border-left: 3px solid #EF4444;
    padding: 0.5rem 0.85rem;
    border-radius: 6px;
    margin-bottom: 0.45rem;
    font-size: 0.83rem;
  }

  .btn-github {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 0.6rem;
    width: 100%;
    padding: 0.68rem 1.1rem;
    margin-bottom: 0.75rem;
    border-radius: 8px;
    font-size: 0.92rem;
    font-weight: 600;
    text-decoration: none;
    border: 1px solid rgba(255, 255, 255, 0.18);
    background: #24292e;
    color: #FFFFFF !important;
    transition: border-color 0.15s, background 0.15s;
  }
  .btn-github:hover { background: #2f363d; border-color: #58a6ff; }

  .status-chip {
    display: inline-block;
    font-size: 0.72rem;
    font-weight: 600;
    padding: 2px 8px;
    border-radius: 999px;
    border: 1px solid rgba(255,255,255,0.12);
    background: rgba(30, 41, 59, 0.7);
    color: #CBD5E1;
  }
  .chip-ok { color: #6EE7B7; border-color: rgba(16,185,129,0.4); background: rgba(16,185,129,0.12); }
  .chip-warn { color: #FCD34D; border-color: rgba(245,158,11,0.4); background: rgba(245,158,11,0.12); }
  .chip-err { color: #FCA5A5; border-color: rgba(239,68,68,0.4); background: rgba(239,68,68,0.12); }

  /* Focus ring accessibility */
  button:focus-visible, input:focus-visible, textarea:focus-visible, select:focus-visible {
    outline: 2px solid #38BDF8 !important;
    outline-offset: 1px !important;
  }

  @media (max-width: 900px) {
    .block-container { padding: 0.6rem 0.9rem 3rem 0.9rem !important; }
    .hero-header { padding: 0.75rem 1rem; }
  }
  @media (max-width: 600px) {
    .brand-title { font-size: 1.08rem; }
    .kpi-grid { grid-template-columns: repeat(2, 1fr); }
    .glass-card { padding: 0.9rem; }
  }
</style>
""", unsafe_allow_html=True)


# =============================================================================
# SESSION STATE INITIALIZATION (NO HARDCODED PERSONAL AUTO-LOGIN)
# =============================================================================

def init_session_state(force_reset: bool = False) -> None:
    defaults: Dict[str, Any] = {
        "authenticated": False,
        "user_profile": None,
        "auth_mode": "signin",
        "pending_email": "",
        "active_page": PAGES[0],
        "audit_result": None,
        "oa_engine_state": None,
        "last_oa_scores": None,
        "selected_company": None,
        "selected_interaction_language": "English",
        "interview_mode": "interview",
        "company_watchlist": [],
        "dsa_tracker": clone_empty_tracker(),
        "workspace_loaded_for": None,
        "company_brief_cache": {},
        "dir_page": 0,
        "last_dir_filter_sig": "",
    }
    for k, v in defaults.items():
        if force_reset or k not in st.session_state:
            st.session_state[k] = v


init_session_state()

# =============================================================================
# GITHUB OAUTH CALLBACK LISTENER (WITH CSRF STATE VERIFICATION)
# =============================================================================

if "error" in st.query_params:
    err_type = st.query_params.get("error", "oauth_error")
    err_desc = st.query_params.get("error_description", "GitHub authorization was canceled or denied.")
    st.query_params.pop("error", None)
    st.query_params.pop("error_description", None)
    st.query_params.pop("state", None)
    st.error(f"Authentication Error ({err_type}): {err_desc}")

elif "code" in st.query_params and "state" in st.query_params:
    oauth_code = str(st.query_params.get("code", ""))
    oauth_state = str(st.query_params.get("state", ""))
    expected_state = st.session_state.pop("pending_oauth_state", None)
    with st.spinner("Completing secure GitHub sign-in..."):
        user_cb, err = handle_oauth_callback(oauth_code, oauth_state, expected_state=expected_state)
    st.query_params.pop("code", None)
    st.query_params.pop("state", None)
    if user_cb:
        st.session_state.authenticated = True
        st.session_state.user_profile = safe_profile(user_cb)
        load_user_workspace(user_cb["email"])
        st.toast(f"Welcome to VVIT CareerPilot, {user_cb.get('name', 'Candidate')}!", icon="👋")
        st.rerun()
    else:
        st.error(f"GitHub Authentication Failed: {err}")


# =============================================================================
# SHARED HELPERS FOR INTERVIEW, RESUME & JUDGE
# =============================================================================

def fresh_chat(language: str | None = None) -> None:
    user = st.session_state.get("user_profile") or {}
    comp, role = get_active_target()
    lang = language or st.session_state.get("selected_interaction_language", "English")
    greeting = get_welcome_greeting(lang, user.get("name", "Candidate"), comp, role)
    st.session_state.chat_messages = [{"role": "assistant", "content": greeting}]
    st.session_state.active_session_id = f"session_{uuid.uuid4().hex}"
    st.session_state.session_title = None
    st.session_state.agent_dialogue_state = {"mode": st.session_state.get("interview_mode", "interview"), "round": 0}


def build_agent_profile() -> Dict[str, Any]:
    user = st.session_state.get("user_profile") or {}
    comp, role = get_active_target()
    parts = []
    tracker = st.session_state.get("dsa_tracker") or {}
    active_topics = [
        (t, d) for t, d in tracker.items()
        if int(d.get("solved", 0) or 0) > 0 or d.get("status") != "Not Started"
    ]
    if active_topics:
        weakest = sorted(active_topics, key=lambda kv: parse_pct(kv[1].get("accuracy", 0)))[:2]
        parts.append(
            "Weakest DSA topics: "
            + "; ".join(f"{t} ({d.get('accuracy', '0%')}, focus: {d.get('weak', 'General')})" for t, d in weakest)
        )
    audit = st.session_state.get("audit_result")
    if audit:
        parts.append(
            f"Resume ATS score {audit['ats']}/100 for {audit['company']} ({audit['role']}); "
            f"missing: {', '.join(audit.get('missing', [])[:5])}"
        )
    oa_scores = st.session_state.get("last_oa_scores")
    if oa_scores:
        parts.append(
            f"Last OA: Coding {oa_scores.get('coding', 0)}%, Core CS {oa_scores.get('cs', 0)}%, "
            f"SQL {oa_scores.get('sql', 0)}%, Role Tech {oa_scores.get('role', 0)}%"
        )
    return {
        **user,
        "target_company": comp,
        "target_role": role,
        "progress_summary": " | ".join(parts),
    }


def run_agent_turn(prompt: str, lang: str = "English") -> None:
    clean_prompt = (prompt or "").strip()
    if not clean_prompt:
        return
    user = st.session_state.get("user_profile") or {}
    user_email = user.get("email", "")
    actual_lang = detect_script_language(clean_prompt) if lang == "Auto Detect" else lang

    st.session_state.chat_messages.append({"role": "user", "content": clean_prompt})
    try:
        with st.spinner("AI interviewer is generating a response..."):
            reply, meta = generate_conversational_response(
                user_message=clean_prompt,
                user_profile=build_agent_profile(),
                conversation_history=st.session_state.chat_messages,
                agent_state={"mode": st.session_state.get("interview_mode", "interview")},
                language=actual_lang,
                return_meta=True,
            )
    except AIServiceError as exc:
        st.session_state.chat_messages.pop()
        st.session_state.agent_error = f"**AI Error ({exc.code}):** {exc.message}"
        return
    except Exception as exc:
        st.session_state.chat_messages.pop()
        st.session_state.agent_error = f"**Unexpected Error:** {exc}"
        return

    st.session_state.chat_messages.append({
        "role": "assistant",
        "content": reply,
        "meta": meta,
    })
    if not st.session_state.get("session_title"):
        st.session_state.session_title = clean_prompt[:40]
    if user_email and user.get("auth_provider") != "guest":
        try:
            save_conversation_session(
                session_id=st.session_state.active_session_id,
                user_email=user_email,
                title=st.session_state.session_title,
                messages=st.session_state.chat_messages,
            )
        except Exception as exc:
            st.toast(f"Session save failed: {exc}", icon="⚠️")


def extract_resume_text(uploaded) -> str:
    try:
        reader = pypdf.PdfReader(uploaded)
        if reader.is_encrypted:
            reader.decrypt("")
        return "\n".join((page.extract_text() or "") for page in reader.pages).strip()
    except Exception:
        return ""


def score_resume(text: str, track: str):
    low = text.lower()
    keywords = TRACK_KEYWORDS.get(track, TRACK_KEYWORDS["SDE"])
    found = [k for k in keywords if k in low]
    missing = [k for k in keywords if k not in low]
    sections = {name: any(h in low for h in hints) for name, hints in SECTION_HINTS.items()}
    sections["Contact"] = bool(re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text))
    kw_cov = len(found) / len(keywords) if keywords else 0
    sec_cov = sum(sections.values()) / len(sections) if sections else 0
    return int(round((0.6 * kw_cov + 0.4 * sec_cov) * 100)), found, missing, sections


def render_judge_diagnostics(res: Dict[str, Any], is_stale: bool = False) -> None:
    if is_stale:
        st.warning("Code modified since the last run. Click **Run Sample Tests** or **Submit All Tests** to re-evaluate.")

    status = res.get("status", "Error")
    passed_cnt = res.get("passed_count", 0)
    total_cnt = res.get("total_count", 0)
    rt = res.get("runtime_ms", 0)

    if status == "No Code Submitted":
        st.error(f"**No Code Submitted:** {res.get('error')}")
    elif res.get("passed"):
        st.success(f"**Accepted** — Passed {passed_cnt}/{total_cnt} test cases • Runtime: `{rt} ms`")
    elif status == "Compilation Error":
        st.error("**Compilation Error** — Fix the build error below and retry.")
    elif status == "Runtime Error":
        st.error(f"**Runtime Error** ({passed_cnt}/{total_cnt} passed)")
    elif status == "Time Limit Exceeded":
        st.error(f"**Time Limit Exceeded** — Exceeded `{TIME_LIMIT_SEC}s` limit.")
    elif status == "Judge Unavailable":
        st.warning(f"**Remote Judge Unavailable:** {res.get('error')}")
    elif status in ("Judge Error", "Unsupported Language"):
        st.warning(f"**Judge Notice ({status}):** {res.get('error')}")
    else:
        st.error(f"**Wrong Answer** ({passed_cnt}/{total_cnt} passed)")

    if res.get("error") and status not in ("No Code Submitted", "Judge Unavailable", "Judge Error", "Unsupported Language"):
        st.code(str(res["error"]), language="text")

    for cr in res.get("case_results", []):
        if cr.get("is_hidden"):
            continue
        c_idx = cr.get("case_idx", 1)
        if cr.get("passed"):
            st.markdown(
                f'<div class="case-pass"><b style="color:#34D399;">✓ Sample {c_idx} Passed</b> &nbsp;|&nbsp; '
                f'Input: <code>{esc(cr.get("input"))}</code> &nbsp;|&nbsp; '
                f'Expected: <code>{esc(cr.get("expected"))}</code> &nbsp;|&nbsp; '
                f'Got: <code>{esc(cr.get("actual"))}</code></div>',
                unsafe_allow_html=True,
            )
        else:
            err_txt = f"<br><span style='color:#FCA5A5;'>{esc(cr.get('error'))}</span>" if cr.get("error") else ""
            actual_val = "None / Error" if cr.get("actual") is None else str(cr.get("actual"))
            st.markdown(
                f'<div class="case-fail"><b style="color:#EF4444;">✗ Sample {c_idx} Failed</b><br>'
                f'Input: <code>{esc(cr.get("input"))}</code> &nbsp;|&nbsp; '
                f'Expected: <code>{esc(cr.get("expected"))}</code> &nbsp;|&nbsp; '
                f'Got: <code style="color:#F87171;">{esc(actual_val)}</code>{err_txt}</div>',
                unsafe_allow_html=True,
            )

    hidden_cases = [cr for cr in res.get("case_results", []) if cr.get("is_hidden")]
    if hidden_cases:
        h_pass = sum(1 for cr in hidden_cases if cr.get("passed"))
        st.caption(f"Hidden test cases: **{h_pass}/{len(hidden_cases)}** passed.")


# =============================================================================
# AUTHENTICATION GATEWAY
# =============================================================================

if not st.session_state.authenticated:
    _, c_auth, _ = st.columns([1, 1.5 if st.session_state.auth_mode == "register" else 1.25, 1])
    with c_auth:
        st.markdown("""
        <div style="text-align:center; margin: 1.5rem 0 1.2rem 0;">
          <div style="font-size:2.6rem; margin-bottom:0.3rem;">💼</div>
          <h1 style="margin:0; font-weight:800; font-size:2rem; background:linear-gradient(135deg,#38BDF8,#818CF8,#C084FC); -webkit-background-clip:text; -webkit-text-fill-color:transparent;">VVIT CareerPilot</h1>
          <p style="color:#94A3B8; font-size:0.94rem; margin-top:0.3rem;">
            AI Mock Interviews • Multilingual Voice Coach • Secure Coding Judge • Company Intelligence
          </p>
        </div>
        """, unsafe_allow_html=True)

        with st.container():
            if st.button("🚀 Explore as Guest Candidate", type="primary", use_container_width=True):
                guest_id = uuid.uuid4().hex[:8]
                st.session_state.authenticated = True
                st.session_state.user_profile = {
                    "name": "Guest Candidate",
                    "email": f"guest-{guest_id}@local.session",
                    "college": "",
                    "branch": "Computer Science & Engineering",
                    "grad_year": "2026",
                    "target_role": "SDE",
                    "target_company": "Amazon",
                    "primary_stack": "Python, SQL, Data Structures, OOP, DBMS",
                    "auth_provider": "guest",
                }
                st.session_state.dsa_tracker = clone_empty_tracker()
                st.session_state.company_watchlist = []
                st.session_state.last_oa_scores = None
                st.session_state.audit_result = None
                st.rerun()

            st.caption("Guest mode uses session-only storage. Create an account to persist progress in SQLite.")

            st.markdown("<div style='text-align:center;color:#64748B;margin:0.8rem 0;font-size:0.8rem;'>──────── OR SIGN IN ────────</div>", unsafe_allow_html=True)

            if "pending_oauth_state" not in st.session_state:
                st.session_state.pending_oauth_state = generate_oauth_state()
            github_url = get_github_auth_url(state=st.session_state.pending_oauth_state)
            github_svg = (
                '<svg height="18" width="18" viewBox="0 0 16 16" fill="#FFFFFF">'
                '<path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 '
                '0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15'
                '-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51'
                '-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 '
                '0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 '
                '2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95'
                '.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 '
                '8c0-4.42-3.58-8-8-8z"></path></svg>'
            )
            if github_url:
                st.markdown(f'<a href="{esc(github_url)}" target="_self" class="btn-github">{github_svg} Continue with GitHub</a>', unsafe_allow_html=True)

            if st.session_state.auth_mode == "signin":
                email_input = st.text_input("Email Address", placeholder="you@college.edu")
                if st.button("Continue with Email", use_container_width=True):
                    clean = email_input.strip().lower()
                    if not clean or "@" not in clean or "." not in clean.split("@")[-1]:
                        st.error("Please enter a valid email address.")
                    else:
                        existing = get_user_by_email(clean)
                        st.session_state.pending_email = clean
                        st.session_state.auth_mode = "password" if existing else "register"
                        st.rerun()

                c1, c2 = st.columns([1.4, 1])
                with c1:
                    st.caption("New to VVIT CareerPilot?")
                with c2:
                    if st.button("Create Account", use_container_width=True):
                        st.session_state.auth_mode = "register"
                        st.rerun()

            elif st.session_state.auth_mode == "password":
                st.markdown(f"Sign in as **`{st.session_state.pending_email}`**")
                with st.form("login_pw_form"):
                    pw_input = st.text_input("Password", type="password")
                    submitted = st.form_submit_button("Sign In", type="primary", use_container_width=True)
                    if submitted:
                        record = get_user_by_email(st.session_state.pending_email)
                        if not record:
                            st.error("Account not found. Please register.")
                        elif record.get("password_hash") and verify_password(pw_input, record["password_hash"], record["salt"]):
                            st.session_state.authenticated = True
                            st.session_state.user_profile = safe_profile(record)
                            load_user_workspace(record["email"])
                            st.rerun()
                        elif not record.get("password_hash"):
                            st.info("This account uses GitHub OAuth. Please sign in with GitHub.")
                        else:
                            st.error("Incorrect password.")
                if st.button("← Back", use_container_width=True):
                    st.session_state.auth_mode = "signin"
                    st.rerun()

            elif st.session_state.auth_mode == "register":
                st.markdown("#### Create Candidate Account")
                with st.form("register_form"):
                    r_name = st.text_input("Full Name", placeholder="Your full name")
                    r_email = st.text_input("Email", value=st.session_state.pending_email, placeholder="you@college.edu")
                    r_college = st.text_input("College / University", placeholder="e.g. VVIT")
                    rc1, rc2 = st.columns(2)
                    with rc1:
                        r_branch = st.text_input("Branch / Major", value="Computer Science & Engineering")
                    with rc2:
                        r_grad = st.selectbox("Graduation Year", ["2025", "2026", "2027", "2028", "2029"], index=1)
                    r_role = st.selectbox("Target Role", ROLE_OPTIONS)
                    r_stack = st.text_input("Skills / Tech Stack", value="Python, SQL, Data Structures, OOP")
                    r_pw = st.text_input("Password (min 8 characters)", type="password")

                    if st.form_submit_button("Create Account", type="primary", use_container_width=True):
                        em = r_email.strip().lower()
                        if not r_name.strip() or "@" not in em or "." not in em.split("@")[-1]:
                            st.error("Enter a valid name and email address.")
                        elif len(r_pw) < 8:
                            st.error("Password must be at least 8 characters long.")
                        else:
                            created = create_user(
                                email=em,
                                name=r_name.strip(),
                                password=r_pw,
                                college=r_college.strip(),
                                branch=r_branch.strip(),
                                grad_year=r_grad,
                                target_role=r_role,
                                primary_stack=r_stack.strip(),
                                auth_provider="email",
                            )
                            if created:
                                st.session_state.authenticated = True
                                st.session_state.user_profile = safe_profile(created)
                                load_user_workspace(created["email"])
                                st.rerun()
                            else:
                                st.error("An account with this email already exists.")
                if st.button("← Back to Sign In", use_container_width=True):
                    st.session_state.auth_mode = "signin"
                    st.rerun()

    st.stop()


# =============================================================================
# AUTHENTICATED CONTEXT & HEALTH CHECKS
# =============================================================================

user = st.session_state.user_profile or {}
user_email = user.get("email") or ""
is_guest = (user.get("auth_provider") == "guest")
company_keys = get_all_company_names()
target_company, target_role_track = get_active_target()

if not is_guest and st.session_state.get("workspace_loaded_for") != user_email:
    load_user_workspace(user_email)

if "chat_messages" not in st.session_state:
    fresh_chat()

# Lazy health checks (cached in session state; refreshable in sidebar)
if "ai_health" not in st.session_state:
    st.session_state.ai_health = check_ai_health()
if "judge_health" not in st.session_state:
    st.session_state.judge_health = check_judge_health()

# Handle voice URL param safely (pop only voice_input, keep everything else)
if "voice_input" in st.query_params:
    voice_prompt = str(st.query_params.pop("voice_input", "") or "").strip()
    if voice_prompt:
        st.session_state.active_page = "🎙️ AI Mock Interview"
        run_agent_turn(voice_prompt[:2000], lang=st.session_state.selected_interaction_language)
        st.rerun()


# =============================================================================
# SIDEBAR NAVIGATION & LIVE SYSTEM STATUS
# =============================================================================

with st.sidebar:
    st.markdown("""
    <div style="margin-bottom:0.6rem;">
      <div class="brand-title" style="font-size:1.25rem;">💼 VVIT CareerPilot</div>
      <div class="brand-sub">AI Career Preparation OS</div>
    </div>
    """, unsafe_allow_html=True)

    cur_idx = PAGES.index(st.session_state.active_page) if st.session_state.active_page in PAGES else 0
    selected_page = st.radio("Workspace", PAGES, index=cur_idx, label_visibility="collapsed")
    if selected_page != st.session_state.active_page:
        st.session_state.active_page = selected_page
        st.rerun()

    st.markdown("---")
    st.markdown("##### System Integrations")

    ai_h = st.session_state.ai_health or {}
    ai_ok = ai_h.get("status") == "READY"
    ai_chip_cls = "chip-ok" if ai_ok else ("chip-warn" if ai_h.get("status") == "MISSING_API_KEY" else "chip-err")
    st.markdown(
        f'<span class="status-chip {ai_chip_cls}">Gemini AI: {esc(ai_h.get("status", "UNKNOWN"))}</span>',
        unsafe_allow_html=True,
    )

    jg_h = st.session_state.judge_health or {}
    jg_ok = jg_h.get("status") == "READY"
    jg_chip_cls = "chip-ok" if jg_ok else "chip-warn"
    st.markdown(
        f'<span class="status-chip {jg_chip_cls}">Judge0 CE: {esc(jg_h.get("status", "UNKNOWN"))}</span>',
        unsafe_allow_html=True,
    )

    if st.button("↻ Refresh Status", use_container_width=True):
        st.session_state.ai_health = check_ai_health()
        st.session_state.judge_health = check_judge_health()
        st.rerun()

    st.markdown("---")
    if is_guest:
        st.caption("Guest session (changes stay in browser session only).")
    else:
        st.caption(f"Signed in: `{user_email}`")
    if st.button("🚪 Sign Out", use_container_width=True):
        for k in list(st.session_state.keys()):
            del st.session_state[k]
        init_session_state(force_reset=True)
        st.rerun()


# =============================================================================
# TOP HEADER BAR
# =============================================================================

avatar_html = (
    f'<img src="{esc(user.get("profile_image"))}" style="width:24px;height:24px;border-radius:50%;object-fit:cover;">'
    if user.get("profile_image") else "🎓"
)
st.markdown(f"""
<div class="hero-header">
  <div>
    <div class="brand-title">{esc(st.session_state.active_page)}</div>
    <div class="brand-sub">VVIT CareerPilot • Structured Placement & Technical Interview Preparation</div>
  </div>
  <div class="user-pill">
    {avatar_html} <b>{esc(user.get('name', 'Candidate'))}</b>
    <span style="color:#64748B;">|</span>
    Target: <span style="color:#38BDF8;font-weight:700;">{esc(target_company)}</span>
    <span style="color:#818CF8;font-weight:600;">({esc(target_role_track)})</span>
  </div>
</div>
""", unsafe_allow_html=True)

if ai_h.get("status") in ("MISSING_API_KEY", "INVALID_API_KEY", "MODEL_NOT_FOUND") and st.session_state.active_page in (
    "🎙️ AI Mock Interview", "📄 Resume Auditor", "🏢 Company Intelligence"
):
    st.info(f"**Gemini AI Status (`{ai_h.get('status')}`):** {ai_h.get('message')}")

page = st.session_state.active_page


# =============================================================================
# PAGE 1: READINESS DASHBOARD
# =============================================================================

if page == "📊 Readiness Dashboard":
    tb1, tb2, tb3 = st.columns([1.4, 1.3, 2])
    with tb1:
        cur_c_idx = company_keys.index(target_company) if target_company in company_keys else 0
        picked_company = st.selectbox("Target Company", company_keys, index=cur_c_idx, key="dash_comp_pick")
        if picked_company != st.session_state.selected_company:
            st.session_state.selected_company = picked_company
            persist_state("selected_company", picked_company)
            if not is_guest:
                updated = update_user_profile(user_email, target_company=picked_company)
                if updated:
                    st.session_state.user_profile = safe_profile(updated)
            st.rerun()
    with tb2:
        cur_r_idx = ROLE_OPTIONS.index(target_role_track) if target_role_track in ROLE_OPTIONS else 0
        picked_role = st.selectbox("Target Role", ROLE_OPTIONS, index=cur_r_idx, key="dash_role_pick")
        if picked_role != target_role_track:
            st.session_state.user_profile["target_role"] = picked_role
            if not is_guest:
                updated = update_user_profile(user_email, target_role=picked_role)
                if updated:
                    st.session_state.user_profile = safe_profile(updated)
            st.rerun()
    with tb3:
        st.markdown(
            f"<div style='padding-top:1.75rem;font-size:0.86rem;color:#94A3B8;'>"
            f"All scores below are computed strictly from your actual activity — zero placeholder metrics.</div>",
            unsafe_allow_html=True,
        )

    tracker = st.session_state.get("dsa_tracker") or {}
    dsa_score, total_solved_cnt, dsa_info = calculate_dsa_readiness(tracker, user_email=user_email)
    oa_scores = st.session_state.get("last_oa_scores") or {}
    core_cs_score = calculate_core_cs_readiness(oa_scores, tracker)
    sql_score = int(oa_scores.get("sql", 0)) if oa_scores else 0
    oa_score = int(oa_scores.get("coding", 0)) if oa_scores else 0

    user_turns = (
        sum(1 for m in st.session_state.get("chat_messages", []) if m.get("role") == "user")
        if is_guest
        else max(
            get_user_interview_turn_count(user_email),
            sum(1 for m in st.session_state.get("chat_messages", []) if m.get("role") == "user"),
        )
    )
    interview_score = min(100, user_turns * 10)

    audit_data = st.session_state.get("audit_result")
    resume_score = int(audit_data.get("ats", 0)) if audit_data else 0

    user_stack = user.get("primary_stack") or ""
    aiml_score, _ = calculate_aiml_readiness(target_role_track, user_stack)
    streak_days = 0 if is_guest else calculate_user_streak(user_email)

    metrics = {
        "DSA": dsa_score,
        "Core CS": core_cs_score,
        "SQL": sql_score,
        "AI/ML": aiml_score,
        "Interview": interview_score,
        "OA": oa_score,
        "Resume": resume_score,
    }
    overall_score, stage_label, stage_color = calculate_overall_readiness(metrics)

    st.markdown(f"""
    <div class="kpi-grid">
      <div class="kpi-card" style="border-top:3px solid {stage_color};">
        <div class="kpi-label">Overall</div>
        <div class="kpi-value" style="color:{stage_color};">{overall_score}%</div>
        <div class="kpi-sub">{esc(stage_label)}</div>
      </div>
      <div class="kpi-card" style="border-top:3px solid #38BDF8;">
        <div class="kpi-label">DSA</div>
        <div class="kpi-value" style="color:#38BDF8;">{dsa_score}%</div>
        <div class="kpi-sub">{total_solved_cnt} solved</div>
      </div>
      <div class="kpi-card" style="border-top:3px solid #818CF8;">
        <div class="kpi-label">Core CS</div>
        <div class="kpi-value" style="color:#818CF8;">{core_cs_score}%</div>
        <div class="kpi-sub">{'OA assessed' if oa_scores else 'Take OA'}</div>
      </div>
      <div class="kpi-card" style="border-top:3px solid #A855F7;">
        <div class="kpi-label">AI / ML Stack</div>
        <div class="kpi-value" style="color:#A855F7;">{aiml_score}%</div>
        <div class="kpi-sub">Declared skills</div>
      </div>
      <div class="kpi-card" style="border-top:3px solid #F59E0B;">
        <div class="kpi-label">OA Coding</div>
        <div class="kpi-value" style="color:#F59E0B;">{oa_score}%</div>
        <div class="kpi-sub">{'Last attempt' if oa_scores else 'Not taken'}</div>
      </div>
      <div class="kpi-card" style="border-top:3px solid #EC4899;">
        <div class="kpi-label">Interview Practice</div>
        <div class="kpi-value" style="color:#EC4899;">{interview_score}%</div>
        <div class="kpi-sub">{user_turns} turns</div>
      </div>
      <div class="kpi-card" style="border-top:3px solid #10B981;">
        <div class="kpi-label">Resume ATS</div>
        <div class="kpi-value" style="color:#10B981;">{f'{resume_score}%' if audit_data else '—'}</div>
        <div class="kpi-sub">{'Audited' if audit_data else 'Upload PDF'}</div>
      </div>
      <div class="kpi-card" style="border-top:3px solid #EF4444;">
        <div class="kpi-label">Active Streak</div>
        <div class="kpi-value" style="color:#EF4444;">{streak_days}d</div>
        <div class="kpi-sub">{'DB-tracked' if not is_guest else 'Sign in to track'}</div>
      </div>
    </div>
    """, unsafe_allow_html=True)

    c_radar, c_dims = st.columns([1.15, 1.15], gap="large")
    chart_keys = list(metrics.keys())
    with c_radar:
        vals = [metrics[k] for k in chart_keys]
        fig = go.Figure(go.Scatterpolar(
            r=vals + [vals[0]],
            theta=chart_keys + [chart_keys[0]],
            fill="toself",
            fillcolor="rgba(56,189,248,0.20)",
            line=dict(color="#38BDF8", width=2),
            marker=dict(size=6, color="#818CF8"),
        ))
        fig.update_layout(
            polar=dict(
                radialaxis=dict(visible=True, range=[0, 100], gridcolor="rgba(255,255,255,0.1)", tickfont=dict(size=9, color="#64748B")),
                angularaxis=dict(gridcolor="rgba(255,255,255,0.08)", tickfont=dict(size=11, color="#CBD5E1")),
            ),
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
            height=310,
            margin=dict(l=35, r=35, t=20, b=20),
            showlegend=False,
        )
        st.plotly_chart(fig, use_container_width=True)

    with c_dims:
        st.markdown("#### Readiness Breakdown")
        for dim in chart_keys:
            v = metrics[dim]
            bar_color = "#34D399" if v >= 70 else ("#38BDF8" if v >= 40 else "#F59E0B")
            st.markdown(f"""
            <div style="margin-bottom:0.55rem;">
              <div style="display:flex;justify-content:space-between;font-size:0.84rem;margin-bottom:0.18rem;">
                <span style="color:#E2E8F0;font-weight:600;">{esc(dim)}</span>
                <span style="color:{bar_color};font-weight:700;">{v}%</span>
              </div>
              <div style="background:rgba(255,255,255,0.08);border-radius:999px;height:7px;overflow:hidden;">
                <div style="background:{bar_color};width:{v}%;height:100%;"></div>
              </div>
            </div>
            """, unsafe_allow_html=True)

    st.markdown("---")
    c_gap, c_plan = st.columns([1, 1.2], gap="large")
    with c_gap:
        st.markdown(f"#### Skill Gap Check — `{target_company}`")
        comp_info = get_company_data(target_company) or {}
        role_spec = (comp_info.get("roles") or {}).get(target_role_track) or (comp_info.get("roles") or {}).get("SDE") or {}
        mandatory = role_spec.get("mandatory_skills", ["Data Structures", "Algorithms", "OOP", "DBMS", "SQL"])
        preferred = role_spec.get("preferred_skills", ["System Design", "REST APIs", "Git"])
        stack_low = user_stack.lower()
        matched = [s for s in mandatory if s.lower() in stack_low]
        missing = [s for s in mandatory if s.lower() not in stack_low]
        matched_html = " ".join(
            f'<span style="background:rgba(16,185,129,0.16);color:#6EE7B7;padding:2px 8px;border-radius:5px;margin:2px;display:inline-block;">✓ {esc(m)}</span>'
            for m in matched
        ) or '<span style="color:#94A3B8;">Add your skills in Profile & Settings to match against company requirements.</span>'
        missing_html = " ".join(
            f'<span style="background:rgba(239,68,68,0.14);color:#FCA5A5;padding:2px 8px;border-radius:5px;margin:2px;display:inline-block;">✗ {esc(m)}</span>'
            for m in missing
        )
        st.markdown(f"""
        <div class="glass-card">
          <div style="font-size:0.86rem;font-weight:700;color:#38BDF8;margin-bottom:0.4rem;">
            Mandatory Skills ({len(matched)}/{len(mandatory)} matched)
          </div>
          <div style="font-size:0.82rem;line-height:1.9;">{matched_html} {missing_html}</div>
          <hr style="border:0;border-top:1px solid rgba(255,255,255,0.08);margin:0.75rem 0;">
          <div style="font-size:0.82rem;color:#CBD5E1;">
            <b style="color:#A5B4FC;">Preferred:</b> {', '.join(f'<code>{esc(p)}</code>' for p in preferred)}
          </div>
        </div>
        """, unsafe_allow_html=True)

    with c_plan:
        st.markdown("#### Recommended Next Actions")
        plan = generate_dynamic_action_plan(dsa_info, metrics, target_company, target_role_track)
        for idx, item in enumerate(plan):
            st.markdown(f"""
            <div class="task-box">
              <div style="display:flex;justify-content:space-between;font-size:0.75rem;">
                <b style="color:#38BDF8;">{esc(item['category'])}</b>
                <span style="color:#94A3B8;">⏱ {esc(item['time'])}</span>
              </div>
              <div style="font-size:0.86rem;color:#E2E8F0;margin-top:0.2rem;">{item['task']}</div>
            </div>
            """, unsafe_allow_html=True)
            tab_label = item.get("action_tab", "")
            matched_page = next((p for p in PAGES if tab_label in p), None)
            if matched_page:
                if st.button(f"Open {matched_page}", key=f"jump_plan_{idx}"):
                    st.session_state.active_page = matched_page
                    st.rerun()


# =============================================================================
# PAGE 2: AI MOCK INTERVIEW & MULTILINGUAL VOICE AGENT
# =============================================================================

elif page == "🎙️ AI Mock Interview":
    col_chat, col_side = st.columns([2.25, 1], gap="medium")

    with col_side:
        st.markdown("#### Mode & Language")
        mode_label = st.radio(
            "Session Mode",
            ["Mock Interview (Feedback & Score)", "Coaching & Q&A"],
            index=0 if st.session_state.interview_mode == "interview" else 1,
        )
        st.session_state.interview_mode = "interview" if "Mock Interview" in mode_label else "coaching"

        all_langs = get_language_names()
        cur_lang_idx = all_langs.index(st.session_state.selected_interaction_language) if st.session_state.selected_interaction_language in all_langs else 0
        sel_lang = st.selectbox("Interaction Language", all_langs, index=cur_lang_idx)
        if sel_lang != st.session_state.selected_interaction_language:
            st.session_state.selected_interaction_language = sel_lang
            if len(st.session_state.chat_messages) == 1 and st.session_state.chat_messages[0]["role"] == "assistant":
                fresh_chat(language=sel_lang)
            st.rerun()

        st.markdown("---")
        st.markdown("#### Saved Memory")
        memories = [] if is_guest else get_user_memories(user_email)
        if is_guest:
            st.caption("Sign in with an email or GitHub account to persist memories across visits.")
        elif memories:
            for mem in memories[:5]:
                mc1, mc2 = st.columns([5, 1])
                with mc1:
                    st.markdown(
                        f"<div style='background:rgba(30,41,59,0.5);border-left:3px solid #818CF8;padding:0.4rem 0.65rem;border-radius:4px;margin-bottom:0.35rem;font-size:0.78rem;'>"
                        f"<b style='color:#A5B4FC;'>{esc(mem['category'])}:</b> {esc(mem['content'])}</div>",
                        unsafe_allow_html=True,
                    )
                with mc2:
                    if st.button("✕", key=f"del_mem_{mem['id']}", help="Delete memory"):
                        delete_user_memory(user_email, mem["id"])
                        st.rerun()
        else:
            st.caption("No memories yet. Mention weak areas or strengths during practice.")

        if not is_guest:
            with st.expander("Manage Memories"):
                new_mem = st.text_input("Add Memory", placeholder="e.g. Weak in Dynamic Programming", key="mem_add_in")
                if st.button("Save Memory", use_container_width=True):
                    if new_mem.strip():
                        add_user_memory(user_email, "Note", new_mem.strip())
                        st.rerun()
                if memories and st.button("Clear All Memories", use_container_width=True):
                    clear_all_memories(user_email)
                    st.rerun()

        st.markdown("---")
        st.markdown("#### Sessions")
        if st.button("➕ New Interview Session", use_container_width=True):
            fresh_chat()
            st.rerun()
        if not is_guest:
            for sess in get_user_conversation_sessions(user_email)[:4]:
                title = str(sess.get("title") or "Session")
                if st.button(f"💬 {title[:26]}{'…' if len(title) > 26 else ''}", key=f"load_s_{sess['session_id']}", use_container_width=True):
                    st.session_state.active_session_id = sess["session_id"]
                    st.session_state.chat_messages = sess["messages"]
                    st.session_state.session_title = title
                    st.rerun()

    with col_chat:
        st.caption("Quick prompts:")
        q1, q2, q3, q4 = st.columns(4)
        quick_prompt = None
        with q1:
            if st.button("🎤 Start Mock", use_container_width=True):
                st.session_state.interview_mode = "interview"
                quick_prompt = f"Start a realistic technical mock interview for {target_company} {target_role_track}. Ask your first question."
        with q2:
            if st.button("💻 DSA Question", use_container_width=True):
                quick_prompt = "Ask me a medium DSA interview question (no solution yet) relevant to product engineering roles."
        with q3:
            if st.button("📚 OS / DBMS", use_container_width=True):
                quick_prompt = "Quiz me on an Operating Systems or DBMS interview question."
        with q4:
            if st.button("🤖 AI/ML Concept", use_container_width=True):
                quick_prompt = "Ask me a practical Machine Learning / LLM system interview question."

        agent_err = st.session_state.pop("agent_error", None)
        if agent_err:
            st.error(agent_err)

        for msg in st.session_state.chat_messages:
            if msg["role"] == "user":
                st.chat_message("user").markdown(msg["content"])
            else:
                with st.chat_message("assistant", avatar="🎙️"):
                    st.markdown(msg["content"])
                    meta = msg.get("meta")
                    if meta and meta.get("model"):
                        st.caption(f"Model: `{meta['model']}` · Language: `{meta.get('language', 'English')}`")

        last_msg = st.session_state.chat_messages[-1] if st.session_state.chat_messages else None
        latest_reply = last_msg["content"] if last_msg and last_msg["role"] == "assistant" else ""

        render_voice_agent_console(
            latest_reply_text=latest_reply,
            selected_language=st.session_state.selected_interaction_language,
            autoplay=False,
        )

        typed_prompt = st.chat_input("Answer the interviewer, ask a follow-up, or paste a voice transcript...")
        active_prompt = typed_prompt or quick_prompt
        if active_prompt:
            run_agent_turn(active_prompt, lang=st.session_state.selected_interaction_language)
            st.rerun()


# =============================================================================
# PAGE 3: CODING JUDGE & SQL LAB (SECURE JUDGE0 CE)
# =============================================================================

elif page == "💻 Coding Judge & SQL Lab":
    jg_status = st.session_state.judge_health or {}
    if jg_status.get("status") != "READY":
        st.warning(
            f"**Sandbox Execution Notice (`{jg_status.get('status', 'UNKNOWN')}`):** {jg_status.get('message', '')} "
            "Submissions are sent to Judge0 CE (never executed locally on the app server)."
        )

    lab_dsa, lab_sql = st.tabs(["💻 Algorithmic Coding Judge", "🗄️ Interactive SQL Sandbox"])

    with lab_dsa:
        solved_ids = set() if is_guest else get_solved_problem_ids(user_email)
        prob_labels = [
            f"{'✅ ' if p['id'] in solved_ids else ''}{p['title']} [{p['difficulty']} · {p['topic']}]"
            for p in DSA_QUESTION_REGISTRY
        ]
        sel_idx = st.selectbox("Select Problem", range(len(DSA_QUESTION_REGISTRY)), format_func=lambda i: prob_labels[i], key="judge_prob_sel")
        prob = DSA_QUESTION_REGISTRY[sel_idx]

        p_left, p_right = st.columns([1, 1.35], gap="large")
        with p_left:
            examples_html = "".join(
                f"<div style='background:rgba(0,0,0,0.28);padding:0.55rem 0.75rem;border-radius:6px;margin-bottom:0.45rem;font-size:0.83rem;'>"
                f"<b>Input:</b> <code>{esc(ex['input'])}</code><br>"
                f"<b>Output:</b> <code>{esc(ex['output'])}</code><br>"
                f"<span style='color:#94A3B8;'>{esc(ex.get('explanation', ''))}</span></div>"
                for ex in prob.get("examples", [])
            )
            tags_html = " ".join(
                f"<span class='status-chip'>{esc(t)}</span>" for t in prob.get("companyTags", [])
            )
            st.markdown(f"""
            <div class="glass-card">
              <div style="font-size:0.76rem;color:#38BDF8;font-weight:700;text-transform:uppercase;">
                {esc(prob['topic'])} • {esc(prob['difficulty'])} • {esc(prob['pattern'])}
              </div>
              <h3 style="margin:0.35rem 0 0.5rem 0;">{esc(prob['title'])}</h3>
              <p style="font-size:0.9rem;line-height:1.6;color:#E2E8F0;">{esc(prob['description']).replace(chr(10), '<br>')}</p>
              <div style="margin:0.7rem 0 0.35rem 0;font-size:0.82rem;font-weight:700;color:#CBD5E1;">Constraints</div>
              <pre style="background:rgba(0,0,0,0.35);padding:0.6rem;border-radius:6px;font-size:0.8rem;color:#94A3B8;">{esc(prob['constraints'])}</pre>
              <div style="margin:0.7rem 0 0.35rem 0;font-size:0.82rem;font-weight:700;color:#CBD5E1;">Examples</div>
              {examples_html}
              <div style="margin-top:0.6rem;">{tags_html}</div>
            </div>
            """, unsafe_allow_html=True)

        with p_right:
            lc1, lc2 = st.columns([2, 1])
            with lc1:
                lang = st.selectbox("Language", get_supported_languages(), key=f"judge_lang_{prob['id']}")
            editor_key = f"judge_editor_{prob['id']}_{lang}"
            starter = prob["starter_templates"].get(lang, "")
            if editor_key not in st.session_state:
                st.session_state[editor_key] = starter

            with lc2:
                st.write("")
                st.write("")
                if st.button("↺ Reset Starter", key=f"judge_reset_{prob['id']}_{lang}", use_container_width=True):
                    st.session_state[editor_key] = starter
                    st.session_state.pop(f"judge_res_{prob['id']}", None)
                    st.rerun()

            code_val = st.text_area(f"Code Editor ({lang})", height=360, key=editor_key)

            bc1, bc2 = st.columns(2)
            with bc1:
                if st.button("▶️ Run Sample Tests", use_container_width=True, key=f"run_{prob['id']}"):
                    with st.spinner(f"Executing {lang} on Judge0 CE sandbox..."):
                        res = execute_code_tests(lang, code_val, prob, run_hidden=False)
                    st.session_state[f"judge_res_{prob['id']}"] = {"res": res, "hash": compute_source_hash(code_val)}
                    st.rerun()
            with bc2:
                if st.button("🚀 Submit All Tests", type="primary", use_container_width=True, key=f"sub_{prob['id']}"):
                    with st.spinner(f"Judging {lang} against sample & hidden tests..."):
                        res = execute_code_tests(lang, code_val, prob, run_hidden=True)
                    st.session_state[f"judge_res_{prob['id']}"] = {"res": res, "hash": compute_source_hash(code_val)}
                    if res.get("passed") and not is_guest:
                        record_problem_status(user_email, prob["id"], "SOLVED", company=target_company, topic=prob["topic"], difficulty=prob["difficulty"])
                    elif not is_guest and res.get("status") not in ("No Code Submitted", "Judge Unavailable"):
                        record_problem_status(user_email, prob["id"], "ATTEMPTED", company=target_company, topic=prob["topic"], difficulty=prob["difficulty"])
                    st.rerun()

            saved_res = st.session_state.get(f"judge_res_{prob['id']}")
            if saved_res:
                is_stale = saved_res["hash"] != compute_source_hash(code_val)
                render_judge_diagnostics(saved_res["res"], is_stale=is_stale)

    with lab_sql:
        st.caption("Read-only in-memory SQLite sandbox (strict authorizer blocks DDL/DML writes).")
        sql_idx = st.selectbox(
            "Select SQL Problem",
            range(len(SQL_QUESTION_BANK)),
            format_func=lambda i: f"{SQL_QUESTION_BANK[i]['title']} [{SQL_QUESTION_BANK[i]['difficulty']}]",
            key="lab_sql_pick",
        )
        sql_q = SQL_QUESTION_BANK[sql_idx]
        st.markdown(f"""
        <div class="glass-card">
          <h4 style="margin:0 0 0.3rem 0;">{esc(sql_q['title'])}</h4>
          <div style="font-size:0.84rem;color:#38BDF8;margin-bottom:0.4rem;">Schema: <code>{esc(sql_q['schema'])}</code></div>
          <div style="font-size:0.88rem;color:#E2E8F0;">{esc(sql_q['description'])}</div>
        </div>
        """, unsafe_allow_html=True)

        sql_input = st.text_area("Write SQL SELECT Query", height=130, placeholder="SELECT ...", key=f"sql_lab_in_{sql_q['id']}")
        if st.button("▶️ Run & Verify SQL", type="primary", key=f"sql_lab_run_{sql_q['id']}"):
            sql_res = execute_sql_query(sql_input, sql_q, run_hidden=True)
            if sql_res["passed"]:
                st.success(f"**Accepted** — Passed {sql_res['passed_count']}/{sql_res['total_count']} datasets.")
                with st.expander("View Reference Query"):
                    st.code(sql_q["solution"], language="sql")
            else:
                st.error(f"**{sql_res['status']}** — Passed {sql_res['passed_count']}/{sql_res['total_count']} datasets.")
                if sql_res.get("error"):
                    st.code(str(sql_res["error"]), language="text")
                for cr in sql_res.get("case_results", []):
                    if not cr.get("is_hidden") and not cr.get("passed") and cr.get("expected"):
                        st.caption(f"Dataset {cr['case_idx']}: expected `{cr['expected']}`, got `{cr.get('actual')}`")


# =============================================================================
# PAGE 4: TIMED OA SIMULATION
# =============================================================================

elif page == "📝 Timed OA Simulation":
    def finish_oa(oa_state: Dict[str, Any]) -> None:
        oa_state["completed"] = True
        oa_state["active"] = False
        pct = lambda a, b: int(round(100 * a / b)) if b else 0
        scores = {
            "cs": pct(oa_state["cs_score"], oa_state["total_cs"]),
            "sql": pct(len(oa_state["sql_solved_ids"]), oa_state["total_sql"]),
            "role": pct(sum(oa_state["role_answers"].values()), oa_state["total_role"]) if oa_state["total_role"] else 0,
            "coding": pct(len(oa_state["solved_ids"]), oa_state["total_dsa"]),
        }
        st.session_state.last_oa_scores = scores
        persist_state("last_oa_scores", scores)
        if not is_guest:
            record_oa_attempt(user_email, oa_state["company"], oa_state["role"], scores["coding"], scores["cs"], scores["sql"], scores["role"])

    if st.session_state.oa_engine_state is None:
        st.session_state.oa_engine_state = {
            "active": False, "completed": False,
            "company": target_company, "role": target_role_track,
            "start_time": None, "duration_mins": 60,
            "seen_ids": set(), "solved_ids": set(), "current_q": None,
            "cs_score": 0, "total_cs": 4, "cs_answers": {}, "cs_questions": [],
            "sql_solved_ids": set(), "total_sql": 2, "sql_questions": [],
            "role_answers": {}, "total_role": 2, "role_questions": [],
            "last_result": None,
        }
    oa = st.session_state.oa_engine_state
    oa_roles = ["SDE", "AI/ML Engineer", "Data Scientist", "System Design"]

    if not oa["active"] and not oa["completed"]:
        oc1, oc2 = st.columns(2)
        with oc1:
            c_idx = company_keys.index(target_company) if target_company in company_keys else 0
            oa_comp = st.selectbox("Assessment Company", company_keys, index=c_idx)
        with oc2:
            r_idx = oa_roles.index(target_role_track) if target_role_track in oa_roles else 0
            oa_role = st.selectbox("Assessment Track", oa_roles, index=r_idx)
        bp = generate_multi_section_blueprint(oa_comp, oa_role)
        st.markdown(f"""
        <div class="glass-card">
          <h4 style="margin:0 0 0.4rem 0;">Assessment Blueprint: {esc(oa_comp)} ({esc(oa_role)})</h4>
          <div style="font-size:0.9rem;color:#CBD5E1;line-height:1.8;">
            • <b>Coding:</b> {bp['dsa_count']} DSA problem(s) (executed securely on Judge0 CE)<br>
            • <b>Core CS:</b> {bp['cs_mcq_count']} MCQs (OS, Computer Networks, DBMS, OOP)<br>
            • <b>SQL Lab:</b> {bp['sql_count']} read-only SQLite query task(s)<br>
            • <b>Role Technical:</b> 2 track-specific MCQs<br>
            • <b>Duration:</b> {bp['duration_mins']} minutes
          </div>
        </div>
        """, unsafe_allow_html=True)
        if st.button("🚀 Start Timed OA Session", type="primary", use_container_width=True):
            first_q = select_smart_question(user_email, company=oa_comp)
            role_track = oa_role if oa_role in ROLE_TECHNICAL_BANK else "System Design"
            role_qs = ROLE_TECHNICAL_BANK.get(role_track, [])
            sql_qs = SQL_QUESTION_BANK[:bp["sql_count"]]
            cs_qs = select_cs_questions(bp["cs_mcq_count"])
            oa.update({
                "active": True, "completed": False, "company": oa_comp, "role": oa_role,
                "start_time": time.time(), "duration_mins": bp["duration_mins"],
                "current_q": first_q, "seen_ids": {first_q["id"]} if first_q else set(),
                "solved_ids": set(), "total_dsa": bp["dsa_count"],
                "cs_questions": cs_qs, "total_cs": len(cs_qs), "cs_answers": {}, "cs_score": 0,
                "sql_questions": sql_qs, "total_sql": len(sql_qs), "sql_solved_ids": set(),
                "role_questions": role_qs, "total_role": len(role_qs), "role_answers": {},
                "last_result": None,
            })
            st.rerun()

    elif oa["active"]:
        elapsed = int(time.time() - oa["start_time"])
        remaining = max(0, oa["duration_mins"] * 60 - elapsed)
        if remaining == 0:
            finish_oa(oa)
            st.rerun()
        mins, secs = divmod(remaining, 60)
        h1, h2, h3 = st.columns([1.4, 1.8, 1])
        h1.markdown(f"**{esc(oa['company'])}** · `{esc(oa['role'])}`")
        h2.markdown(
            f"Coding `{len(oa['solved_ids'])}/{oa['total_dsa']}` · "
            f"CS `{oa['cs_score']}/{oa['total_cs']}` · "
            f"SQL `{len(oa['sql_solved_ids'])}/{oa['total_sql']}`"
        )
        h3.markdown(f"⏱ Remaining: **`{mins:02d}:{secs:02d}`**")

        s_code, s_cs, s_sql, s_role = st.tabs(["💻 Coding", "🧠 Core CS", "🗄️ SQL", "🎯 Role Technical"])

        with s_code:
            q = oa.get("current_q")
            if q:
                st.markdown(f"#### {esc(q['title'])} (`{esc(q['difficulty'])}`)")
                st.markdown(q["description"])
                lang = st.selectbox("Language", get_supported_languages(), key=f"oa_lang_{q['id']}")
                ekey = f"oa_editor_{q['id']}_{lang}"
                if ekey not in st.session_state:
                    st.session_state[ekey] = q["starter_templates"].get(lang, "")
                code = st.text_area("Solution", height=290, key=ekey)
                bc1, bc2, bc3 = st.columns(3)
                with bc1:
                    if st.button("▶️ Run", key=f"oa_run_{q['id']}", use_container_width=True):
                        with st.spinner("Running on Judge0 CE..."):
                            res = execute_code_tests(lang, code, q, run_hidden=False)
                        oa["last_result"] = {"qid": q["id"], "res": res, "hash": compute_source_hash(code)}
                        st.rerun()
                with bc2:
                    if st.button("🚀 Submit", type="primary", key=f"oa_sub_{q['id']}", use_container_width=True):
                        with st.spinner("Submitting to Judge0 CE..."):
                            res = execute_code_tests(lang, code, q, run_hidden=True)
                        oa["last_result"] = {"qid": q["id"], "res": res, "hash": compute_source_hash(code)}
                        if res.get("passed"):
                            oa["solved_ids"].add(q["id"])
                            if not is_guest:
                                record_problem_status(user_email, q["id"], "SOLVED", company=oa["company"], topic=q["topic"])
                            st.toast(f"Accepted! {res['passed_count']}/{res['total_count']} tests passed.", icon="🎉")
                        st.rerun()
                with bc3:
                    if st.button("⏭️ Next Problem", key=f"oa_next_{q['id']}", use_container_width=True):
                        nxt = select_smart_question(user_email, company=oa["company"], exclude_ids=oa["seen_ids"])
                        if nxt:
                            oa["seen_ids"].add(nxt["id"])
                            oa["current_q"] = nxt
                            oa["last_result"] = None
                            st.rerun()
                lr = oa.get("last_result")
                if lr and lr["qid"] == q["id"]:
                    render_judge_diagnostics(lr["res"], is_stale=(lr["hash"] != compute_source_hash(code)))

        with s_cs:
            for idx, mcq in enumerate(oa["cs_questions"], 1):
                st.markdown(f"**Q{idx} ({mcq['category']}):** {mcq['question']}")
                opt = st.radio(f"Options Q{idx}", mcq["options"], index=None, key=f"oa_cs_{mcq['id']}", label_visibility="collapsed")
                if st.button(f"Save Q{idx}", key=f"oa_cs_btn_{mcq['id']}"):
                    if opt is None:
                        st.warning("Select an option first.")
                    else:
                        oa["cs_answers"][mcq["id"]] = (opt == mcq["answer"])
                        oa["cs_score"] = sum(oa["cs_answers"].values())
                        st.success("Saved.") if opt == mcq["answer"] else st.info(f"Saved. Explanation: {mcq['explanation']}")

        with s_sql:
            for sq in oa["sql_questions"]:
                st.markdown(f"**{esc(sq['title'])}** — `{esc(sq['schema'])}`")
                st.caption(sq["description"])
                q_txt = st.text_area("SQL Query", height=100, key=f"oa_sql_{sq['id']}")
                if st.button(f"Validate {sq['title']}", key=f"oa_sql_btn_{sq['id']}"):
                    sres = execute_sql_query(q_txt, sq, run_hidden=True)
                    if sres["passed"]:
                        oa["sql_solved_ids"].add(sq["id"])
                        st.success(f"Accepted ({sres['passed_count']}/{sres['total_count']}).")
                    else:
                        st.error(f"{sres['status']} ({sres['passed_count']}/{sres['total_count']}): {sres.get('error') or 'Output mismatch'}")

        with s_role:
            for idx, rq in enumerate(oa["role_questions"], 1):
                st.markdown(f"**{esc(rq['topic'])}:** {rq['question']}")
                ropt = st.radio(f"Role Q{idx}", rq["options"], index=None, key=f"oa_role_{rq['id']}", label_visibility="collapsed")
                if st.button(f"Submit Answer {idx}", key=f"oa_role_btn_{rq['id']}"):
                    if ropt is None:
                        st.warning("Select an option first.")
                    else:
                        oa["role_answers"][rq["id"]] = (ropt == rq["answer"])
                        st.success("Correct!") if ropt == rq["answer"] else st.info(f"Recorded. {rq['explanation']}")

        st.markdown("---")
        if st.button("🏁 Finish Assessment & Save Report", type="primary", use_container_width=True):
            finish_oa(oa)
            st.rerun()

    else:
        scores = st.session_state.last_oa_scores or {}
        st.success("Assessment complete! Your scores have been saved to your dashboard.")
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Coding", f"{scores.get('coding', 0)}%")
        c2.metric("Core CS", f"{scores.get('cs', 0)}%")
        c3.metric("SQL", f"{scores.get('sql', 0)}%")
        c4.metric("Role Technical", f"{scores.get('role', 0)}%")
        if st.button("Start Another Assessment", type="primary"):
            st.session_state.oa_engine_state = None
            st.rerun()


# =============================================================================
# PAGE 5: RESUME PLACEMENT AUDITOR
# =============================================================================

elif page == "📄 Resume Auditor":
    c1, c2 = st.columns([1, 1], gap="large")
    with c1:
        uploaded = st.file_uploader("Upload PDF Resume (text-based PDF)", type=["pdf"])
        if uploaded:
            st.caption(f"Loaded `{uploaded.name}` ({round(uploaded.size / 1024, 1)} KB)")
    with c2:
        cats = ["All", "Product", "Service", "Consulting", "Startup", "FinTech", "E-Commerce", "SaaS", "Semiconductor", "Banking Tech"]
        cat_pick = st.selectbox("Company Category", cats)
        filtered_comps = company_keys if cat_pick == "All" else sorted(c for c, d in COMPANY_DATABASE.items() if d.get("primary_category") == cat_pick)
        comp_pick = st.selectbox("Target Company", filtered_comps) if filtered_comps else None
        roles_avail = list((COMPANY_DATABASE.get(comp_pick) or {}).get("roles", {}).keys()) or ROLE_OPTIONS
        role_pick = st.selectbox("Target Role", roles_avail)

    if st.button("⚡ Run Resume Audit", type="primary", use_container_width=True):
        if not uploaded:
            st.warning("Upload a PDF resume first.")
        elif not comp_pick:
            st.warning("Select a target company.")
        else:
            text = extract_resume_text(uploaded)
            if len(text) < 80:
                st.error("Could not extract enough text from this PDF (it may be scanned/image-only). Please upload a text-selectable PDF.")
            else:
                effective_track = role_pick if role_pick in TRACK_KEYWORDS else "SDE"
                ats, found, missing, sections = score_resume(text, effective_track)
                ai_feedback = None
                ai_err = None
                try:
                    with st.spinner("Generating AI resume feedback..."):
                        audit_msg = (
                            f"Review my resume for **{comp_pick} — {role_pick}**. "
                            "Give 5 concise, high-impact improvements and highlight missing technical skills.\n\n"
                            f"RESUME:\n{text[:6000]}"
                        )
                        ai_feedback = generate_conversational_response(
                            user_message=audit_msg,
                            user_profile={**build_agent_profile(), "target_company": comp_pick, "target_role": role_pick},
                            conversation_history=[],
                            agent_state={"mode": "coaching"},
                            language="English",
                        )
                except AIServiceError as exc:
                    ai_err = f"AI critique unavailable ({exc.code}): {exc.message}"

                result = {
                    "company": comp_pick,
                    "role": role_pick,
                    "ats": ats,
                    "found": found,
                    "missing": missing,
                    "sections": sections,
                    "ai_feedback": ai_feedback,
                    "ai_error": ai_err,
                }
                st.session_state.audit_result = result
                persist_state("audit_result", result)
                st.rerun()

    audit = st.session_state.get("audit_result")
    if audit:
        st.success(f"Resume audited for **{audit['company']} ({audit['role']})**.")
        a1, a2 = st.columns([1, 2], gap="large")
        with a1:
            st.metric("Keyword & Structure Score", f"{audit['ats']}/100")
            for sec, present in audit.get("sections", {}).items():
                st.markdown(f"{'✅' if present else '❌'} {sec}")
        with a2:
            st.markdown("**Matched keywords:** " + (", ".join(f"`{k}`" for k in audit["found"]) or "None"))
            st.markdown("**Missing keywords:** " + (", ".join(f"`{k}`" for k in audit["missing"]) or "None"))
            if audit.get("ai_feedback"):
                with st.expander("AI Resume Critique", expanded=True):
                    st.markdown(audit["ai_feedback"])
            elif audit.get("ai_error"):
                st.info(audit["ai_error"])


# =============================================================================
# PAGE 6: DSA PREP TRACKER
# =============================================================================

elif page == "🧠 DSA Prep Tracker":
    dt1, dt2 = st.columns([1.05, 1], gap="large")
    with dt1:
        st.markdown("#### Topic Mastery Tracker")
        for topic, d in st.session_state.dsa_tracker.items():
            color = "#34D399" if d["status"] == "Practicing" else ("#FBBF24" if d["status"] == "Learning" else "#94A3B8")
            st.markdown(f"""
            <div class="glass-card" style="padding:0.8rem 1rem;margin-bottom:0.5rem;display:flex;justify-content:space-between;align-items:center;">
              <div>
                <b>{esc(topic)}</b><br>
                <span style="font-size:0.8rem;color:#94A3B8;">Solved: {esc(d['solved'])} · Accuracy: {esc(d['accuracy'])} · Focus: <i>{esc(d['weak'])}</i></span>
              </div>
              <span style="padding:0.25rem 0.65rem;border-radius:6px;background:rgba(255,255,255,0.06);color:{color};font-size:0.8rem;font-weight:600;">{esc(d['status'])}</span>
            </div>
            """, unsafe_allow_html=True)

        with st.expander("✏️ Update Topic Progress", expanded=False):
            with st.form("dsa_prog_form"):
                u_topic = st.selectbox("Topic", list(st.session_state.dsa_tracker.keys()))
                cur_entry = st.session_state.dsa_tracker[u_topic]
                u_status = st.selectbox("Status", ["Not Started", "Learning", "Practicing"], index=["Not Started", "Learning", "Practicing"].index(cur_entry.get("status", "Not Started")))
                u_solved = st.number_input("Problems Solved", min_value=0, step=1, value=int(cur_entry.get("solved", 0)))
                u_acc = st.slider("Accuracy (%)", 0, 100, parse_pct(cur_entry.get("accuracy", 0)))
                u_weak = st.text_input("Weak Sub-topic", value=cur_entry.get("weak", ""))
                if st.form_submit_button("Save Progress", type="primary", use_container_width=True):
                    st.session_state.dsa_tracker[u_topic] = {
                        "status": u_status,
                        "solved": int(u_solved),
                        "accuracy": f"{u_acc}%",
                        "weak": u_weak.strip() or cur_entry.get("weak", ""),
                    }
                    persist_state("dsa_tracker", st.session_state.dsa_tracker)
                    st.success("Progress saved.")
                    st.rerun()

    with dt2:
        st.markdown("#### Curated Pattern Progression")
        cur_topic = st.selectbox("Topic Curriculum", list(DSA_TOPIC_CURRICULUM.keys()))
        curriculum = DSA_TOPIC_CURRICULUM[cur_topic]
        st.caption("Core patterns: " + " · ".join(curriculum.get("core_patterns", [])))
        for p in curriculum.get("recommended_problems", []):
            st.markdown(f"""
            <div class="glass-card" style="padding:0.8rem 1rem;margin-bottom:0.5rem;">
              <div style="display:flex;justify-content:space-between;">
                <b>{esc(p['title'])}</b>
                <span style="color:#38BDF8;font-size:0.8rem;font-weight:600;">{esc(p['difficulty'])}</span>
              </div>
              <div style="font-size:0.82rem;color:#94A3B8;margin-top:0.2rem;">
                Pattern: <code>{esc(p['pattern'])}</code> · {esc(p['importance'])}
              </div>
            </div>
            """, unsafe_allow_html=True)


# =============================================================================
# PAGE 7: COMPANY INTELLIGENCE & COMPARISON MATRIX
# =============================================================================

elif page == "🏢 Company Intelligence":
    stats = get_database_stats()
    st.caption(
        "Curated reference directory of official careers portals and interview preparation profiles. "
        "Live job counts and unverified compensation claims are intentionally excluded."
    )
    m1, m2, m3, m4, m5, m6 = st.columns(6)
    m1.metric("Total Tracked", stats["total"])
    m2.metric("Product", stats["product"])
    m3.metric("Service / Consult.", stats["service_consulting"])
    m4.metric("Startups / FinTech", stats["startup_fintech"])
    m5.metric("Semiconductor", stats["semiconductor"])
    m6.metric("Watchlist", len(st.session_state.company_watchlist))

    s1, s2, s3, s4 = st.columns([2.1, 1.2, 1.1, 1.2])
    with s1:
        q = st.text_input("Search companies, roles, skills, or cities", placeholder="e.g. Amazon, CUDA, Hyderabad, AI/ML")
    with s2:
        cat = st.selectbox("Category", ["All", "Product", "Service", "Consulting", "Startup", "FinTech", "E-Commerce", "SaaS", "Semiconductor", "Banking Tech"])
    with s3:
        r_flt = st.selectbox("Role", ["All", "SDE", "AI/ML Engineer"])
    with s4:
        loc_flt = st.selectbox("India Hub", ["All", "Bengaluru", "Hyderabad", "Pune", "Chennai", "Gurugram", "Noida", "Mumbai"])

    filter_sig = f"{q}|{cat}|{r_flt}|{loc_flt}"
    if filter_sig != st.session_state.last_dir_filter_sig:
        st.session_state.dir_page = 0
        st.session_state.last_dir_filter_sig = filter_sig

    filtered = filter_companies_by_intent(query=q, category=cat, role_filter=r_flt, location_filter=loc_flt)
    view_mode = st.radio("View", ["Enterprise Profile", "Directory Cards", "Compare (up to 4)"], horizontal=True)

    if view_mode == "Enterprise Profile":
        if not filtered:
            st.warning("No companies match the active filters.")
        else:
            d_idx = filtered.index(target_company) if target_company in filtered else 0
            ci_comp = st.selectbox(f"Select Company ({len(filtered)} matches)", filtered, index=d_idx)
            c_info = get_company_data(ci_comp) or {}
            badge = get_data_freshness_badge(c_info.get("last_verified", "Reference Profile"))

            st.markdown(f"""
            <div class="glass-card" style="border-left:4px solid #38BDF8;">
              <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
                <h2 style="margin:0;color:#38BDF8;">{esc(c_info.get('name'))}</h2>
                <span class="status-chip">{esc(c_info.get('hiring_status'))}</span>
              </div>
              <p style="margin:0.4rem 0;color:#94A3B8;font-size:0.88rem;">
                <b>Category:</b> {esc(c_info.get('primary_category'))} · <b>HQ:</b> {esc(c_info.get('headquarters'))}
              </p>
              <p style="margin:0.2rem 0;color:#E2E8F0;font-size:0.88rem;">
                📍 <b>India Hubs:</b> {esc(c_info.get('india_presence'))}
              </p>
              <div style="margin-top:0.5rem;font-size:0.78rem;color:#94A3B8;">{esc(badge)}</div>
            </div>
            """, unsafe_allow_html=True)

            wc1, wc2 = st.columns([1.4, 1.4])
            with wc1:
                watched = ci_comp in st.session_state.company_watchlist
                if st.button("⭐ Remove from Watchlist" if watched else "☆ Add to Watchlist", key=f"wl_{ci_comp}", use_container_width=True):
                    if watched:
                        st.session_state.company_watchlist.remove(ci_comp)
                    else:
                        st.session_state.company_watchlist.append(ci_comp)
                    persist_state("company_watchlist", st.session_state.company_watchlist)
                    st.rerun()
            with wc2:
                roles_dict = c_info.get("roles") or {}
                brief_role = target_role_track if target_role_track in roles_dict else (next(iter(roles_dict.keys()), "SDE"))
                if st.button(f"🤖 Generate AI Prep Brief ({brief_role})", key=f"brief_{ci_comp}", use_container_width=True):
                    try:
                        with st.spinner(f"Preparing tailored interview guide for {ci_comp}..."):
                            brief_text, model_used = generate_company_prep_brief(ci_comp, c_info, brief_role)
                        st.session_state.company_brief_cache[f"{ci_comp}:{brief_role}"] = (brief_text, model_used)
                    except AIServiceError as exc:
                        st.error(f"**AI Prep Brief Error ({exc.code}):** {exc.message}")

            cached_brief = st.session_state.company_brief_cache.get(f"{ci_comp}:{brief_role}")
            if cached_brief:
                with st.expander(f"AI Interview Prep Brief — {ci_comp} ({brief_role})", expanded=True):
                    st.caption(f"Generated via `{cached_brief[1]}`. Guidance only — always verify live job requirements on the official portal.")
                    st.markdown(cached_brief[0])

            t_skills, t_stages, t_links, t_cal = st.tabs(["Skills & Role Match", "Interview Stages", "Official Portals", "Typical Hiring Calendar"])
            with t_skills:
                if roles_dict:
                    sel_role = st.selectbox("Role Profile", list(roles_dict.keys()), key=f"rprof_{ci_comp}")
                    rspec = roles_dict[sel_role]
                    mandatory = rspec.get("mandatory_skills", [])
                    preferred = rspec.get("preferred_skills", [])
                    stack_low = (user.get("primary_stack") or "").lower()
                    sm1, sm2 = st.columns(2)
                    with sm1:
                        st.markdown("**Mandatory Skills:**")
                        for m in mandatory:
                            st.markdown(f"{'✅' if m.lower() in stack_low else '⬜'} `{m}`")
                    with sm2:
                        st.markdown("**Preferred Skills:**")
                        for p in preferred:
                            st.markdown(f"⭐ `{p}`")
                else:
                    st.info("No role breakdown recorded yet for this company.")
            with t_stages:
                role_for_stages = roles_dict.get(target_role_track) or (next(iter(roles_dict.values()), {}))
                for idx, stg in enumerate(role_for_stages.get("interview_stages", []), 1):
                    st.markdown(
                        f"<div class='glass-card' style='padding:0.75rem 1rem;'>"
                        f"<b>Round {idx}: {esc(stg.get('round'))}</b> <span style='color:#A5B4FC;font-size:0.78rem;'>({esc(stg.get('type'))})</span><br>"
                        f"<span style='font-size:0.86rem;color:#CBD5E1;'>{esc(stg.get('focus'))}</span></div>",
                        unsafe_allow_html=True,
                    )
            with t_links:
                st.info(c_info.get("hiring_status_details", "Verify live roles on the official careers portal."))
                st.markdown(f"- **Official Careers:** [{c_info.get('official_career_url')}]({c_info.get('official_career_url')})")
                if c_info.get("internship_url") and c_info.get("internship_url") != c_info.get("official_career_url"):
                    st.markdown(f"- **Student / Internships:** [{c_info.get('internship_url')}]({c_info.get('internship_url')})")
                if c_info.get("graduate_url") and c_info.get("graduate_url") != c_info.get("official_career_url"):
                    st.markdown(f"- **Graduate Roles:** [{c_info.get('graduate_url')}]({c_info.get('graduate_url')})")
            with t_cal:
                cal = c_info.get("seasonal_calendar", {})
                st.caption("Typical recurring campus/off-campus cycle — exact dates vary by year and institution.")
                for month, events in cal.items():
                    st.markdown(f"- **{month}:** {', '.join(events)}")

    elif view_mode == "Directory Cards":
        if not filtered:
            st.warning("No companies match your filters.")
        else:
            per_page = 9
            max_pages = max(1, (len(filtered) + per_page - 1) // per_page)
            st.session_state.dir_page = min(st.session_state.dir_page, max_pages - 1)
            chunk = filtered[st.session_state.dir_page * per_page : (st.session_state.dir_page + 1) * per_page]
            cols = st.columns(3)
            for idx, cname in enumerate(chunk):
                cd = COMPANY_DATABASE[cname]
                hubs = cd.get("india_presence", "India")
                hubs_disp = hubs if len(hubs) <= 44 else hubs[:42].rstrip() + "…"
                with cols[idx % 3]:
                    st.markdown(f"""
                    <div class="glass-card" style="min-height:175px;border-top:3px solid #38BDF8;">
                      <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:6px;">
                        <h4 style="margin:0;color:#38BDF8;">{esc(cname)}</h4>
                        <span class="status-chip">{esc(cd.get('primary_category'))}</span>
                      </div>
                      <div style="font-size:0.8rem;color:#94A3B8;margin:0.45rem 0;">
                        <b>HQ:</b> {esc(cd.get('headquarters'))}<br>
                        <b>Hubs:</b> {esc(hubs_disp)}
                      </div>
                      <div style="font-size:0.78rem;color:#CBD5E1;">
                        <b>Roles:</b> {', '.join(esc(r) for r in list((cd.get('roles') or {}).keys())[:2])}
                      </div>
                      <div style="margin-top:0.55rem;">
                        <a href="{esc(cd.get('official_career_url'))}" target="_blank" rel="noopener noreferrer" style="color:#38BDF8;font-size:0.82rem;font-weight:600;text-decoration:none;">Official Careers ↗</a>
                      </div>
                    </div>
                    """, unsafe_allow_html=True)
            pc1, pc2, pc3 = st.columns([1, 2, 1])
            with pc1:
                if st.button("◀ Previous", disabled=(st.session_state.dir_page == 0), use_container_width=True):
                    st.session_state.dir_page -= 1
                    st.rerun()
            with pc2:
                st.markdown(f"<div style='text-align:center;padding-top:0.45rem;color:#94A3B8;font-size:0.88rem;'>Page <b>{st.session_state.dir_page + 1}</b> of <b>{max_pages}</b> ({len(filtered)} companies)</div>", unsafe_allow_html=True)
            with pc3:
                if st.button("Next ▶", disabled=(st.session_state.dir_page >= max_pages - 1), use_container_width=True):
                    st.session_state.dir_page += 1
                    st.rerun()

    else:
        defaults = [c for c in ["Amazon", "Google", "Microsoft", "TCS"] if c in company_keys]
        picked = st.multiselect("Select up to 4 companies", company_keys, default=defaults, max_selections=4)
        if not picked:
            st.info("Pick at least one company to compare.")
        else:
            cols = st.columns(len(picked))
            for idx, cname in enumerate(picked):
                vm = get_company_comparison_view_model(cname, target_role=target_role_track)
                with cols[idx]:
                    portal_html = (
                        f'<a href="{esc(vm["careers_url"])}" target="_blank" rel="noopener noreferrer" style="color:#38BDF8;font-weight:600;text-decoration:none;">Official Portal ↗</a>'
                        if vm["careers_url"] else "Not listed"
                    )
                    st.markdown(textwrap.dedent(f"""
                    <div class="glass-card" style="border-top:3px solid #38BDF8;">
                      <h4 style="margin:0;color:#38BDF8;">{esc(vm['name'])}</h4>
                      <div style="font-size:0.74rem;color:#94A3B8;text-transform:uppercase;margin-bottom:0.6rem;">{esc(vm['category'])}</div>
                      <div style="font-size:0.82rem;line-height:1.7;color:#E2E8F0;">
                        <b>Track:</b> {esc(vm['role'])}<br>
                        <b>DSA Focus:</b> {esc(vm['dsa_intensity'])}<br>
                        <b>Core CS:</b> {' · '.join(esc(c) for c in vm['core_cs'][:3])}<br>
                        <b>Hubs:</b> {' · '.join(esc(h) for h in vm['major_hubs'][:3])}<br>
                        <b>Compensation:</b> {esc(vm['comp_range'])}<br>
                        {portal_html}
                      </div>
                    </div>
                    """), unsafe_allow_html=True)


# =============================================================================
# PAGE 8: PROFILE & SETTINGS
# =============================================================================

elif page == "👤 Profile & Settings":
    p1, p2 = st.columns([1, 1.8], gap="large")
    with p1:
        provider_label = {
            "github": "Signed in via GitHub OAuth",
            "email": "Signed in via Email & Password",
            "guest": "Guest Session (not persisted)",
        }.get(user.get("auth_provider", "email"), "Signed In")
        st.markdown(f"""
        <div class="glass-card" style="text-align:center;padding:1.6rem 1.1rem;">
          {avatar_html if user.get('profile_image') else '<div style="font-size:3.2rem;margin-bottom:0.3rem;">🎓</div>'}
          <h3 style="margin:0.2rem 0;">{esc(user.get('name', 'Candidate'))}</h3>
          <p style="color:#94A3B8;font-size:0.86rem;margin-bottom:0.6rem;">{esc(user_email)}</p>
          <span class="status-chip chip-ok">{esc(provider_label)}</span>
        </div>
        """, unsafe_allow_html=True)

        st.markdown("#### Integration Status")
        st.write(f"**Gemini AI:** `{ai_h.get('status')}` — {ai_h.get('message')}")
        st.write(f"**Judge0 CE:** `{jg_h.get('status')}` — {jg_h.get('message')}")

    with p2:
        st.markdown("#### Edit Candidate Profile")
        with st.form("profile_edit_form"):
            e_name = st.text_input("Full Name", value=user.get("name", ""))
            e_college = st.text_input("College / University", value=user.get("college", ""))
            ec1, ec2 = st.columns(2)
            with ec1:
                e_branch = st.text_input("Branch / Major", value=user.get("branch", "Computer Science & Engineering"))
            with ec2:
                grads = ["2025", "2026", "2027", "2028", "2029"]
                cur_g = user.get("grad_year", "2026")
                e_grad = st.selectbox("Graduation Year", grads, index=grads.index(cur_g) if cur_g in grads else 1)
            ec3, ec4 = st.columns(2)
            with ec3:
                cur_r = user.get("target_role", "SDE")
                e_role = st.selectbox("Target Role", ROLE_OPTIONS, index=ROLE_OPTIONS.index(cur_r) if cur_r in ROLE_OPTIONS else 0)
            with ec4:
                cur_c = target_company
                e_comp = st.selectbox("Target Company", company_keys, index=company_keys.index(cur_c) if cur_c in company_keys else 0)
            e_stack = st.text_area(
                "Technical Stack (comma-separated)",
                value=user.get("primary_stack", ""),
                placeholder="e.g. Python, Java, C++, SQL, Data Structures, OOP, DBMS, Operating Systems, PyTorch",
                height=90,
            )
            if st.form_submit_button("Save Profile", type="primary", use_container_width=True):
                new_profile = {
                    **user,
                    "name": e_name.strip() or user.get("name", "Candidate"),
                    "college": e_college.strip(),
                    "branch": e_branch.strip(),
                    "grad_year": e_grad,
                    "target_role": e_role,
                    "target_company": e_comp,
                    "primary_stack": e_stack.strip(),
                }
                if not is_guest:
                    db_row = update_user_profile(
                        user_email,
                        name=new_profile["name"],
                        college=new_profile["college"],
                        branch=new_profile["branch"],
                        grad_year=new_profile["grad_year"],
                        target_role=new_profile["target_role"],
                        target_company=new_profile["target_company"],
                        primary_stack=new_profile["primary_stack"],
                    )
                    st.session_state.user_profile = safe_profile(db_row) if db_row else new_profile
                else:
                    st.session_state.user_profile = new_profile
                st.session_state.selected_company = e_comp
                persist_state("selected_company", e_comp)
                st.success("Profile updated.")
                st.rerun()
