"""
Dynamic Assessment & Multi-Section Placement Engine for VVIT CareerPilot.
- Delegates ALL code execution to the secure remote Judge0 CE pipeline
  in online_judge_engine.py (ZERO server-side arbitrary code execution,
  ZERO fake/emulated test passes).
- Expanded, verified DSA, SQL, Core CS MCQ, and Role Technical banks.
- Persistent anti-repetition history & OA attempt logging in SQLite.
- Safe in-memory read-only SQLite authorizer for SQL sandbox tasks.
"""

import re
import random
import sqlite3
import contextlib
from typing import Dict, List, Any, Optional

from auth_manager import get_db_path
from online_judge_engine import execute_online_assessment_submission, _build_judge_result


def _get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(get_db_path(), timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
    except Exception:
        pass
    return conn


@contextlib.contextmanager
def db_conn():
    conn = _get_db()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_assessment_tables() -> None:
    with db_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_problem_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_email TEXT NOT NULL,
                problem_id TEXT NOT NULL,
                status TEXT NOT NULL,
                company TEXT,
                topic TEXT,
                difficulty TEXT,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(user_email, problem_id) ON CONFLICT REPLACE
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_uph_user ON user_problem_history(user_email, status);")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS oa_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_email TEXT NOT NULL,
                company TEXT,
                role TEXT,
                coding_pct INTEGER DEFAULT 0,
                cs_pct INTEGER DEFAULT 0,
                sql_pct INTEGER DEFAULT 0,
                role_pct INTEGER DEFAULT 0,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)


init_assessment_tables()


# =============================================================================
# 1. VERIFIED DSA QUESTION REGISTRY (6 Problems, 4 Languages Each)
# =============================================================================

DSA_QUESTION_REGISTRY: List[Dict[str, Any]] = [
    {
        "id": "dsa_bs_001",
        "title": "Distributed Task Worker Bandwidth Allocation",
        "topic": "Binary Search",
        "subtopic": "Binary Search on Answer",
        "pattern": "Binary Search on Monotonic Answer",
        "difficulty": "Medium",
        "method_name": "minBandwidth",
        "arg_types": ["int_array", "int"],
        "return_type": "int",
        "companyTags": ["Amazon", "Google", "Microsoft", "Flipkart", "AMD"],
        "description": (
            "A cloud batch queue has `n` workloads stored in an array `piles`, where `piles[i]` represents workload units.\n"
            "You are provisioned a dedicated processing window of `h` hours.\n"
            "Each hour a worker processes up to `k` units from one pile (taking `ceil(pile / k)` hours for that pile).\n"
            "Return the minimum integer processing bandwidth `k` required to clear all workloads within `h` hours."
        ),
        "constraints": "1 <= piles.length <= 10^4\npiles.length <= h <= 10^9\n1 <= piles[i] <= 10^9",
        "examples": [
            {"input": "piles = [3, 6, 7, 11], h = 8", "output": "4", "explanation": "Hours spent = 1 + 2 + 2 + 3 = 8."},
            {"input": "piles = [30, 11, 23, 4, 20], h = 5", "output": "30", "explanation": "Each pile takes 1 hr = 5 hrs total."},
        ],
        "starter_templates": {
            "Python": "class Solution:\n    def minBandwidth(self, piles: list[int], h: int) -> int:\n        # Write your solution here\n        return 0\n",
            "Java": "class Solution {\n    public int minBandwidth(int[] piles, int h) {\n        // Write your solution here\n        return 0;\n    }\n}\n",
            "C++": "class Solution {\npublic:\n    int minBandwidth(vector<int>& piles, int h) {\n        // Write your solution here\n        return 0;\n    }\n};\n",
            "JavaScript": "class Solution {\n    minBandwidth(piles, h) {\n        // Write your solution here\n        return 0;\n    }\n}\n",
        },
        "sample_tests": [
            {"args": ([3, 6, 7, 11], 8), "expected": 4},
            {"args": ([30, 11, 23, 4, 20], 5), "expected": 30},
        ],
        "hidden_tests": [
            {"args": ([30, 11, 23, 4, 20], 6), "expected": 23},
            {"args": ([312884470], 312884469), "expected": 2},
            {"args": ([1, 1, 999999999], 10), "expected": 125000000},
            {"args": ([5], 5), "expected": 1},
            {"args": ([5, 5, 5], 3), "expected": 5},
        ],
    },
    {
        "id": "dsa_sw_002",
        "title": "Real-Time Telemetry Stream Audit",
        "topic": "Strings",
        "subtopic": "Sliding Window",
        "pattern": "Dynamic Expanding Window",
        "difficulty": "Medium",
        "method_name": "solve",
        "arg_types": ["string"],
        "return_type": "int",
        "companyTags": ["Amazon", "Meta", "Adobe", "TCS"],
        "description": (
            "An edge telemetry gateway receives a continuous stream of sensor event characters represented as string `s`.\n"
            "Return the length of the longest contiguous substring with all unique characters."
        ),
        "constraints": "0 <= s.length <= 5 * 10^4\n`s` consists of printable ASCII characters.",
        "examples": [
            {"input": "s = 'abcabcbb'", "output": "3", "explanation": "Longest unique window is 'abc' (length 3)."},
            {"input": "s = 'bbbbb'", "output": "1", "explanation": "Longest unique window is 'b' (length 1)."},
        ],
        "starter_templates": {
            "Python": "class Solution:\n    def solve(self, s: str) -> int:\n        # Write your solution here\n        return 0\n",
            "Java": "class Solution {\n    public int solve(String s) {\n        // Write your solution here\n        return 0;\n    }\n}\n",
            "C++": "class Solution {\npublic:\n    int solve(string s) {\n        // Write your solution here\n        return 0;\n    }\n};\n",
            "JavaScript": "class Solution {\n    solve(s) {\n        // Write your solution here\n        return 0;\n    }\n}\n",
        },
        "sample_tests": [
            {"args": ("abcabcbb",), "expected": 3},
            {"args": ("bbbbb",), "expected": 1},
        ],
        "hidden_tests": [
            {"args": ("pwwkew",), "expected": 3},
            {"args": ("",), "expected": 0},
            {"args": ("dvdf",), "expected": 3},
            {"args": ("abba",), "expected": 2},
            {"args": (" ",), "expected": 1},
        ],
    },
    {
        "id": "dsa_hm_003",
        "title": "Two-Sum Transaction Pair Lookup",
        "topic": "Arrays & Hashing",
        "subtopic": "Hash Map Lookup",
        "pattern": "Complement Hashing",
        "difficulty": "Easy",
        "method_name": "twoSum",
        "arg_types": ["int_array", "int"],
        "return_type": "int_array",
        "companyTags": ["Google", "Amazon", "Infosys", "TCS", "Microsoft"],
        "description": (
            "Given an integer array `nums` of transaction values and an integer `target`, "
            "return the indices `[i, j]` (`i < j`) of the two distinct elements that add up to `target`.\n"
            "Assume exactly one valid solution exists."
        ),
        "constraints": "2 <= nums.length <= 10^4\n-10^9 <= nums[i], target <= 10^9",
        "examples": [
            {"input": "nums = [2, 7, 11, 15], target = 9", "output": "[0, 1]", "explanation": "nums[0] + nums[1] = 2 + 7 = 9."},
            {"input": "nums = [3, 2, 4], target = 6", "output": "[1, 2]", "explanation": "nums[1] + nums[2] = 2 + 4 = 6."},
        ],
        "starter_templates": {
            "Python": "class Solution:\n    def twoSum(self, nums: list[int], target: int) -> list[int]:\n        # Write your solution here\n        return []\n",
            "Java": "class Solution {\n    public int[] twoSum(int[] nums, int target) {\n        // Write your solution here\n        return new int[]{};\n    }\n}\n",
            "C++": "class Solution {\npublic:\n    vector<int> twoSum(vector<int>& nums, int target) {\n        // Write your solution here\n        return {};\n    }\n};\n",
            "JavaScript": "class Solution {\n    twoSum(nums, target) {\n        // Write your solution here\n        return [];\n    }\n}\n",
        },
        "sample_tests": [
            {"args": ([2, 7, 11, 15], 9), "expected": [0, 1]},
            {"args": ([3, 2, 4], 6), "expected": [1, 2]},
        ],
        "hidden_tests": [
            {"args": ([3, 3], 6), "expected": [0, 1]},
            {"args": ([-1, -2, -3, -4, -5], -8), "expected": [2, 4]},
            {"args": ([0, 4, 3, 0], 0), "expected": [0, 3]},
        ],
    },
    {
        "id": "dsa_st_004",
        "title": "Valid Bracket Configuration Check",
        "topic": "Stacks",
        "subtopic": "Balanced Parentheses",
        "pattern": "LIFO Matching Stack",
        "difficulty": "Easy",
        "method_name": "isValid",
        "arg_types": ["string"],
        "return_type": "bool",
        "companyTags": ["Microsoft", "Flipkart", "Wipro", "Zoho Corporation"],
        "description": (
            "Given a configuration string `s` containing only `(`, `)`, `{`, `}`, `[` and `]`, "
            "determine whether the brackets are properly nested and matched."
        ),
        "constraints": "1 <= s.length <= 10^4\n`s` consists only of parentheses characters.",
        "examples": [
            {"input": "s = '()[]{}'", "output": "true", "explanation": "Every opening bracket matches in order."},
            {"input": "s = '(]'", "output": "false", "explanation": "Mismatched bracket types."},
        ],
        "starter_templates": {
            "Python": "class Solution:\n    def isValid(self, s: str) -> bool:\n        # Write your solution here\n        return False\n",
            "Java": "class Solution {\n    public boolean isValid(String s) {\n        // Write your solution here\n        return false;\n    }\n}\n",
            "C++": "class Solution {\npublic:\n    bool isValid(string s) {\n        // Write your solution here\n        return false;\n    }\n};\n",
            "JavaScript": "class Solution {\n    isValid(s) {\n        // Write your solution here\n        return false;\n    }\n}\n",
        },
        "sample_tests": [
            {"args": ("()[]{}",), "expected": True},
            {"args": ("(]",), "expected": False},
        ],
        "hidden_tests": [
            {"args": ("({[]})",), "expected": True},
            {"args": ("([)]",), "expected": False},
            {"args": ("(((",), "expected": False},
            {"args": ("}",), "expected": False},
        ],
    },
    {
        "id": "dsa_dp_005",
        "title": "Maximum Contiguous Server Load Window",
        "topic": "Dynamic Programming",
        "subtopic": "Kadane's Algorithm",
        "pattern": "1D Running Optimum",
        "difficulty": "Medium",
        "method_name": "maxSubArray",
        "arg_types": ["int_array"],
        "return_type": "int",
        "companyTags": ["Amazon", "Google", "PhonePe", "Razorpay", "Goldman Sachs"],
        "description": (
            "Given an integer array `nums` representing net load delta per minute, "
            "find the contiguous non-empty subarray with the largest sum and return its sum."
        ),
        "constraints": "1 <= nums.length <= 10^5\n-10^4 <= nums[i] <= 10^4",
        "examples": [
            {"input": "nums = [-2, 1, -3, 4, -1, 2, 1, -5, 4]", "output": "6", "explanation": "Subarray [4, -1, 2, 1] sums to 6."},
            {"input": "nums = [1]", "output": "1", "explanation": "Single element subarray."},
        ],
        "starter_templates": {
            "Python": "class Solution:\n    def maxSubArray(self, nums: list[int]) -> int:\n        # Write your solution here\n        return 0\n",
            "Java": "class Solution {\n    public int maxSubArray(int[] nums) {\n        // Write your solution here\n        return 0;\n    }\n}\n",
            "C++": "class Solution {\npublic:\n    int maxSubArray(vector<int>& nums) {\n        // Write your solution here\n        return 0;\n    }\n};\n",
            "JavaScript": "class Solution {\n    maxSubArray(nums) {\n        // Write your solution here\n        return 0;\n    }\n}\n",
        },
        "sample_tests": [
            {"args": ([-2, 1, -3, 4, -1, 2, 1, -5, 4],), "expected": 6},
            {"args": ([1],), "expected": 1},
        ],
        "hidden_tests": [
            {"args": ([5, 4, -1, 7, 8],), "expected": 23},
            {"args": ([-3, -1, -2],), "expected": -1},
            {"args": ([0, -2, 3, -1, 2],), "expected": 4},
        ],
    },
    {
        "id": "dsa_bs_006",
        "title": "Binary Search in Sorted Latency Log",
        "topic": "Binary Search",
        "subtopic": "Classic Search",
        "pattern": "Sorted Half Elimination",
        "difficulty": "Easy",
        "method_name": "search",
        "arg_types": ["int_array", "int"],
        "return_type": "int",
        "companyTags": ["TCS", "Infosys", "Cognizant", "Accenture", "Adobe"],
        "description": (
            "Given a strictly ascending array `nums` of latency measurements in milliseconds and a `target` value, "
            "return the 0-based index of `target` in `nums`, or `-1` if it does not exist.\n"
            "Your solution should run in O(log n) time."
        ),
        "constraints": "1 <= nums.length <= 10^4\n-10^4 < nums[i], target < 10^4",
        "examples": [
            {"input": "nums = [-1, 0, 3, 5, 9, 12], target = 9", "output": "4", "explanation": "9 is located at index 4."},
            {"input": "nums = [-1, 0, 3, 5, 9, 12], target = 2", "output": "-1", "explanation": "2 is not present."},
        ],
        "starter_templates": {
            "Python": "class Solution:\n    def search(self, nums: list[int], target: int) -> int:\n        # Write your solution here\n        return -1\n",
            "Java": "class Solution {\n    public int search(int[] nums, int target) {\n        // Write your solution here\n        return -1;\n    }\n}\n",
            "C++": "class Solution {\npublic:\n    int search(vector<int>& nums, int target) {\n        // Write your solution here\n        return -1;\n    }\n};\n",
            "JavaScript": "class Solution {\n    search(nums, target) {\n        // Write your solution here\n        return -1;\n    }\n}\n",
        },
        "sample_tests": [
            {"args": ([-1, 0, 3, 5, 9, 12], 9), "expected": 4},
            {"args": ([-1, 0, 3, 5, 9, 12], 2), "expected": -1},
        ],
        "hidden_tests": [
            {"args": ([5], 5), "expected": 0},
            {"args": ([5], -5), "expected": -1},
            {"args": ([1, 3, 5, 7, 9], 1), "expected": 0},
            {"args": ([1, 3, 5, 7, 9], 9), "expected": 4},
        ],
    },
]

for _p in DSA_QUESTION_REGISTRY:
    _p["test_cases"] = _p["sample_tests"]
    _p["hidden_test_cases"] = _p["hidden_tests"]

TAXONOMY_QUESTION_BANK = DSA_QUESTION_REGISTRY


# =============================================================================
# 2. CORE CS MCQ BANK (8 Questions — 2 Each for OS, CN, DBMS, OOP)
# =============================================================================

CS_MCQ_BANK: List[Dict[str, Any]] = [
    {
        "id": "mcq_os_01",
        "category": "Operating Systems",
        "question": "What is the primary operational cause of thrashing in virtual memory management systems?",
        "options": [
            "A) High CPU utilization causing system clock drift",
            "B) Processes spending more time swapping pages in/out of secondary storage than executing instructions",
            "C) Deadlock between parent and child processes sharing virtual address space",
            "D) External memory fragmentation caused by buddy allocation failure",
        ],
        "answer": "B) Processes spending more time swapping pages in/out of secondary storage than executing instructions",
        "explanation": "Thrashing occurs when total working sets exceed physical memory, forcing continuous paging.",
    },
    {
        "id": "mcq_os_02",
        "category": "Operating Systems",
        "question": "Which of the following is NOT one of Coffman's four necessary conditions for deadlock?",
        "options": [
            "A) Mutual Exclusion",
            "B) Hold and Wait",
            "C) Preemption",
            "D) Circular Wait",
        ],
        "answer": "C) Preemption",
        "explanation": "Deadlock requires NO preemption. Allowing preemption breaks deadlock.",
    },
    {
        "id": "mcq_cn_01",
        "category": "Computer Networks",
        "question": "During a TLS 1.3 cryptographic handshake, which key-exchange mechanism guarantees Forward Secrecy?",
        "options": [
            "A) RSA public key exchange without ephemeral parameters",
            "B) Ephemeral Elliptic Curve Diffie-Hellman (ECDHE)",
            "C) Static pre-shared master keys embedded in digital certificates",
            "D) CBC mode symmetric block cipher initialization",
        ],
        "answer": "B) Ephemeral Elliptic Curve Diffie-Hellman (ECDHE)",
        "explanation": "ECDHE generates fresh ephemeral keys per session so compromising a long-term key doesn't decrypt past traffic.",
    },
    {
        "id": "mcq_cn_02",
        "category": "Computer Networks",
        "question": "Which transport-layer mechanism does TCP use to prevent a fast sender from overwhelming a slow receiver's buffer?",
        "options": [
            "A) DNS Caching",
            "B) Sliding Window Flow Control (Advertised Window)",
            "C) ARP Resolution",
            "D) ICMP Time Exceeded",
        ],
        "answer": "B) Sliding Window Flow Control (Advertised Window)",
        "explanation": "The receiver advertises its available receive window (`rwnd`) in TCP headers to throttle the sender.",
    },
    {
        "id": "mcq_dbms_01",
        "category": "DBMS",
        "question": "In ANSI SQL transaction isolation levels, which level prevents Non-Repeatable Reads but can still allow Phantom Reads?",
        "options": [
            "A) Read Uncommitted",
            "B) Read Committed",
            "C) Repeatable Read",
            "D) Serializable",
        ],
        "answer": "C) Repeatable Read",
        "explanation": "Repeatable Read locks/snapshots selected rows against updates, though newly inserted matching rows may appear in some implementations.",
    },
    {
        "id": "mcq_dbms_02",
        "category": "DBMS",
        "question": "Why are B+ Trees generally preferred over hash indexes for relational database range queries?",
        "options": [
            "A) B+ Trees store all rows in sorted order inside linked leaf nodes for efficient range scans",
            "B) Hash indexes cannot store integer keys",
            "C) B+ Trees guarantee O(1) point lookups",
            "D) Hash indexes require write-ahead logging disabled",
        ],
        "answer": "A) B+ Trees store all rows in sorted order inside linked leaf nodes for efficient range scans",
        "explanation": "Linked sorted leaves make `BETWEEN`, `<`, `>`, and `ORDER BY` scans fast on disk.",
    },
    {
        "id": "mcq_oop_01",
        "category": "OOP & Clean Code",
        "question": "In C++, what happens if a base class destructor is NOT declared `virtual` when deleting a derived object through a base pointer?",
        "options": [
            "A) A compile-time error is thrown by the vtable generator",
            "B) Undefined behavior occurs and derived class resources may leak because the derived destructor isn't invoked",
            "C) Both constructors run in reverse order",
            "D) The OS automatically calls the derived destructor",
        ],
        "answer": "B) Undefined behavior occurs and derived class resources may leak because the derived destructor isn't invoked",
        "explanation": "Without dynamic dispatch on the destructor, only the base destructor is invoked.",
    },
    {
        "id": "mcq_oop_02",
        "category": "OOP & Clean Code",
        "question": "Which SOLID principle states that high-level modules should depend on abstractions rather than concrete low-level implementations?",
        "options": [
            "A) Single Responsibility Principle",
            "B) Open/Closed Principle",
            "C) Interface Segregation Principle",
            "D) Dependency Inversion Principle",
        ],
        "answer": "D) Dependency Inversion Principle",
        "explanation": "DIP decouples policy modules from concrete infrastructure via interfaces.",
    },
]


# =============================================================================
# 3. SQL SANDBOX BANK (3 Verified Tasks)
# =============================================================================

_EMP_SCHEMA = "CREATE TABLE Employee (id INT, salary INT, departmentId INT);"
_DEPT_SCHEMA = "CREATE TABLE Department (id INT, name TEXT);"
_ORDERS_SCHEMA = "CREATE TABLE Orders (id INT, customer_id INT, amount INT);"

SQL_QUESTION_BANK: List[Dict[str, Any]] = [
    {
        "id": "sql_01",
        "title": "Second Highest Distinct Salary",
        "difficulty": "Medium",
        "schema": "Employee (id INT, salary INT, departmentId INT)",
        "description": (
            "Write a query to find the second highest distinct salary from `Employee`. "
            "If no second highest salary exists, return `NULL`. Return one row with one column."
        ),
        "test_datasets": [
            {"setup": _EMP_SCHEMA + "INSERT INTO Employee VALUES (1,100,1),(2,200,1),(3,300,2);", "expected": [(200,)], "hidden": False},
            {"setup": _EMP_SCHEMA + "INSERT INTO Employee VALUES (1,100,1);", "expected": [(None,)], "hidden": False},
            {"setup": _EMP_SCHEMA + "INSERT INTO Employee VALUES (1,300,1),(2,300,1),(3,200,1);", "expected": [(200,)], "hidden": True},
        ],
        "solution": "SELECT MAX(salary) AS SecondHighestSalary FROM Employee WHERE salary < (SELECT MAX(salary) FROM Employee);",
    },
    {
        "id": "sql_02",
        "title": "Department Average Salary (> 1 Employee)",
        "difficulty": "Easy",
        "schema": "Employee (id INT, salary INT, departmentId INT) | Department (id INT, name TEXT)",
        "description": (
            "Return `(department_name, avg_salary)` for every department that has at least 2 employees. "
            "Round `avg_salary` to the nearest integer using `ROUND(AVG(salary))`."
        ),
        "test_datasets": [
            {
                "setup": (
                    _DEPT_SCHEMA + _EMP_SCHEMA
                    + "INSERT INTO Department VALUES (1,'Eng'),(2,'HR');"
                    + "INSERT INTO Employee VALUES (1,100,1),(2,200,1),(3,150,2);"
                ),
                "expected": [("Eng", 150.0)],
                "hidden": False,
            },
            {
                "setup": (
                    _DEPT_SCHEMA + _EMP_SCHEMA
                    + "INSERT INTO Department VALUES (1,'Eng'),(2,'Ops');"
                    + "INSERT INTO Employee VALUES (1,100,1),(2,300,1),(3,80,2),(4,120,2);"
                ),
                "expected": [("Eng", 200.0), ("Ops", 100.0)],
                "hidden": True,
            },
        ],
        "solution": (
            "SELECT d.name AS department_name, ROUND(AVG(e.salary)) AS avg_salary "
            "FROM Department d JOIN Employee e ON d.id = e.departmentId "
            "GROUP BY d.id, d.name HAVING COUNT(e.id) >= 2;"
        ),
    },
    {
        "id": "sql_03",
        "title": "High-Value Repeat Customers",
        "difficulty": "Medium",
        "schema": "Orders (id INT, customer_id INT, amount INT)",
        "description": (
            "Find the `customer_id` and total spend (`SUM(amount)`) for customers who placed "
            "at least 2 orders and spent strictly more than 500 in total."
        ),
        "test_datasets": [
            {
                "setup": _ORDERS_SCHEMA + "INSERT INTO Orders VALUES (1,10,300),(2,10,250),(3,20,600),(4,30,100),(5,30,200);",
                "expected": [(10, 550)],
                "hidden": False,
            },
            {
                "setup": _ORDERS_SCHEMA + "INSERT INTO Orders VALUES (1,1,200),(2,1,300),(3,2,400),(4,2,400);",
                "expected": [(2, 800)],
                "hidden": True,
            },
        ],
        "solution": (
            "SELECT customer_id, SUM(amount) AS total_spend FROM Orders "
            "GROUP BY customer_id HAVING COUNT(*) >= 2 AND SUM(amount) > 500;"
        ),
    },
]


# =============================================================================
# 4. ROLE TECHNICAL MCQ BANK (2 Questions Per Track)
# =============================================================================

ROLE_TECHNICAL_BANK: Dict[str, List[Dict[str, Any]]] = {
    "AI/ML Engineer": [
        {
            "id": "role_ml_01",
            "topic": "Loss Functions & Optimization",
            "question": "Why is Cross-Entropy loss preferred over MSE when training classification neural networks with Softmax outputs?",
            "options": [
                "A) MSE with Softmax causes vanishing gradients when predictions are confidently wrong due to saturation",
                "B) Cross-Entropy eliminates backpropagation",
                "C) MSE requires input and output dimensions to match",
                "D) Softmax cannot compute squared Euclidean distances",
            ],
            "answer": "A) MSE with Softmax causes vanishing gradients when predictions are confidently wrong due to saturation",
            "explanation": "Cross-Entropy cancels the Softmax derivative saturation, yielding strong gradients proportional to error.",
        },
        {
            "id": "role_ml_02",
            "topic": "RAG & Retrieval Quality",
            "question": "In a Retrieval-Augmented Generation (RAG) pipeline, what is the primary role of a cross-encoder reranker?",
            "options": [
                "A) Compress raw PDFs into images",
                "B) Score each (query, candidate_chunk) pair jointly to improve top-k precision before passing context to the LLM",
                "C) Replace the embedding model during offline indexing of millions of chunks",
                "D) Increase LLM token generation temperature",
            ],
            "answer": "B) Score each (query, candidate_chunk) pair jointly to improve top-k precision before passing context to the LLM",
            "explanation": "Bi-encoders retrieve fast candidates; cross-encoders rerank the small shortlist with full cross-attention.",
        },
    ],
    "Data Scientist": [
        {
            "id": "role_ds_01",
            "topic": "A/B Testing & SRM",
            "question": "In a 50/50 A/B test of 100,000 visits, control has 52,400 and treatment has 47,600. What is your diagnosis?",
            "options": [
                "A) Normal random variation; compute p-value on conversion rate",
                "B) Severe Sample Ratio Mismatch (SRM) indicating assignment or tracking bias; results are invalid",
                "C) Extend the test duration until sizes equalize",
                "D) Normalize sizes with Bayes' theorem",
            ],
            "answer": "B) Severe Sample Ratio Mismatch (SRM) indicating assignment or tracking bias; results are invalid",
            "explanation": "A chi-square test rejects 50/50 split with extremely low p-value, signaling a broken experiment.",
        },
        {
            "id": "role_ds_02",
            "topic": "Imbalanced Classification",
            "question": "For a fraud detection dataset with 0.5% positive cases, which metric is most informative when evaluating model ranking quality?",
            "options": [
                "A) Overall Accuracy",
                "B) Precision-Recall AUC (PR-AUC) and F1 / Recall at fixed precision",
                "C) Mean Absolute Error",
                "D) R-squared",
            ],
            "answer": "B) Precision-Recall AUC (PR-AUC) and F1 / Recall at fixed precision",
            "explanation": "Predicting 'not fraud' for everything gives 99.5% accuracy; PR-AUC directly measures minority-class performance.",
        },
    ],
    "System Design": [
        {
            "id": "role_sd_01",
            "topic": "Distributed Caching",
            "question": "What is the Cache Stampede (Thundering Herd) problem, and which strategy best mitigates it?",
            "options": [
                "A) Redis memory fragmentation; enable jemalloc",
                "B) Simultaneous cache misses on a hot key spiking DB load; use request coalescing/mutex locks or probabilistic early expiration",
                "C) Follower replication lag; use semi-sync replication",
                "D) TCP socket exhaustion; switch to HTTP/2",
            ],
            "answer": "B) Simultaneous cache misses on a hot key spiking DB load; use request coalescing/mutex locks or probabilistic early expiration",
            "explanation": "Coalescing ensures only one request recomputes and repopulates the expired hot key.",
        },
        {
            "id": "role_sd_02",
            "topic": "API Reliability",
            "question": "Why should mutating payment APIs accept an Idempotency-Key header?",
            "options": [
                "A) To encrypt JSON payloads without TLS",
                "B) To allow safe client retries after network timeouts without charging the user twice",
                "C) To bypass rate limiting",
                "D) To compress response bodies",
            ],
            "answer": "B) To allow safe client retries after network timeouts without charging the user twice",
            "explanation": "The server stores the result keyed by the idempotency token and replays it on retries.",
        },
    ],
}


# =============================================================================
# 5. PERSISTENT HISTORY, ATTEMPTS & SMART SELECTION
# =============================================================================

def record_problem_status(
    user_email: str,
    problem_id: str,
    status: str,
    company: str = "",
    topic: str = "",
    difficulty: str = "",
) -> None:
    if not user_email or not problem_id:
        return
    with db_conn() as conn:
        conn.execute("""
            INSERT INTO user_problem_history (user_email, problem_id, status, company, topic, difficulty, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(user_email, problem_id) DO UPDATE SET
                status = excluded.status,
                updated_at = CURRENT_TIMESTAMP
        """, (user_email, problem_id, status, company, topic, difficulty))


def record_oa_attempt(
    user_email: str,
    company: str,
    role: str,
    coding_pct: int,
    cs_pct: int,
    sql_pct: int,
    role_pct: int,
) -> None:
    if not user_email:
        return
    with db_conn() as conn:
        conn.execute("""
            INSERT INTO oa_attempts (user_email, company, role, coding_pct, cs_pct, sql_pct, role_pct)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (user_email, company, role, coding_pct, cs_pct, sql_pct, role_pct))


def get_solved_problem_ids(user_email: str) -> set:
    if not user_email:
        return set()
    with db_conn() as conn:
        rows = conn.execute(
            "SELECT problem_id FROM user_problem_history WHERE user_email = ? AND status = 'SOLVED'",
            (user_email,),
        ).fetchall()
    return {r["problem_id"] for r in rows}


def select_smart_question(
    user_email: str,
    company: Optional[str] = None,
    topic: Optional[str] = None,
    exclude_ids: Optional[set] = None,
) -> Optional[Dict[str, Any]]:
    excluded = set(exclude_ids or [])
    with db_conn() as conn:
        rows = conn.execute(
            "SELECT problem_id, status FROM user_problem_history WHERE user_email = ?",
            (user_email,),
        ).fetchall()
    seen_map = {r["problem_id"]: r["status"] for r in rows}

    candidates = []
    for prob in DSA_QUESTION_REGISTRY:
        pid = prob["id"]
        if pid in excluded or seen_map.get(pid) == "SOLVED":
            continue
        weight = 10
        if company and company in prob.get("companyTags", []):
            weight += 20
        if topic and prob.get("topic") == topic:
            weight += 15
        if seen_map.get(pid) == "SKIPPED":
            weight -= 5
        candidates.append((prob, max(1, weight)))

    if not candidates:
        # Fall back to any question not explicitly excluded
        fallback = [p for p in DSA_QUESTION_REGISTRY if p["id"] not in excluded]
        return fallback[0] if fallback else (DSA_QUESTION_REGISTRY[0] if DSA_QUESTION_REGISTRY else None)

    total_w = sum(w for _, w in candidates)
    r = random.uniform(0, total_w)
    upto = 0
    for prob, w in candidates:
        if upto + w >= r:
            return prob
        upto += w
    return candidates[0][0]


def select_next_dynamic_question(seen_ids: set, topic: Optional[str] = None) -> Optional[Dict[str, Any]]:
    unseen = [q for q in DSA_QUESTION_REGISTRY if q["id"] not in seen_ids and (topic is None or q["topic"] == topic)]
    return random.choice(unseen) if unseen else (DSA_QUESTION_REGISTRY[0] if DSA_QUESTION_REGISTRY else None)


def select_cs_questions(n: int, exclude_ids: Optional[set] = None) -> List[Dict[str, Any]]:
    exclude_ids = set(exclude_ids or [])
    by_cat: Dict[str, List[Dict[str, Any]]] = {}
    for q in CS_MCQ_BANK:
        if q["id"] not in exclude_ids:
            by_cat.setdefault(q["category"], []).append(q)
    cats = list(by_cat.keys())
    random.shuffle(cats)
    picked, i = [], 0
    while len(picked) < n and any(by_cat.values()):
        cat = cats[i % len(cats)]
        if by_cat[cat]:
            picked.append(by_cat[cat].pop(random.randrange(len(by_cat[cat]))))
        i += 1
    return picked


def generate_multi_section_blueprint(company: str, role: str) -> Dict[str, Any]:
    return {
        "company": company,
        "role": role,
        "dsa_count": min(2, len(DSA_QUESTION_REGISTRY)),
        "cs_mcq_count": min(4, len(CS_MCQ_BANK)),
        "sql_count": min(2, len(SQL_QUESTION_BANK)),
        "duration_mins": 60,
    }


def get_supported_languages() -> List[str]:
    return ["Python", "Java", "C++", "JavaScript"]


# =============================================================================
# 6. SECURE CODING JUDGE DELEGATION (NO LOCAL ARBITRARY EXECUTION)
# =============================================================================

def execute_code_tests(language: str, code_str: str, question_obj: dict, run_hidden: bool = False) -> dict:
    """Executes user submissions strictly via the sandboxed Judge0 CE API pipeline."""
    return execute_online_assessment_submission(
        language=language,
        code_str=code_str,
        question_obj=question_obj,
        run_hidden=run_hidden,
    )


execute_multilang_code = execute_code_tests


# =============================================================================
# 7. IN-MEMORY READ-ONLY SQL SANDBOX ENGINE
# =============================================================================

_SQL_ALLOWED_ACTIONS = {
    getattr(sqlite3, "SQLITE_SELECT", 21),
    getattr(sqlite3, "SQLITE_READ", 20),
    getattr(sqlite3, "SQLITE_FUNCTION", 31),
    getattr(sqlite3, "SQLITE_RECURSIVE", 33),
}


def _sql_authorizer(action, *_):
    return sqlite3.SQLITE_OK if action in _SQL_ALLOWED_ACTIONS else sqlite3.SQLITE_DENY


def execute_sql_query(query: str, question_obj: dict, run_hidden: bool = True) -> dict:
    datasets = [d for d in question_obj.get("test_datasets", []) if run_hidden or not d.get("hidden")]
    total = len(datasets)
    q = (query or "").strip().rstrip(";").strip()

    if not q:
        return _build_judge_result("Empty Query", 0, total, error="Write a SELECT query first.")
    if not re.match(r"^(select|with)\b", q, re.IGNORECASE):
        return _build_judge_result("Query Error", 0, total, error="Only read-only SELECT / WITH queries are permitted.")
    if ";" in q:
        return _build_judge_result("Query Error", 0, total, error="Only a single SQL statement is allowed.")

    passed, cases, first_err = 0, [], None
    for idx, ds in enumerate(datasets):
        conn = sqlite3.connect(":memory:")
        try:
            conn.executescript(ds["setup"])
            conn.set_authorizer(_sql_authorizer)
            rows = conn.execute(q).fetchall()
            ok = sorted(repr(r) for r in rows) == sorted(repr(r) for r in ds["expected"])
            cases.append({
                "case_idx": idx + 1,
                "passed": ok,
                "is_hidden": ds.get("hidden", False),
                "expected": "hidden" if ds.get("hidden") else str(ds["expected"]),
                "actual": "hidden" if ds.get("hidden") else str(rows),
            })
            passed += int(ok)
        except Exception as e:
            first_err = first_err or str(e)
            cases.append({
                "case_idx": idx + 1,
                "passed": False,
                "is_hidden": ds.get("hidden", False),
                "error": None if ds.get("hidden") else str(e),
            })
        finally:
            conn.close()

    status = "Accepted" if (passed == total and total > 0) else ("Query Error" if first_err else "Wrong Answer")
    return _build_judge_result(status, passed, total, error=first_err, cases=cases)
