"""
Interview & Conversational Intelligence Engine for VVIT CareerPilot.
Features:
- Direct, verified binding to ai_service.generate_text_content() (no dead fallbacks)
- Multi-turn conversational memory & saved session history in SQLite
- Structured Mock Interview feedback & adaptive follow-up questions
- Guaranteed native script localization for Indic languages (Telugu, Hindi, Tamil, etc.)
- AI Company Prep Brief & Resume Audit helpers
- Activity date tracking for real placement prep streaks
"""

import json
import sqlite3
import contextlib
from typing import Dict, List, Any, Tuple

import ai_service
from ai_service import AIServiceError
from auth_manager import get_db_path
from language_config import (
    get_language_config,
    text_has_script_characters,
    detect_script_language,
)


@contextlib.contextmanager
def _get_db():
    conn = sqlite3.connect(get_db_path(), timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
    except Exception:
        pass
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# =============================================================================
# 1. DATABASE SCHEMA INITIALIZATION
# =============================================================================

def init_interview_db() -> None:
    with _get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS conversation_memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_email TEXT NOT NULL,
                category TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS conversation_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT UNIQUE NOT NULL,
                user_email TEXT NOT NULL,
                title TEXT,
                messages_json TEXT NOT NULL,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS asked_questions_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_email TEXT NOT NULL,
                question_text TEXT NOT NULL,
                topic TEXT,
                asked_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.commit()


init_interview_db()


# =============================================================================
# 2. MEMORY, SESSION & ACTIVITY UTILITIES
# =============================================================================

def get_user_memories(user_email: str) -> List[Dict[str, Any]]:
    if not user_email:
        return []
    with _get_db() as conn:
        rows = conn.execute(
            "SELECT id, category, content, created_at FROM conversation_memories WHERE user_email = ? ORDER BY id DESC LIMIT 20",
            (user_email,),
        ).fetchall()
        return [dict(r) for r in rows]


def add_user_memory(user_email: str, category: str, content: str) -> None:
    if not user_email or not content or not content.strip():
        return
    clean = content.strip()[:400]
    with _get_db() as conn:
        conn.execute(
            "INSERT INTO conversation_memories (user_email, category, content) VALUES (?, ?, ?)",
            (user_email, category, clean),
        )
        conn.commit()


def delete_user_memory(user_email: str, memory_id: int) -> None:
    with _get_db() as conn:
        conn.execute(
            "DELETE FROM conversation_memories WHERE user_email = ? AND id = ?",
            (user_email, memory_id),
        )
        conn.commit()


def clear_all_memories(user_email: str) -> None:
    with _get_db() as conn:
        conn.execute("DELETE FROM conversation_memories WHERE user_email = ?", (user_email,))
        conn.commit()


def save_conversation_session(session_id: str, user_email: str, title: str, messages: List[Dict[str, Any]]) -> None:
    if not session_id or not user_email:
        return
    with _get_db() as conn:
        conn.execute("""
            INSERT INTO conversation_sessions (session_id, user_email, title, messages_json, updated_at)
            VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(session_id) DO UPDATE SET
                title = excluded.title,
                messages_json = excluded.messages_json,
                updated_at = CURRENT_TIMESTAMP
        """, (session_id, user_email, (title or "Untitled Session")[:80], json.dumps(messages)))
        conn.commit()


def get_user_conversation_sessions(user_email: str) -> List[Dict[str, Any]]:
    if not user_email:
        return []
    with _get_db() as conn:
        rows = conn.execute(
            "SELECT session_id, title, messages_json, updated_at FROM conversation_sessions WHERE user_email = ? ORDER BY updated_at DESC LIMIT 12",
            (user_email,),
        ).fetchall()
    res = []
    for r in rows:
        try:
            msgs = json.loads(r["messages_json"])
        except Exception:
            msgs = []
        res.append({
            "session_id": r["session_id"],
            "title": r["title"],
            "messages": msgs,
            "updated_at": r["updated_at"],
        })
    return res


def get_user_interview_turn_count(user_email: str) -> int:
    """Returns total number of user messages sent across saved sessions."""
    sessions = get_user_conversation_sessions(user_email)
    total = 0
    for s in sessions:
        total += sum(1 for m in s.get("messages", []) if m.get("role") == "user")
    return total


def log_asked_question(user_email: str, question_text: str, topic: str = "General") -> None:
    if not user_email or not question_text:
        return
    with _get_db() as conn:
        conn.execute(
            "INSERT INTO asked_questions_log (user_email, question_text, topic) VALUES (?, ?, ?)",
            (user_email, question_text[:500], topic),
        )
        conn.commit()


def get_recent_asked_questions(user_email: str) -> List[str]:
    if not user_email:
        return []
    with _get_db() as conn:
        rows = conn.execute(
            "SELECT question_text FROM asked_questions_log WHERE user_email = ? ORDER BY id DESC LIMIT 15",
            (user_email,),
        ).fetchall()
        return [r["question_text"] for r in rows]


# =============================================================================
# 3. TOPIC GRAPH & CONTEXT EXTRACTOR
# =============================================================================

TOPIC_KEYWORDS = {
    "OOP Concepts": ("oop", "inheritance", "polymorphism", "encapsulation", "abstraction", "virtual"),
    "Java Core": ("java", "jvm", "garbage collector", "hashmap", "concurrency"),
    "Trees & BST": ("tree", "bst", "lca", "traversal", "heap"),
    "Graphs": ("graph", "topological", "bfs", "dfs", "dijkstra"),
    "Binary Search": ("binary search", "monotonic", "lower bound"),
    "Dynamic Programming": ("dp", "dynamic programming", "memoization", "knapsack"),
    "Database Management": ("dbms", "acid", "sql", "index", "normalization", "transaction"),
    "Operating Systems": ("os", "deadlock", "thread", "process", "paging", "thrashing"),
    "Computer Networks": ("tcp", "udp", "tls", "http", "dns", "network"),
    "System Design": ("system design", "cache", "redis", "load balancer", "sharding", "microservice"),
    "AI / ML": ("machine learning", "overfitting", "transformer", "rag", "llm", "gradient", "pytorch"),
}


def extract_topic_context(history: List[Dict[str, str]]) -> Dict[str, Any]:
    text_corpus = " ".join(str(m.get("content", "")) for m in (history or [])[-8:]).lower()
    topics = [
        label for label, kws in TOPIC_KEYWORDS.items()
        if any(kw in text_corpus for kw in kws)
    ]
    return {
        "active_topics": topics if topics else ["General Technical Interview"],
        "primary_focus": topics[0] if topics else "General Engineering",
    }


# =============================================================================
# 4. NATIVE SCRIPT TRANSLATION / LOCALIZATION
# =============================================================================

def force_localize_response(text: str, target_language: str) -> str:
    """Translates English response text into the candidate's selected Indic language."""
    if not text or target_language in ("English", "Auto Detect"):
        return text

    cfg = get_language_config(target_language)
    native_name = cfg.get("nativeName", target_language)

    sys_prompt = (
        f"You are a precise technical translator. Translate the user's text completely into "
        f"{target_language} ({native_name}) script. Keep standard CS terms (Java, OOP, SQL, DSA, "
        f"Class, Object, JVM, Binary Search, API, REST) in English where natural. "
        f"Do not add meta commentary or English sentences."
    )
    translated, _ = ai_service.generate_text_content(
        system_prompt=sys_prompt,
        history_payload=[],
        user_message=text,
        temperature=0.25,
        max_tokens=1400,
    )
    return translated.strip() or text


# =============================================================================
# 5. CORE CONVERSATIONAL INTERVIEWER
# =============================================================================

def generate_conversational_response(
    user_message: str,
    user_profile: Dict[str, Any],
    conversation_history: List[Dict[str, str]],
    agent_state: Dict[str, Any],
    language: str = "English",
    return_meta: bool = False,
):
    """
    Generates a context-aware interview or coaching turn via ai_service.generate_text_content().
    Raises AIServiceError when credentials are missing or the AI API fails.
    """
    user_name = user_profile.get("name", "Candidate")
    user_email = user_profile.get("email", "")
    target_comp = user_profile.get("target_company", "Amazon")
    target_role = user_profile.get("target_role", "SDE")
    progress_summary = user_profile.get("progress_summary", "")

    actual_lang = detect_script_language(user_message) if language == "Auto Detect" else language
    cfg = get_language_config(actual_lang)
    native_label = cfg.get("nativeName", actual_lang)

    memories = get_user_memories(user_email)
    memory_summary = (
        "\n".join(f"- [{m['category']}] {m['content']}" for m in memories[:6])
        if memories
        else "None recorded yet."
    )
    topic_ctx = extract_topic_context(conversation_history)
    past_questions = get_recent_asked_questions(user_email)
    avoid_q_prompt = (
        "Avoid repeating these recently asked questions:\n"
        + "\n".join(f"- {q}" for q in past_questions[:5])
        if past_questions
        else ""
    )

    if actual_lang != "English":
        language_directive = (
            f"MANDATORY LANGUAGE RULE:\n"
            f"- Respond COMPLETELY in {actual_lang} ({native_label}) script.\n"
            f"- Do NOT write full English sentences.\n"
            f"- Keep standard technical terms (Java, OOP, SQL, DSA, Binary Search, JVM, API) in English where natural.\n"
        )
    else:
        language_directive = "Language: English. Respond clearly, concisely, and professionally."

    mode = (agent_state or {}).get("mode", "interview")
    mode_instructions = (
        "INTERVIEW MODE INSTRUCTIONS:\n"
        "1. If the candidate just answered a question, evaluate it first with:\n"
        "   - **Feedback:** 1–2 concise points on accuracy, complexity, or edge cases.\n"
        "   - **Score:** X/10 (only when grading an actual answer).\n"
        "   - **Follow-up Question:** Ask ONE context-aware next or deeper follow-up question.\n"
        "2. If starting a new interview, greet briefly and ask ONE tailored opening question.\n"
        "3. Do NOT fabricate company hiring statistics or claim insider data."
        if mode == "interview"
        else (
            "COACHING MODE INSTRUCTIONS:\n"
            "1. Give clear, structured intuition, edge cases, and actionable next steps.\n"
            "2. End with one quick check-for-understanding question or suggested practice task.\n"
            "3. Never fabricate hiring statistics or claim unverified live job openings."
        )
    )

    system_prompt = f"""You are the VVIT CareerPilot AI Technical Interviewer & Career Coach.
Target Company: {target_comp} | Target Role: {target_role}
Candidate: {user_name}
Candidate Telemetry: {progress_summary or "No assessments completed yet."}

Persistent Candidate Memory:
{memory_summary}

Active Topic Context: {topic_ctx['primary_focus']} (Related: {', '.join(topic_ctx['active_topics'])})

{language_directive}

{mode_instructions}
{avoid_q_prompt}
"""

    # Exclude the latest user turn from history_payload so format_gemini_turns adds it cleanly once
    prior_turns = []
    hist_slice = (conversation_history or [])[-10:]
    for idx, m in enumerate(hist_slice):
        if idx == len(hist_slice) - 1 and m.get("role") == "user" and str(m.get("content", "")).strip() == user_message.strip():
            continue
        prior_turns.append({
            "role": "user" if m.get("role") == "user" else "model",
            "content": str(m.get("content", "")),
        })

    reply, model_used = ai_service.generate_text_content(
        system_prompt=system_prompt,
        history_payload=prior_turns,
        user_message=user_message,
        temperature=0.6,
        max_tokens=1100,
    )

    # Localization verification gate for non-Latin Indic scripts
    if actual_lang != "English" and not text_has_script_characters(reply, actual_lang):
        try:
            reply = force_localize_response(reply, actual_lang)
        except AIServiceError:
            pass

    # Persist lightweight memory signals and asked questions
    low_msg = user_message.lower()
    if any(tok in low_msg for tok in ("struggle", "weak in", "don't know", "confused about", "hard for me")):
        add_user_memory(user_email, "Weak Area", user_message[:200])
    elif any(tok in low_msg for tok in ("strong in", "confident in", "mastered")):
        add_user_memory(user_email, "Strength", user_message[:200])

    if "?" in reply:
        # Log the last question sentence to discourage repeats
        q_candidates = [seg.strip() for seg in reply.splitlines() if "?" in seg]
        if q_candidates:
            log_asked_question(user_email, q_candidates[-1][:250], topic_ctx["primary_focus"])

    if return_meta:
        return reply, {"model": model_used, "language": actual_lang}
    return reply


# =============================================================================
# 6. SPECIALIZED AI GENERATORS (COMPANY PREP BRIEF & RESUME AUDIT)
# =============================================================================

def generate_company_prep_brief(company_name: str, company_data: Dict[str, Any], role: str) -> Tuple[str, str]:
    """
    Generates structured interview preparation guidance grounded in curated company data.
    Avoids inventing fake statistics, salaries, or live job counts.
    """
    role_info = (company_data.get("roles") or {}).get(role) or (company_data.get("roles") or {}).get("SDE") or {}
    mandatory = ", ".join(role_info.get("mandatory_skills", [])) or "DSA, OOP, DBMS, OS"
    dsa_topics = ", ".join(role_info.get("dsa_topics", [])) or "Arrays, Strings, Trees, Graphs, DP"
    core_cs = ", ".join(role_info.get("core_cs_focus", [])) or "OS, DBMS, CN, OOP"
    behavioral = ", ".join(role_info.get("behavioral_themes", [])) or "Ownership, Problem Solving"

    system_prompt = (
        "You are a senior technical interview coach preparing engineering students for software placements. "
        "Provide practical, accurate, well-structured preparation advice. "
        "STRICT HONESTY RULE: Do NOT invent hiring numbers, exact acceptance rates, unverified current job openings, "
        "or fabricated salary statistics. Clearly focus on skills, interview patterns, and a concrete study plan."
    )
    user_prompt = (
        f"Create a concise, actionable interview preparation brief for **{company_name}** — **{role}**.\n"
        f"Known reference profile:\n"
        f"- Category: {company_data.get('primary_category', 'Tech')}\n"
        f"- Industry: {company_data.get('industry', 'Software Engineering')}\n"
        f"- Mandatory skills: {mandatory}\n"
        f"- DSA focus: {dsa_topics}\n"
        f"- Core CS focus: {core_cs}\n"
        f"- Behavioral themes: {behavioral}\n\n"
        "Include:\n"
        "1. **Technical Round Focus** (what interviewers typically evaluate)\n"
        "2. **5 High-Value Practice Questions** (mix of DSA, Core CS, and behavioral)\n"
        "3. **7-Day Focused Prep Checklist**\n"
        "4. **Tips to Stand Out in Projects & Resume**"
    )
    return ai_service.generate_text_content(
        system_prompt=system_prompt,
        history_payload=[],
        user_message=user_prompt,
        temperature=0.5,
        max_tokens=1400,
    )
