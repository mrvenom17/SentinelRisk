"""Load .env (cwd, then project root, then home) without overriding existing env vars."""

from pathlib import Path


def load_environment() -> bool:
    try:
        from dotenv import load_dotenv
    except ImportError:
        return False
    for p in (Path.cwd() / ".env", Path(__file__).resolve().parent.parent / ".env", Path.home() / ".env"):
        if p.exists():
            load_dotenv(dotenv_path=p, override=False)
            return True
    return False
