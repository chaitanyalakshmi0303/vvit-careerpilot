"""
VVIT CareerPilot - Secure Remote Online Judge Engine (Judge0 CE Integration)
Security Guarantee:
- NEVER executes arbitrary user-submitted code directly on the application server.
- Dispatches all Python, Java, C++, and JavaScript submissions to a sandboxed
  Judge0 CE REST API endpoint (public/RapidAPI/self-hosted).
- Zero mock or emulated test passes: empty code, compiler errors, runtime errors,
  TLEs, wrong answers, and unavailable judge endpoints are reported accurately.
"""

import re
import json
import time
import base64
import hashlib
import textwrap
from typing import Dict, List, Any, Tuple, Optional

import requests

from auth_manager import get_env_or_secret

TIME_LIMIT_SEC = 5
HTTP_TIMEOUT_SEC = 20

# Standard Judge0 CE language IDs
JUDGE0_LANGUAGE_IDS: Dict[str, int] = {
    "Python": 71,      # Python (3.8.1)
    "Java": 62,        # Java (OpenJDK 13.0.1)
    "C++": 54,         # C++ (GCC 9.2.0)
    "JavaScript": 63,  # JavaScript (Node.js 12.14.0)
}

DEFAULT_JUDGE0_URL = "https://ce.judge0.com"


# =============================================================================
# 1. JUDGE0 CONFIGURATION & HEALTH CHECK
# =============================================================================

def get_judge0_config() -> Dict[str, Any]:
    url = (get_env_or_secret("JUDGE0_API_URL", DEFAULT_JUDGE0_URL) or DEFAULT_JUDGE0_URL).rstrip("/")
    api_key = get_env_or_secret("JUDGE0_API_KEY", "")
    api_host = get_env_or_secret("JUDGE0_API_HOST", "")
    auth_token = get_env_or_secret("JUDGE0_AUTH_TOKEN", "")
    if "rapidapi.com" in url and not api_host:
        api_host = "judge0-ce.p.rapidapi.com"
    return {
        "url": url,
        "api_key": api_key,
        "api_host": api_host,
        "auth_token": auth_token,
        "is_rapidapi": "rapidapi.com" in url,
    }


def _judge0_headers(cfg: Dict[str, Any]) -> Dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if cfg["api_key"]:
        headers["X-RapidAPI-Key"] = cfg["api_key"]
    if cfg["api_host"]:
        headers["X-RapidAPI-Host"] = cfg["api_host"]
    if cfg["auth_token"]:
        headers["X-Auth-Token"] = cfg["auth_token"]
    return headers


def check_judge_health() -> Dict[str, Any]:
    """Checks reachability of the configured Judge0 CE sandbox endpoint."""
    cfg = get_judge0_config()
    if cfg["is_rapidapi"] and not cfg["api_key"]:
        return {
            "status": "MISSING_API_KEY",
            "url": cfg["url"],
            "message": "JUDGE0_API_KEY is missing for RapidAPI Judge0 CE. Configure JUDGE0_API_KEY in .env or Streamlit Secrets.",
        }
    try:
        t0 = time.time()
        res = requests.get(f"{cfg['url']}/languages", headers=_judge0_headers(cfg), timeout=8)
        ms = int((time.time() - t0) * 1000)
        if res.status_code == 200:
            return {
                "status": "READY",
                "url": cfg["url"],
                "latency_ms": ms,
                "message": f"Judge0 CE reachable at {cfg['url']} ({ms} ms).",
            }
        if res.status_code in (401, 403):
            return {
                "status": "AUTH_REQUIRED",
                "url": cfg["url"],
                "message": f"Judge0 endpoint ({cfg['url']}) rejected authentication (HTTP {res.status_code}). Configure JUDGE0_API_KEY or JUDGE0_AUTH_TOKEN.",
            }
        return {
            "status": "ERROR",
            "url": cfg["url"],
            "message": f"Judge0 endpoint returned HTTP {res.status_code}.",
        }
    except requests.exceptions.RequestException as exc:
        return {
            "status": "UNREACHABLE",
            "url": cfg["url"],
            "message": f"Cannot reach Judge0 endpoint ({type(exc).__name__}).",
        }


# =============================================================================
# 2. SOURCE CODE VALIDATOR & COMPARATOR
# =============================================================================

def compute_source_hash(code: str) -> str:
    return hashlib.sha256((code or "").encode("utf-8")).hexdigest()[:16]


def validate_source_code(code: str, language: str) -> Tuple[bool, str]:
    raw = (code or "").strip()
    if not raw:
        return False, "No Code Submitted: Editor is completely empty."

    cleaned = re.sub(r"//.*", "", raw)
    cleaned = re.sub(r"/\*[\s\S]*?\*/", "", cleaned)
    cleaned = re.sub(r"#.*", "", cleaned).strip()

    if not cleaned:
        return False, "No Code Submitted: Code contains only comments or whitespace."
    if len(cleaned) < 15:
        return False, "Incomplete Solution: Submitted code is too short to be executable."
    if re.fullmatch(r"class\s+Solution\s*\{\s*\}", cleaned):
        return False, "Incomplete Solution: class Solution has no method implementation."

    return True, "OK"


def normalize_output(val: Any) -> Any:
    if val is None:
        return None
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        if isinstance(val, float) and val.is_integer():
            return int(val)
        return val
    if isinstance(val, str):
        s = val.strip()
        if (s.startswith("[") and s.endswith("]")) or (s.startswith("{") and s.endswith("}")):
            try:
                return normalize_output(json.loads(s))
            except Exception:
                pass
        if s.lower() == "true":
            return True
        if s.lower() == "false":
            return False
        try:
            f = float(s)
            return int(f) if f.is_integer() else f
        except ValueError:
            return s
    if isinstance(val, (list, tuple)):
        return [normalize_output(x) for x in val]
    if isinstance(val, dict):
        return {str(k): normalize_output(v) for k, v in val.items()}
    return val


def compare_results(actual: Any, expected: Any, float_epsilon: float = 1e-5) -> bool:
    a_norm = normalize_output(actual)
    e_norm = normalize_output(expected)
    if isinstance(a_norm, bool) != isinstance(e_norm, bool):
        return False
    if a_norm is None or e_norm is None:
        return a_norm == e_norm
    if isinstance(e_norm, float) or isinstance(a_norm, float):
        try:
            return abs(float(a_norm) - float(e_norm)) <= float_epsilon
        except (ValueError, TypeError):
            return False
    if isinstance(e_norm, list) and isinstance(a_norm, list):
        if len(e_norm) != len(a_norm):
            return False
        return all(compare_results(a, e, float_epsilon) for a, e in zip(a_norm, e_norm))
    return a_norm == e_norm


def _build_judge_result(
    status: str,
    passed_count: int,
    total: int,
    error: Optional[str] = None,
    cases: Optional[List[Dict[str, Any]]] = None,
    runtime_ms: int = 0,
    source_hash: str = "",
) -> Dict[str, Any]:
    return {
        "status": status,
        "passed": (status == "Accepted"),
        "passed_count": passed_count,
        "total_count": total,
        "runtime_ms": runtime_ms,
        "error": error,
        "case_results": cases or [],
        "source_hash": source_hash,
        "evaluated_at": time.time(),
    }


# =============================================================================
# 3. LANGUAGE HARNESS BUILDERS (SAFE JSON IPC OVER STDIN/STDOUT)
# =============================================================================

def _build_python_harness(user_code: str, method_name: str) -> str:
    return (
        "import sys, json, time\n"
        "from typing import List, Dict, Optional, Tuple, Any\n\n"
        + user_code
        + f"""

def _cp_main():
    sol_cls = globals().get('Solution')
    if not sol_cls:
        print("__ERROR__Class 'Solution' was not defined.")
        return
    try:
        sol = sol_cls()
    except Exception as e:
        print("__ERROR__Failed to instantiate Solution(): " + str(e))
        return
    fn = getattr(sol, {json.dumps(method_name)}, None)
    if not fn:
        for attr in dir(sol):
            if not attr.startswith('_') and callable(getattr(sol, attr)):
                fn = getattr(sol, attr)
                break
    if not fn:
        print("__ERROR__No callable method named {method_name} found in Solution.")
        return
    cases = json.loads(sys.stdin.read() or "[]")
    reports = []
    for c in cases:
        t0 = time.perf_counter()
        try:
            res = fn(*c['args'])
            ms = int((time.perf_counter() - t0) * 1000)
            reports.append({{"actual": res, "error": None, "ms": ms}})
        except Exception as ex:
            reports.append({{"actual": None, "error": type(ex).__name__ + ": " + str(ex), "ms": 0}})
    print("__RESULT__" + json.dumps(reports))

_cp_main()
"""
    )


def _build_js_harness(user_code: str, method_name: str) -> str:
    return f"""
const fs = require('fs');
{user_code}

(function _cpMain() {{
    if (typeof Solution !== 'function') {{
        console.log("__ERROR__Class 'Solution' was not defined.");
        return;
    }}
    let sol;
    try {{
        sol = new Solution();
    }} catch (e) {{
        console.log("__ERROR__Failed to instantiate Solution: " + e.toString());
        return;
    }}
    let fn = sol[{json.dumps(method_name)}];
    if (typeof fn !== 'function') {{
        for (const k of Object.getOwnPropertyNames(Object.getPrototypeOf(sol))) {{
            if (k !== 'constructor' && typeof sol[k] === 'function') {{
                fn = sol[k];
                break;
            }}
        }}
    }}
    if (typeof fn !== 'function') {{
        console.log("__ERROR__No callable method found in class Solution.");
        return;
    }}
    const inputData = JSON.parse(fs.readFileSync(0, 'utf-8') || '[]');
    const reports = [];
    for (const c of inputData) {{
        const t0 = process.hrtime.bigint();
        try {{
            const res = fn.apply(sol, c.args);
            const ms = Number((process.hrtime.bigint() - t0) / 1000000n);
            reports.push({{ actual: res === undefined ? null : res, error: null, ms: ms }});
        }} catch (e) {{
            reports.push({{ actual: null, error: e.toString(), ms: 0 }});
        }}
    }}
    console.log("__RESULT__" + JSON.stringify(reports));
}})();
"""


def _build_java_harness(user_code: str, method_name: str) -> str:
    # Judge0 compiles single file Main.java; ensure Solution isn't declared `public class Solution`
    sanitized_user_code = re.sub(r"\bpublic\s+class\s+Solution\b", "class Solution", user_code)
    imports = "\n".join(line for line in sanitized_user_code.splitlines() if line.strip().startswith("import "))
    body = "\n".join(line for line in sanitized_user_code.splitlines() if not line.strip().startswith("import "))
    return f"""import java.io.*;
import java.lang.reflect.*;
import java.util.*;
{imports}

{body}

public class Main {{
    public static void main(String[] args) {{
        try {{
            Solution sol = new Solution();
            Class<?> cls = sol.getClass();
            Method target = null;
            for (Method m : cls.getDeclaredMethods()) {{
                if (m.getName().equals({json.dumps(method_name)})) {{
                    target = m;
                    break;
                }}
            }}
            if (target == null) {{
                for (Method m : cls.getDeclaredMethods()) {{
                    if (Modifier.isPublic(m.getModifiers()) && !m.isSynthetic()) {{
                        target = m;
                        break;
                    }}
                }}
            }}
            if (target == null) {{
                System.out.println("__ERROR__No accessible method found in class Solution.");
                return;
            }}
            target.setAccessible(true);

            BufferedReader reader = new BufferedReader(new InputStreamReader(System.in));
            StringBuilder sb = new StringBuilder();
            String line;
            while ((line = reader.readLine()) != null) sb.append(line).append("\\n");
            String[] lines = sb.toString().split("\\n");
            int nCases = Integer.parseInt(lines[0].trim());
            int cursor = 1;
            Class<?>[] pTypes = target.getParameterTypes();
            List<String> results = new ArrayList<>();

            for (int i = 0; i < nCases; i++) {{
                Object[] callArgs = new Object[pTypes.length];
                for (int p = 0; p < pTypes.length; p++) {{
                    String val = cursor < lines.length ? lines[cursor++] : "";
                    callArgs[p] = parseArg(val, pTypes[p]);
                }}
                try {{
                    long t0 = System.nanoTime();
                    Object r = target.invoke(sol, callArgs);
                    long ms = (System.nanoTime() - t0) / 1000000L;
                    results.add(String.format("{{\\"actual\\":%s,\\"error\\":null,\\"ms\\":%d}}", serialize(r), ms));
                }} catch (InvocationTargetException ite) {{
                    Throwable cause = ite.getCause() != null ? ite.getCause() : ite;
                    results.add(String.format("{{\\"actual\\":null,\\"error\\":\\"%s\\",\\"ms\\":0}}", escapeJson(cause.toString())));
                }} catch (Exception ex) {{
                    results.add(String.format("{{\\"actual\\":null,\\"error\\":\\"%s\\",\\"ms\\":0}}", escapeJson(ex.toString())));
                }}
            }}
            System.out.println("__RESULT__[" + String.join(",", results) + "]");
        }} catch (Throwable t) {{
            System.out.println("__ERROR__" + t.toString());
        }}
    }}

    private static Object parseArg(String raw, Class<?> t) {{
        if (t == int.class || t == Integer.class) return Integer.parseInt(raw.trim());
        if (t == long.class || t == Long.class) return Long.parseLong(raw.trim());
        if (t == boolean.class || t == Boolean.class) return Boolean.parseBoolean(raw.trim());
        if (t == String.class) {{
            return raw.replace("\\\\n", "\\n").replace("\\\\t", "\\t").replace("\\\\r", "\\r");
        }}
        if (t == int[].class) {{
            String clean = raw.trim();
            if (clean.isEmpty()) return new int[0];
            String[] sp = clean.split(",");
            int[] arr = new int[sp.length];
            for (int j = 0; j < sp.length; j++) arr[j] = Integer.parseInt(sp[j].trim());
            return arr;
        }}
        return raw;
    }}

    private static String serialize(Object o) {{
        if (o == null) return "null";
        if (o instanceof Boolean) return ((Boolean) o) ? "true" : "false";
        if (o instanceof int[]) {{
            int[] a = (int[]) o;
            StringBuilder b = new StringBuilder("[");
            for (int i = 0; i < a.length; i++) {{
                if (i > 0) b.append(",");
                b.append(a[i]);
            }}
            b.append("]");
            return b.toString();
        }}
        if (o instanceof String) return "\\"" + escapeJson((String) o) + "\\"";
        return o.toString();
    }}

    private static String escapeJson(String s) {{
        if (s == null) return "";
        return s.replace("\\\\", "\\\\\\\\").replace("\\"", "\\\\\\"").replace("\\n", " ").replace("\\r", "");
    }}
}}
"""


def _build_cpp_harness(user_code: str, method_name: str, arg_types: List[str], return_type: str) -> str:
    """Generates a line-based typed C++ main() driver matching the problem signature."""
    decls = []
    call_args = []
    for idx, atype in enumerate(arg_types):
        var = f"a{idx}"
        call_args.append(var)
        if atype == "int_array":
            decls.append(f"        vector<int> {var} = _parseIntArray(_readLine());")
        elif atype == "string":
            decls.append(f"        string {var} = _readLine();")
        elif atype == "bool":
            decls.append(f"        bool {var} = (_readLine() == \"true\");")
        else:
            decls.append(f"        int {var} = stoi(_readLine());")

    if return_type == "bool":
        fmt_expr = "cout << (res ? \"true\" : \"false\");"
    elif return_type == "int_array":
        fmt_expr = (
            "cout << \"[\"; "
            "for (size_t j = 0; j < res.size(); ++j) { if (j) cout << \",\"; cout << res[j]; } "
            "cout << \"]\";"
        )
    elif return_type == "string":
        fmt_expr = "cout << \"\\\"\" << _escapeJson(res) << \"\\\"\";"
    else:
        fmt_expr = "cout << res;"

    args_str = ", ".join(call_args)
    decls_str = "\n".join(decls)

    return f"""#include <algorithm>
#include <chrono>
#include <cmath>
#include <iostream>
#include <limits>
#include <map>
#include <queue>
#include <set>
#include <sstream>
#include <stack>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>
using namespace std;

{user_code}

static string _readLine() {{
    string line;
    getline(cin, line);
    if (!line.empty() && line.back() == '\\r') line.pop_back();
    return line;
}}

static vector<int> _parseIntArray(const string& s) {{
    vector<int> res;
    if (s.empty()) return res;
    stringstream ss(s);
    string tok;
    while (getline(ss, tok, ',')) {{
        if (!tok.empty()) res.push_back(stoi(tok));
    }}
    return res;
}}

static string _escapeJson(const string& s) {{
    string out;
    for (char c : s) {{
        if (c == '\\\\') out += "\\\\\\\\";
        else if (c == '\\"') out += "\\\\\\"";
        else if (c == '\\n') out += ' ';
        else if (c != '\\r') out += c;
    }}
    return out;
}}

int main() {{
    Solution sol;
    string nLine = _readLine();
    int nCases = nLine.empty() ? 0 : stoi(nLine);
    cout << "__RESULT__[";
    for (int i = 0; i < nCases; ++i) {{
        if (i > 0) cout << ",";
{decls_str}
        auto t0 = chrono::steady_clock::now();
        try {{
            auto res = sol.{method_name}({args_str});
            auto ms = chrono::duration_cast<chrono::milliseconds>(chrono::steady_clock::now() - t0).count();
            cout << "{{\\"actual\\":";
            {fmt_expr}
            cout << ",\\"error\\":null,\\"ms\\":" << ms << "}}";
        }} catch (const exception& ex) {{
            cout << "{{\\"actual\\":null,\\"error\\":\\"" << _escapeJson(ex.what()) << "\\",\\"ms\\":0}}";
        }} catch (...) {{
            cout << "{{\\"actual\\":null,\\"error\\":\\"Unknown C++ exception\\",\\"ms\\":0}}";
        }}
    }}
    cout << "]\\n";
    return 0;
}}
"""


def _infer_arg_types(suite: List[Dict[str, Any]]) -> List[str]:
    if not suite:
        return []
    sample_args = suite[0].get("args", ())
    types: List[str] = []
    for a in sample_args:
        if isinstance(a, bool):
            types.append("bool")
        elif isinstance(a, list):
            types.append("int_array")
        elif isinstance(a, str):
            types.append("string")
        else:
            types.append("int")
    return types


def _encode_line_stdin(suite: List[Dict[str, Any]]) -> str:
    """Encodes test cases into unambiguous line-delimited stdin for Java/C++."""
    lines = [str(len(suite))]
    for tc in suite:
        for arg in tc["args"]:
            if isinstance(arg, bool):
                lines.append("true" if arg else "false")
            elif isinstance(arg, list):
                lines.append(",".join(str(x) for x in arg))
            elif isinstance(arg, str):
                escaped = arg.replace("\r", "\\r").replace("\n", "\\n").replace("\t", "\\t")
                lines.append(escaped)
            else:
                lines.append(str(arg))
    return "\n".join(lines) + "\n"


def _b64_encode(text: str) -> str:
    return base64.b64encode((text or "").encode("utf-8")).decode("ascii")


def _b64_decode(data: Optional[str]) -> str:
    if not data:
        return ""
    try:
        return base64.b64decode(data.encode("ascii"), validate=False).decode("utf-8", errors="replace")
    except Exception:
        return str(data)


# =============================================================================
# 4. IPC OUTPUT PARSER
# =============================================================================

def parse_stdout_ipc(
    stdout: str,
    suite: List[Dict[str, Any]],
    n_visible: int,
    s_hash: str,
    stderr: str = "",
    judge_runtime_ms: int = 0,
) -> Dict[str, Any]:
    for line in (stdout or "").splitlines():
        if "__ERROR__" in line:
            return _build_judge_result(
                "Compilation Error", 0, len(suite),
                error=line.split("__ERROR__", 1)[1].strip(),
                source_hash=s_hash,
            )

        if "__RESULT__" in line:
            try:
                raw = line.split("__RESULT__", 1)[1].strip()
                reports = json.loads(raw)
                cases = []
                passed = 0
                first_err = None
                max_ms = 0

                for idx, tc in enumerate(suite):
                    is_hidden = idx >= n_visible
                    rep = reports[idx] if idx < len(reports) else {"actual": None, "error": "Missing test output", "ms": 0}
                    err = rep.get("error")
                    actual = rep.get("actual")
                    expected = tc["expected"]
                    max_ms = max(max_ms, int(rep.get("ms") or 0))

                    if err:
                        if not first_err:
                            first_err = err
                        cases.append({
                            "case_idx": idx + 1,
                            "input": "hidden" if is_hidden else str(tc["args"]),
                            "expected": "hidden" if is_hidden else str(expected),
                            "actual": None,
                            "passed": False,
                            "is_hidden": is_hidden,
                            "error": None if is_hidden else err,
                            "status": "Runtime Error",
                        })
                    else:
                        is_ok = compare_results(actual, expected)
                        if is_ok:
                            passed += 1
                        cases.append({
                            "case_idx": idx + 1,
                            "input": "hidden" if is_hidden else str(tc["args"]),
                            "expected": "hidden" if is_hidden else str(expected),
                            "actual": "hidden" if is_hidden else str(actual),
                            "passed": is_ok,
                            "is_hidden": is_hidden,
                            "error": None,
                            "status": "Passed" if is_ok else "Wrong Answer",
                        })

                if first_err:
                    status = "Runtime Error"
                elif passed == len(suite) and len(suite) > 0:
                    status = "Accepted"
                else:
                    status = "Wrong Answer"

                return _build_judge_result(
                    status, passed, len(suite),
                    error=first_err,
                    cases=cases,
                    runtime_ms=max_ms or judge_runtime_ms,
                    source_hash=s_hash,
                )
            except Exception as ex:
                return _build_judge_result(
                    "Judge Error", 0, len(suite),
                    error=f"Output parse error: {ex}",
                    source_hash=s_hash,
                )

    err_msg = (stderr or "").strip() or (stdout or "").strip() or "Execution completed without returning test results."
    return _build_judge_result("Runtime Error", 0, len(suite), error=err_msg[:1500], source_hash=s_hash)


# =============================================================================
# 5. JUDGE0 CE REMOTE SUBMISSION DISPATCHER
# =============================================================================

def _submit_to_judge0(
    language_id: int,
    source_code: str,
    stdin_text: str,
    suite: List[Dict[str, Any]],
    n_visible: int,
    s_hash: str,
) -> Dict[str, Any]:
    cfg = get_judge0_config()
    if cfg["is_rapidapi"] and not cfg["api_key"]:
        return _build_judge_result(
            "Judge Unavailable", 0, len(suite),
            error=(
                "Judge0 RapidAPI key is not configured. Set JUDGE0_API_KEY in your .env file "
                "or Streamlit Cloud Secrets (or point JUDGE0_API_URL to a self-hosted Judge0 CE instance)."
            ),
            source_hash=s_hash,
        )

    endpoint = f"{cfg['url']}/submissions?base64_encoded=true&wait=true"
    payload = {
        "language_id": language_id,
        "source_code": _b64_encode(source_code),
        "stdin": _b64_encode(stdin_text),
        "cpu_time_limit": float(TIME_LIMIT_SEC),
        "wall_time_limit": float(TIME_LIMIT_SEC + 5),
    }

    try:
        res = requests.post(
            endpoint,
            json=payload,
            headers=_judge0_headers(cfg),
            timeout=HTTP_TIMEOUT_SEC,
        )
    except requests.exceptions.RequestException as exc:
        return _build_judge_result(
            "Judge Unavailable", 0, len(suite),
            error=f"Could not connect to Judge0 CE sandbox at {cfg['url']} ({type(exc).__name__}).",
            source_hash=s_hash,
        )

    if res.status_code in (401, 403):
        return _build_judge_result(
            "Judge Unavailable", 0, len(suite),
            error=(
                f"Judge0 CE endpoint ({cfg['url']}) rejected authentication (HTTP {res.status_code}). "
                "Configure JUDGE0_API_KEY (RapidAPI) or JUDGE0_AUTH_TOKEN (self-hosted)."
            ),
            source_hash=s_hash,
        )
    if res.status_code == 429:
        return _build_judge_result(
            "Judge Unavailable", 0, len(suite),
            error="Judge0 CE rate limit reached (HTTP 429). Please wait a moment and retry, or configure your own Judge0 API key.",
            source_hash=s_hash,
        )
    if not res.ok:
        return _build_judge_result(
            "Judge Error", 0, len(suite),
            error=f"Judge0 CE returned HTTP {res.status_code}: {res.text[:300]}",
            source_hash=s_hash,
        )

    try:
        data = res.json()
    except ValueError:
        return _build_judge_result(
            "Judge Error", 0, len(suite),
            error="Judge0 CE returned invalid JSON.",
            source_hash=s_hash,
        )

    # Decode base64 fields safely
    stdout = _b64_decode(data.get("stdout"))
    stderr = _b64_decode(data.get("stderr"))
    compile_output = _b64_decode(data.get("compile_output"))
    message = _b64_decode(data.get("message"))
    status_obj = data.get("status") or {}
    status_id = int(status_obj.get("id") or 0)
    status_desc = str(status_obj.get("description") or "Unknown")

    runtime_sec = data.get("time")
    try:
        runtime_ms = int(round(float(runtime_sec) * 1000)) if runtime_sec is not None else 0
    except (ValueError, TypeError):
        runtime_ms = 0

    if status_id == 6:  # Compilation Error
        return _build_judge_result(
            "Compilation Error", 0, len(suite),
            error=(compile_output or stderr or message or status_desc).strip()[:2000],
            runtime_ms=runtime_ms,
            source_hash=s_hash,
        )
    if status_id == 5:  # Time Limit Exceeded
        return _build_judge_result(
            "Time Limit Exceeded", 0, len(suite),
            error=f"Execution exceeded the {TIME_LIMIT_SEC}s CPU time limit.",
            runtime_ms=runtime_ms,
            source_hash=s_hash,
        )
    if status_id in (7, 8, 9, 10, 11, 12):  # Runtime Errors
        return _build_judge_result(
            "Runtime Error", 0, len(suite),
            error=(stderr or compile_output or message or status_desc).strip()[:2000],
            runtime_ms=runtime_ms,
            source_hash=s_hash,
        )
    if status_id in (13, 14):  # Internal / Exec Format Error
        return _build_judge_result(
            "Judge Error", 0, len(suite),
            error=f"{status_desc}: {(message or stderr).strip()[:500]}",
            runtime_ms=runtime_ms,
            source_hash=s_hash,
        )

    return parse_stdout_ipc(stdout, suite, n_visible, s_hash, stderr=stderr, judge_runtime_ms=runtime_ms)


# =============================================================================
# 6. MASTER DISPATCHER
# =============================================================================

def execute_online_assessment_submission(
    language: str,
    code_str: str,
    question_obj: Dict[str, Any],
    run_hidden: bool = False,
) -> Dict[str, Any]:
    """
    Secure remote judging pipeline via Judge0 CE:
    1. Rejects empty, whitespace-only, comment-only, or stub skeletons.
    2. Wraps user code in a language-specific typed test harness.
    3. Submits base64-encoded payload to sandboxed Judge0 CE endpoint.
    4. Evaluates outputs strictly against sample/hidden test cases.
    """
    s_hash = compute_source_hash(code_str)
    samples = question_obj.get("sample_tests", [])
    hidden = question_obj.get("hidden_tests", []) if run_hidden else []
    suite = samples + hidden
    total = len(suite)

    is_valid, validation_msg = validate_source_code(code_str, language)
    if not is_valid:
        cases = [{
            "case_idx": idx + 1,
            "input": "hidden" if idx >= len(samples) else str(tc["args"]),
            "expected": "hidden" if idx >= len(samples) else str(tc["expected"]),
            "actual": None,
            "passed": False,
            "is_hidden": (idx >= len(samples)),
            "error": validation_msg,
            "status": "No Code",
        } for idx, tc in enumerate(suite)]
        return _build_judge_result("No Code Submitted", 0, total, error=validation_msg, cases=cases, source_hash=s_hash)

    lang_id = JUDGE0_LANGUAGE_IDS.get(language)
    if not lang_id:
        return _build_judge_result(
            "Unsupported Language", 0, total,
            error=f"Language '{language}' is not supported by the judge.",
            source_hash=s_hash,
        )

    method_name = question_obj.get("method_name", "solve")
    return_type = question_obj.get("return_type", "int")
    arg_types = question_obj.get("arg_types") or _infer_arg_types(suite)

    if language == "Python":
        wrapped_code = _build_python_harness(code_str, method_name)
        stdin_text = json.dumps([{"args": list(tc["args"])} for tc in suite])
    elif language == "JavaScript":
        wrapped_code = _build_js_harness(code_str, method_name)
        stdin_text = json.dumps([{"args": list(tc["args"])} for tc in suite])
    elif language == "Java":
        wrapped_code = _build_java_harness(code_str, method_name)
        stdin_text = _encode_line_stdin(suite)
    elif language == "C++":
        wrapped_code = _build_cpp_harness(code_str, method_name, arg_types, return_type)
        stdin_text = _encode_line_stdin(suite)
    else:
        return _build_judge_result("Unsupported Language", 0, total, error=f"No harness for {language}.", source_hash=s_hash)

    return _submit_to_judge0(lang_id, wrapped_code, stdin_text, suite, len(samples), s_hash)
