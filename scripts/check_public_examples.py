"""Check public examples without executing provider calls or installing formatters."""

import ast
import json
import re
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path
from typing import NamedTuple
from xml.etree import ElementTree

from docs_highlight import QUOTED

ROOT = Path(__file__).resolve().parents[1]
ALIASES = {"javascript": "js", "mjs": "js", "shell": "sh", "bash": "sh", "py": "python"}


class Example(NamedTuple):
    path: Path
    line: int
    language: str
    source: str
    label: str = ""
    run: str = ""
    key: str = ""


class Guide(HTMLParser):
    """Collect copyable text, including button labels and links inside the code."""

    def __init__(self, path):
        super().__init__()
        self.path = path
        self.examples = []
        self.block = {}
        self.label = ""
        self.collect = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "template" and attrs.get("id", "").startswith("fields-"):
            self.block = {"data-language": "json"}
            self.label = ""
        elif attrs.get("class") == "code-block":
            self.block = attrs
            self.label = ""
        elif attrs.get("class") == "code-head" or tag == "pre":
            self.collect = tag
            self.parts = []
            self.line = self.getpos()[0]

    def handle_data(self, data):
        if self.collect:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag != self.collect:
            return
        self.collect = None
        text = "".join(self.parts)
        if tag == "pre":
            block, self.block = self.block, {}
            language = block.get("data-language")
            if not language:
                raise ValueError(f"{self.path}:{self.line}: missing data-language")
            # The API signatures in the reference grids are pseudocode.
            if self.path.name == "reference.html" and block.get("data-example") == "signature":
                return
            self.examples.append(
                Example(
                    self.path,
                    self.line,
                    ALIASES.get(language, language),
                    text,
                    self.label,
                    block.get("data-run", ""),
                    block.get("data-example", block.get("data-run", "")),
                )
            )
        else:
            self.label = text


def markdown(path):
    label = ""
    language = None
    for line, text in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if language is None:
            if re.search(r"`[^`]*[ \t];`", text):
                raise ValueError(f"{path}:{line}: space before semicolon in inline code")
            if text.startswith("#"):
                label = text.lstrip("# ").strip()
            if text.startswith("```"):
                language = text[3:].strip()
                start = line + 1
                lines = []
        elif text == "```":
            if language != "text":
                yield Example(path, start, ALIASES.get(language, language), "\n".join(lines), label)
            language = None
        else:
            lines.append(text)
    if language is not None:
        raise ValueError(f"{path}:{start - 1}: unclosed code fence")


def public_examples(root=ROOT):
    yield from markdown(root / "README.md")
    for directory in ("docs", "skills/decline", "examples"):
        for path in sorted((root / directory).rglob("*.md")):
            yield from markdown(path)
    for name in ("index", "usage", "reference"):
        path = root / f"docs/{name}.html"
        guide = Guide(path)
        guide.feed(path.read_text(encoding="utf-8"))
        guide.close()
        if not guide.examples or guide.collect:
            raise ValueError(f"{path}: missing or incomplete examples")
        yield from guide.examples
    for directory in ("examples", "docs/examples"):
        for path in sorted((root / directory).rglob("*")):
            suffix = path.suffix[1:]
            if suffix in {"js", "mjs", "php", "py", "json"}:
                yield Example(path, 1, ALIASES.get(suffix, suffix), path.read_text(encoding="utf-8"))


def parse(command, source):
    result = subprocess.run(command, input=source, text=True, capture_output=True)
    if result.returncode or result.stderr:
        raise ValueError(result.stderr.strip() or result.stdout.strip())
    return result.stdout


# Use PHP's parser so comments, strings, null coalescing and line numbers are exact.
PHP_TOKENS = r"""
$code = stream_get_contents(STDIN);
if (!str_starts_with(ltrim($code), '<?php')) {
    $code = '<?php ' . $code;
}
$tokens = [];
foreach (PhpToken::tokenize($code, TOKEN_PARSE) as $token) {
    if ($token->isIgnorable()) {
        continue;
    }
    if ($token->is(';') && preg_match('/\s/', $code[$token->pos - 1])) {
        fwrite(STDERR, "line $token->line: space before semicolon");
        exit(1);
    }
    $tokens[] = [$token->line, $token->text];
}
echo json_encode($tokens);
"""

# Syntax is already checked by Node. Skip JS strings, regexps and comments so
# delimiters in examples such as a quoted JSON payload do not count as layout.
JS_TOKEN = re.compile(
    QUOTED + r"|`(?:\\.|[^`\\])*`|//[^\n]*|/\*[\s\S]*?\*/"
    r"|(?:(?<=[=(,:!])|(?<=return)|^)[ \t]*/(?:\\.|[^/\\\n])+/[a-z]*"
    r"|\?\?|\?\.|\w+|\S"
)


def js_tokens(source):
    line = 1
    end = 0
    for match in JS_TOKEN.finditer(source):
        line += source.count("\n", end, match.start())
        end = match.start()
        if match[0] == ";" and end and source[end - 1].isspace():
            raise ValueError(f"line {line}: space before semicolon")
        if not match[0].startswith(("//", "/*")):
            yield line, match[0]


PACKED = "put one property per line in multiline objects"
NESTED = "use a named local instead of nested ternaries"


def layout(tokens, php=False):
    # Only commas at the object's own depth separate its properties. A nested
    # object or function call can still fit on one line.
    stack = []
    items = []
    condition = None
    for line, token in tokens:
        previous = items[-1][1] if items else ""
        if token in ("(", "[", "{"):
            items.append((line, token))
            opener = "array" if php and previous == "array" and token == "(" else token
            stack.append((line, opener, items))
            items = []
            continue
        if token in (")", "]", "}"):
            if not stack:
                continue
            start, opener, parent = stack.pop()
            if php and opener == "(" and previous == ",":
                raise ValueError(f"line {line}: remove trailing comma from PHP call")
            if php:
                mapping = opener in ("[", "array") and any(t == "=>" for _, t in items)
            else:
                mapping = opener == "{" and not any(t == ";" for _, t in items)
            if mapping and start < line:
                for (a, first), (b, _) in zip(items, items[1:]):
                    if first == "," and a == b:
                        raise ValueError(f"line {a}: {PACKED}")
            items = parent
            if condition is not None and condition > len(stack):
                condition = None
        elif token in (",", ";") and condition == len(stack):
            condition = None
        elif token == "?" and not (php and previous in ("", ",", ":", "private", "public", "protected")):
            if condition is not None:
                raise ValueError(f"line {line}: {NESTED}")
            condition = len(stack)
        items.append((line, token))


def invalid_constant(value):
    raise ValueError(f"{value} is not a JSON number")


def check(language, source):
    if language == "js":
        parse(["node", "--input-type=module", "--check"], source)
        layout(js_tokens(source))
    elif language == "json":
        json.loads(source, parse_constant=invalid_constant)
        layout(js_tokens(source))
    elif language == "php":
        layout(json.loads(parse(["php", "-r", PHP_TOKENS], source)), php=True)
    elif language == "python":
        tree = ast.parse(source)
        compile(tree, "<example>", "exec")
        for node in ast.walk(tree):
            if isinstance(node, ast.Dict) and node.lineno != node.end_lineno:
                lines = [(key or value).lineno for key, value in zip(node.keys, node.values)]
                if len(lines) != len(set(lines)):
                    raise ValueError(f"line {node.lineno}: {PACKED}")
            if isinstance(node, ast.IfExp):
                if any(isinstance(part, ast.IfExp) for part in ast.iter_child_nodes(node)):
                    raise ValueError(f"line {node.lineno}: {NESTED}")
    elif language == "sh":
        parse(["sh", "-n"], source)
        for command in re.split(r"(?<!\\)\n", source):
            if "\\\n" in command and not command.lstrip().startswith("curl "):
                raise ValueError("keep single CLI commands on one line")
        for payload in re.findall(r"(?:--json|echo)\s+'([\[{][^']*)'", source):
            check("json", payload)
    elif language == "xml":
        ElementTree.fromstring(source)
    elif language != "http" or not re.fullmatch(r"GET /\S+", source):
        raise ValueError(f"unsupported example: {language}")
    if language in ("sh", "php"):
        payloads = re.findall(r"<<<?'JSON'[ \t]*\n(.*?)^JSON;?$", source, re.M | re.S)
        if len(payloads) != source.count("<<'JSON'"):
            raise ValueError("unterminated JSON heredoc")
        for payload in payloads:
            check("json", payload)


def main():
    failures = 0
    count = 0
    for example in public_examples():
        count += 1
        try:
            check(example.language, example.source)
        except (SyntaxError, ValueError) as error:
            print(f"{example.path.relative_to(ROOT)}:{example.line}: {error}", file=sys.stderr)
            failures += 1
    print(f"Checked {count} public examples, {failures} failed.")
    return int(bool(failures))


if __name__ == "__main__":
    sys.exit(main())
