CONTACTS_DB: dict[str, str] = {
    "김철수": "chulsoo@example.com",
    "이영희": "younghee@example.com",
}

DEFAULT_DOMAIN = "example.com"


def make_default_email(name: str) -> str:
    """기본 이메일 규칙: 이름(공백 제거)@기본도메인"""
    return f"{name.replace(' ', '')}@{DEFAULT_DOMAIN}"