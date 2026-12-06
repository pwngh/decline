"""Color the tokens used in the guide's examples while preserving their source text."""

import json
import re
from html import escape


DOUBLE_QUOTED = r'"(?:\\.|[^"\\])*"'
QUOTED = DOUBLE_QUOTED + r"|'(?:\\.|[^'\\])*'"
NUMBER = r"-?\b\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\b"
IDENTIFIER = r"(?<![.\w$])[A-Za-z_]\w*"
FUNCTION = r"\b[A-Za-z_]\w*(?=\s*\()"


def tokens(**patterns):
    return re.compile("|".join(f"(?P<{name}>{pattern})" for name, pattern in patterns.items()))


LANGUAGES = {
    "shell": tokens(
        comment=r"(?<!\S)#[^\n]*",
        string=QUOTED + r"|(?<!\S)[^\s'\"#]*/[^\s'\"]*",
        keyword=r"\b(?:npm|python|pip|composer|curl)\b",
        option=r"(?<!\S)--?[\w-]+",
        name=r"\b[A-Z_][A-Z_0-9]*(?==)",
        value=r"(?<==)\d+\b",
    ),
    "javascript": tokens(
        comment=r"//[^\n]*",
        string=QUOTED,
        keyword=r"\b(?:import|from|const|let|return)\b",
        name=FUNCTION + r"|\b\w+(?=\s*:)",
        value=NUMBER,
        identifier=IDENTIFIER,
    ),
    "python": tokens(
        comment=r"#[^\n]*",
        string=QUOTED,
        keyword=r"\b(?:from|import|return)\b",
        name=FUNCTION,
        value=NUMBER,
        identifier=IDENTIFIER,
    ),
    "php": tokens(
        comment=r"(?://|#)[^\n]*",
        string=QUOTED,
        keyword=r"<\?php\b|\b(?:require_once|use|return)\b",
        name=FUNCTION + r"|\$\w+",
        value=r"\b__DIR__\b|" + NUMBER,
    ),
    "http": tokens(keyword=r"^GET\b", name=r"\{\w+\}"),
    "json": tokens(
        name=DOUBLE_QUOTED + r"(?=\s*:)",
        string=DOUBLE_QUOTED,
        value=r"\b(?:true|false|null)\b|" + NUMBER,
    ),
}


def variable_button(token, kind):
    return (f'<button type="button" class="result-var" data-fields="{escape(kind, quote=True)}" '
            f'aria-expanded="false" aria-controls="result-fields">{escape(token)}</button>')


def highlight(source, language, *, source_urls=(), variables=None):
    """Return HTML text and token spans. No markup from the example is trusted."""
    urls = {
        json.dumps(url, ensure_ascii=False): escape(url, quote=True)
        for url in source_urls if url.startswith(("https://", "http://"))
    }
    parts = []
    variables = variables or {}

    start = 0
    url_value = False
    for match in LANGUAGES[language].finditer(source):
        parts.append(escape(source[start:match.start()], quote=False))
        token = escape(match[0], quote=False)
        if url_value and match.lastgroup == "string" and match[0] in urls:
            link = (f'<a class="json-source" href="{urls[match[0]]}" target="_blank" '
                    f'rel="noopener noreferrer" aria-describedby="external">{token[1:-1]}</a>')
            token = f'"{link}"'
        is_variable = match.lastgroup == "identifier" or (language == "php" and token.startswith("$"))
        if is_variable and match[0] in variables:
            parts.append(variable_button(match[0], variables[match[0]]))
        elif match.lastgroup == "identifier":
            parts.append(token)
        else:
            parts.append(f'<span class="tok-{match.lastgroup}">{token}</span>')
        url_value = match.lastgroup == "name" and match[0] == '"url"'
        start = match.end()
    parts.append(escape(source[start:], quote=False))
    return "".join(parts)
