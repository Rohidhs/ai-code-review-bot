import os
from dataclasses import dataclass

try:  # auto-load a local .env file if python-dotenv is installed
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


# Groq retired these on 2026-08-16; if an old .env still names one, it is ignored.
RETIRED_MODELS = {"llama-3.3-70b-versatile", "llama-3.1-8b-instant"}
DEFAULT_MODEL = "openai/gpt-oss-120b,openai/gpt-oss-20b"   # tried in order


@dataclass(frozen=True)
class Settings:
    github_token: str = ""
    webhook_secret: str = ""
    groq_api_key: str = ""
    llm_model: str = DEFAULT_MODEL
    use_semgrep: bool = True
    semgrep_config: str = "p/security-audit"
    max_comments: int = 12
    max_prompt_chars: int = 24000
    dry_run: bool = False


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def _model() -> str:
    parts = [m.strip() for m in os.getenv("LLM_MODEL", DEFAULT_MODEL).split(",")
             if m.strip() and m.strip() not in RETIRED_MODELS]
    return ",".join(parts) or DEFAULT_MODEL


def get_settings() -> Settings:
    """Read settings fresh from the environment (keeps tests easy)."""
    return Settings(
        github_token=os.getenv("GITHUB_TOKEN", ""),
        webhook_secret=os.getenv("GITHUB_WEBHOOK_SECRET", ""),
        groq_api_key=os.getenv("GROQ_API_KEY", ""),
        llm_model=_model(),
        use_semgrep=_bool("USE_SEMGREP", True),
        semgrep_config=os.getenv("SEMGREP_CONFIG", "p/security-audit"),
        max_comments=int(os.getenv("MAX_COMMENTS", "12")),
        max_prompt_chars=int(os.getenv("MAX_PROMPT_CHARS", "24000")),
        dry_run=_bool("DRY_RUN", False),
    )
