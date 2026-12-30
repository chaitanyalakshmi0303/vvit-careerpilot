"""
VVIT CareerPilot - Centralized Language & Regional Speech Configuration
Defines exact BCP-47 locales, Unicode validation ranges, localized greetings,
and accurate script detection (without falsely counting spaces/punctuation as English).
"""

from typing import Dict, List, Any

SUPPORTED_LANGUAGES: List[Dict[str, Any]] = [
    {
        "code": "en-IN",
        "name": "English",
        "nativeName": "English (India)",
        "ttsLocale": "en-IN",
        "recognitionLocale": "en-IN",
        "script_range": None,
    },
    {
        "code": "te-IN",
        "name": "Telugu",
        "nativeName": "తెలుగు",
        "ttsLocale": "te-IN",
        "recognitionLocale": "te-IN",
        "script_range": (0x0C00, 0x0C7F),
    },
    {
        "code": "hi-IN",
        "name": "Hindi",
        "nativeName": "हिन्दी",
        "ttsLocale": "hi-IN",
        "recognitionLocale": "hi-IN",
        "script_range": (0x0900, 0x097F),
    },
    {
        "code": "ta-IN",
        "name": "Tamil",
        "nativeName": "தமிழ்",
        "ttsLocale": "ta-IN",
        "recognitionLocale": "ta-IN",
        "script_range": (0x0B80, 0x0BFF),
    },
    {
        "code": "kn-IN",
        "name": "Kannada",
        "nativeName": "ಕನ್ನಡ",
        "ttsLocale": "kn-IN",
        "recognitionLocale": "kn-IN",
        "script_range": (0x0C80, 0x0CFF),
    },
    {
        "code": "ml-IN",
        "name": "Malayalam",
        "nativeName": "മലയാളം",
        "ttsLocale": "ml-IN",
        "recognitionLocale": "ml-IN",
        "script_range": (0x0D00, 0x0D7F),
    },
    {
        "code": "bn-IN",
        "name": "Bengali",
        "nativeName": "বাংলা",
        "ttsLocale": "bn-IN",
        "recognitionLocale": "bn-IN",
        "script_range": (0x0980, 0x09FF),
    },
    {
        "code": "mr-IN",
        "name": "Marathi",
        "nativeName": "मराठी",
        "ttsLocale": "mr-IN",
        "recognitionLocale": "mr-IN",
        "script_range": (0x0900, 0x097F),
    },
    {
        "code": "gu-IN",
        "name": "Gujarati",
        "nativeName": "ગુજરાતી",
        "ttsLocale": "gu-IN",
        "recognitionLocale": "gu-IN",
        "script_range": (0x0A80, 0x0AFF),
    },
    {
        "code": "pa-IN",
        "name": "Punjabi",
        "nativeName": "ਪੰਜਾਬੀ",
        "ttsLocale": "pa-IN",
        "recognitionLocale": "pa-IN",
        "script_range": (0x0A00, 0x0A7F),
    },
    {
        "code": "or-IN",
        "name": "Odia",
        "nativeName": "ଓଡ଼ିଆ",
        "ttsLocale": "or-IN",
        "recognitionLocale": "or-IN",
        "script_range": (0x0B00, 0x0B7F),
    },
    {
        "code": "ur-IN",
        "name": "Urdu",
        "nativeName": "اردو",
        "ttsLocale": "ur-IN",
        "recognitionLocale": "ur-IN",
        "script_range": (0x0600, 0x06FF),
    },
    {
        "code": "as-IN",
        "name": "Assamese",
        "nativeName": "অসমীয়া",
        "ttsLocale": "as-IN",
        "recognitionLocale": "as-IN",
        "script_range": (0x0980, 0x09FF),
    },
    {
        "code": "auto",
        "name": "Auto Detect",
        "nativeName": "Auto Detect",
        "ttsLocale": "en-IN",
        "recognitionLocale": "en-IN",
        "script_range": None,
    },
]

LANGUAGE_MAP: Dict[str, Dict[str, Any]] = {lang["name"]: lang for lang in SUPPORTED_LANGUAGES}


def get_language_names() -> List[str]:
    return [lang["name"] for lang in SUPPORTED_LANGUAGES]


def get_language_config(lang_name: str) -> Dict[str, Any]:
    return LANGUAGE_MAP.get(lang_name, LANGUAGE_MAP["English"])


def get_locale_code(lang_name: str) -> str:
    cfg = get_language_config(lang_name)
    return cfg.get("ttsLocale", "en-IN")


def text_has_script_characters(text: str, lang_name: str) -> bool:
    """Verifies that the text contains characters from the target non-Latin script."""
    cfg = get_language_config(lang_name)
    rng = cfg.get("script_range")
    if not rng or lang_name in ("English", "Auto Detect"):
        return True
    return any(rng[0] <= ord(ch) <= rng[1] for ch in (text or ""))


def detect_script_language(text: str) -> str:
    """
    Detects primary Indic script language based on Unicode codepoints.
    Spaces, digits, and punctuation are ignored so short Indic phrases with
    English technical keywords (e.g., 'OOP', 'DSA', 'SQL') are detected accurately.
    """
    if not text:
        return "English"

    indic_counts: Dict[str, int] = {}
    latin_alpha = 0

    for ch in text:
        if ("a" <= ch <= "z") or ("A" <= ch <= "Z"):
            latin_alpha += 1
            continue
        cp = ord(ch)
        for lang in SUPPORTED_LANGUAGES:
            rng = lang.get("script_range")
            if rng and rng[0] <= cp <= rng[1]:
                indic_counts[lang["name"]] = indic_counts.get(lang["name"], 0) + 1
                break

    if indic_counts:
        top_lang, top_count = max(indic_counts.items(), key=lambda kv: kv[1])
        # Favor Indic script when meaningfully present alongside technical English terms
        if top_count >= 2 or top_count >= latin_alpha:
            return top_lang

    return "English"


def get_welcome_greeting(language: str, name: str, company: str, role: str) -> str:
    """Returns a natural welcome message matching the candidate's selected language."""
    safe_name = name or "Candidate"
    greetings = {
        "Telugu": (
            f"నమస్కారం {safe_name}! నేను మీ VVIT CareerPilot AI ఇంటర్వ్యూయర్. "
            f"{company} ({role}) ప్లేస్‌మెంట్ కోసం మీరు సిద్ధంగా ఉన్నారా? "
            "DSA, OS, DBMS, లేదా మాక్ ఇంటర్వ్యూతో ప్రారంభిద్దామా?"
        ),
        "Hindi": (
            f"नमस्ते {safe_name}! मैं आपका VVIT CareerPilot AI इंटरव्यूअर हूँ। "
            f"क्या आप {company} ({role}) की तैयारी के लिए तैयार हैं? "
            "क्या हम DSA, OS, DBMS या मॉक इंटरव्यू से शुरुआत करें?"
        ),
        "Tamil": (
            f"வணக்கம் {safe_name}! நான் உங்கள் VVIT CareerPilot AI நேர்காணலர். "
            f"{company} ({role}) பணிக்கான தயாரிப்புக்கு நீங்கள் தயாரா? "
            "DSA, OS, DBMS அல்லது மாதிரி நேர்காணலை தொடங்கலாமா?"
        ),
        "Kannada": (
            f"ನಮಸ್ಕಾರ {safe_name}! ನಾನು ನಿಮ್ಮ VVIT CareerPilot AI ಇಂಟರ್ವ್ಯೂವರ್. "
            f"{company} ({role}) ತಯಾರಿಗೆ ನೀವು ಸಿದ್ಧರಿದ್ದೀರಾ? "
            "DSA, OS, DBMS ಅಥವಾ ಮಾಕ್ ಇಂಟರ್ವ್ಯೂನೊಂದಿಗೆ ಪ್ರಾರಂಭಿಸೋಣವೇ?"
        ),
        "Malayalam": (
            f"നമസ്കാരം {safe_name}! ഞാൻ നിങ്ങളുടെ VVIT CareerPilot AI ഇന്റർവ്യൂവർ ആണ്. "
            f"{company} ({role}) തയ്യാറെടുപ്പിന് നിങ്ങൾ തയ്യാറാണോ? "
            "DSA, OS, DBMS അല്ലെങ്കിൽ മോക്ക് ഇന്റർവ്യൂ ആരംഭിക്കാമോ?"
        ),
        "Bengali": (
            f"নমস্কার {safe_name}! আমি আপনার VVIT CareerPilot AI ইন্টারভিউয়ার। "
            f"{company} ({role}) প্রস্তুতির জন্য আপনি কি প্রস্তুত? "
            "DSA, OS, DBMS নাকি মক ইন্টারভিউ দিয়ে শুরু করব?"
        ),
    }
    return greetings.get(
        language,
        (
            f"Hello {safe_name}! I'm your VVIT CareerPilot AI Interviewer. "
            f"Ready to prepare for **{company} ({role})**? "
            "Click **Start Mock Interview**, pick a quick action, or ask any DSA, Core CS, AI/ML, or behavioral question."
        ),
    )
