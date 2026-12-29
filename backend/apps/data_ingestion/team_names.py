import re
import unicodedata


def clean_team_name(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value)
    return " ".join(normalized.split())


def normalize_team_name(value: str) -> str:
    cleaned = clean_team_name(value).casefold()
    normalized = re.sub(r"[^\w]+", " ", cleaned, flags=re.UNICODE)
    return " ".join(normalized.split())
