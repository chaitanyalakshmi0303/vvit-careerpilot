"""
Placement Readiness Calculation & Analytics Engine for VVIT CareerPilot.
Provides deterministic scoring, real database-backed activity streaks,
and dynamic action plans with zero fabricated baseline numbers.
"""

import re
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Any, Tuple, Optional

from auth_manager import get_db_path


def parse_pct(val: Any) -> int:
    if val is None:
        return 0
    digits = re.sub(r"[^\d]", "", str(val))
    return min(100, int(digits)) if digits else 0


_parse_pct = parse_pct


def get_db_user_problem_counts(user_email: str) -> Dict[str, int]:
    """Queries actual problem activity from user_problem_history in SQLite."""
    counts = {"SOLVED": 0, "ATTEMPTED": 0, "SKIPPED": 0}
    if not user_email:
        return counts
    try:
        conn = sqlite3.connect(get_db_path(), timeout=5)
        rows = conn.execute(
            "SELECT status, COUNT(*) FROM user_problem_history WHERE user_email = ? GROUP BY status",
            (user_email,),
        ).fetchall()
        for status, cnt in rows:
            if status in counts:
                counts[status] = cnt
        conn.close()
    except Exception:
        pass
    return counts


def calculate_user_streak(user_email: str) -> int:
    """Computes consecutive UTC activity days across interviews, coding judge, and OA attempts."""
    if not user_email:
        return 0
    active_dates = set()
    queries = (
        ("user_problem_history", "updated_at"),
        ("conversation_sessions", "updated_at"),
        ("oa_attempts", "created_at"),
    )
    try:
        conn = sqlite3.connect(get_db_path(), timeout=5)
        for table, col in queries:
            try:
                rows = conn.execute(
                    f"SELECT DISTINCT substr({col}, 1, 10) FROM {table} WHERE user_email = ?",
                    (user_email,),
                ).fetchall()
                for (d_str,) in rows:
                    if d_str:
                        active_dates.add(d_str)
            except Exception:
                continue
        conn.close()
    except Exception:
        return 0

    if not active_dates:
        return 0

    today = datetime.now(timezone.utc).date()
    cursor = today if today.isoformat() in active_dates else (today - timedelta(days=1))
    if cursor.isoformat() not in active_dates:
        return 0

    streak = 0
    while cursor.isoformat() in active_dates:
        streak += 1
        cursor -= timedelta(days=1)
    return streak


def calculate_dsa_readiness(dsa_tracker: Dict[str, Any], user_email: str = "") -> Tuple[int, int, Dict[str, Any]]:
    """
    Computes DSA Readiness strictly from real tracked progress & solved DB counts.
    Returns (0, 0, ...) when a user has not logged any practice yet.
    """
    db_counts = get_db_user_problem_counts(user_email)
    if not dsa_tracker:
        total_solved = db_counts["SOLVED"]
        score = min(100, int(round((total_solved / 50.0) * 100.0)))
        return score, total_solved, {"avg_accuracy": 0, "weakest": [], "total_solved": total_solved}

    active_accuracies = []
    total_solved_tracker = 0
    weakest_topics = []

    for topic, meta in dsa_tracker.items():
        solved = int(meta.get("solved", 0) or 0)
        acc = parse_pct(meta.get("accuracy", 0))
        total_solved_tracker += solved
        if solved > 0 or meta.get("status") in ("Learning", "Practicing"):
            active_accuracies.append(acc)
            if acc < 60:
                weakest_topics.append((topic, acc, meta.get("weak", "Core patterns")))

    total_solved = max(total_solved_tracker, db_counts["SOLVED"])
    if not active_accuracies and total_solved == 0:
        return 0, 0, {"avg_accuracy": 0, "weakest": [], "total_solved": 0}

    avg_accuracy = sum(active_accuracies) / max(len(active_accuracies), 1)
    volume_score = min(100.0, (total_solved / 50.0) * 100.0)
    score = int(round(0.70 * avg_accuracy + 0.30 * volume_score))
    weakest_sorted = sorted(weakest_topics, key=lambda x: x[1])
    return max(0, min(100, score)), total_solved, {
        "avg_accuracy": int(round(avg_accuracy)),
        "weakest": weakest_sorted[:3],
        "total_solved": total_solved,
    }


def calculate_core_cs_readiness(last_oa_scores: Optional[Dict[str, int]], dsa_tracker: Dict[str, Any]) -> int:
    """Returns Core CS readiness strictly from completed OA scores (0 if not yet assessed)."""
    if last_oa_scores and "cs" in last_oa_scores:
        return max(0, min(100, int(last_oa_scores["cs"])))
    return 0


def calculate_aiml_readiness(target_role: str, user_stack: str) -> Tuple[int, Dict[str, str]]:
    """Calculates AI/ML skill readiness strictly from the candidate's declared stack."""
    modules = {
        "Python Fundamentals": "NOT_STARTED",
        "NumPy & Vectorized Math": "NOT_STARTED",
        "Pandas & Data Wrangling": "NOT_STARTED",
        "Scikit-Learn & Classical ML": "NOT_STARTED",
        "Deep Learning (PyTorch/TF)": "NOT_STARTED",
        "Transformers & LLM / RAG": "NOT_STARTED",
        "Model Optimization & MLOps": "NOT_STARTED",
    }

    low_stack = (user_stack or "").lower()
    if "python" in low_stack:
        modules["Python Fundamentals"] = "COMPLETED"
    if "numpy" in low_stack:
        modules["NumPy & Vectorized Math"] = "COMPLETED"
    if "pandas" in low_stack:
        modules["Pandas & Data Wrangling"] = "COMPLETED"
    if "machine learning" in low_stack or "scikit" in low_stack:
        modules["Scikit-Learn & Classical ML"] = "COMPLETED"
    if "pytorch" in low_stack or "tensorflow" in low_stack or "deep learning" in low_stack:
        modules["Deep Learning (PyTorch/TF)"] = "COMPLETED"
    if "llm" in low_stack or "rag" in low_stack or "transformer" in low_stack or "nlp" in low_stack:
        modules["Transformers & LLM / RAG"] = "COMPLETED"
    if "mlops" in low_stack or "docker" in low_stack or "fastapi" in low_stack:
        modules["Model Optimization & MLOps"] = "IN_PROGRESS"

    completed = sum(1 for status in modules.values() if status == "COMPLETED")
    in_prog = sum(1 for status in modules.values() if status == "IN_PROGRESS")
    score = int(round(((completed * 1.0 + in_prog * 0.5) / len(modules)) * 100))
    return min(100, score), modules


def calculate_overall_readiness(metrics: Dict[str, int]) -> Tuple[int, str, str]:
    """Computes weighted overall readiness and returns (score, stage_label, color)."""
    weights = {
        "DSA": 0.25,
        "Core CS": 0.15,
        "SQL": 0.10,
        "AI/ML": 0.15,
        "Interview": 0.15,
        "OA": 0.10,
        "Resume": 0.10,
    }
    total = sum(metrics.get(k, 0) * w for k, w in weights.items())
    weight_sum = sum(weights.values())
    score = int(round(total / max(weight_sum, 0.01)))

    if score == 0:
        return 0, "Not Started", "#64748B"
    if score <= 30:
        return score, "Getting Started", "#94A3B8"
    if score <= 50:
        return score, "Building Foundation", "#F59E0B"
    if score <= 70:
        return score, "Developing Competency", "#38BDF8"
    if score <= 85:
        return score, "Interview Ready", "#34D399"
    return score, "Highly Prepared", "#A855F7"


def generate_dynamic_action_plan(
    dsa_info: Dict[str, Any],
    metrics: Dict[str, int],
    target_company: str,
    target_role: str,
) -> List[Dict[str, str]]:
    """Generates 4 priority-ranked daily tasks based on actual candidate telemetry."""
    plan = []

    weakest_dsa = dsa_info.get("weakest", [])
    if weakest_dsa:
        top = weakest_dsa[0]
        plan.append({
            "category": "DSA DRILL",
            "time": "60 mins",
            "task": f"Practice 2 problems on **{top[2]}** ({top[0]} — logged accuracy: {top[1]}%).",
            "action_tab": "Coding Judge & SQL Lab",
        })
    else:
        plan.append({
            "category": "DSA DRILL",
            "time": "45 mins",
            "task": f"Solve a medium problem in the **Coding Judge** (e.g., Binary Search or Sliding Window) for {target_company}.",
            "action_tab": "Coding Judge & SQL Lab",
        })

    if metrics.get("Resume", 0) == 0:
        plan.append({
            "category": "RESUME AUDIT",
            "time": "15 mins",
            "task": f"Upload your PDF resume to measure keyword alignment for **{target_company} ({target_role})**.",
            "action_tab": "Resume Placement Auditor",
        })
    elif metrics.get("Core CS", 0) <= metrics.get("SQL", 0):
        plan.append({
            "category": "CORE CS",
            "time": "35 mins",
            "task": "Attempt the **Timed OA Simulation** to benchmark OS, DBMS, CN, and OOP fundamentals.",
            "action_tab": "Timed OA Simulation",
        })
    else:
        plan.append({
            "category": "SQL LAB",
            "time": "25 mins",
            "task": "Complete the **JOIN / GROUP BY / Subquery** exercises inside the SQL Sandbox.",
            "action_tab": "Coding Judge & SQL Lab",
        })

    plan.append({
        "category": "MOCK INTERVIEW",
        "time": "30 mins",
        "task": f"Run a turn-by-turn **AI Mock Interview** for **{target_company} ({target_role})** (text or voice).",
        "action_tab": "AI Mock Interview",
    })

    plan.append({
        "category": "COMPANY PREP",
        "time": "20 mins",
        "task": f"Review role skills, interview stages, and official portal links for **{target_company}**.",
        "action_tab": "Company Intelligence",
    })

    return plan
