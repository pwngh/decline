"""Mutations of copyable snippets should fail before deployment."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_public_examples import Guide, check, markdown


class PublicExamplesTest(unittest.TestCase):
    def test_guide_keeps_the_text_a_reader_copies(self):
        guide = Guide(Path("usage.html"))
        guide.feed(
            '<div class="code-block" data-language="javascript" data-example="hold" data-run="demo">'
            '<div class="code-head"><span>JavaScript</span></div>'
            '<pre><code><span>const</span> <button>held</button> = <a>status</a>("4") &amp;&amp; true;'
            "</code></pre></div>"
        )
        guide.close()
        (example,) = guide.examples
        self.assertEqual(example.source, 'const held = status("4") && true;')
        self.assertEqual(
            (example.language, example.label, example.key, example.run), ("js", "JavaScript", "hold", "demo")
        )

    def test_guide_cannot_silently_skip_a_block(self):
        guide = Guide(Path("index.html"))
        with self.assertRaisesRegex(ValueError, "missing data-language"):
            guide.feed('<div class="code-block"><pre><code>invalid!</code></pre></div>')

    def test_only_curl_needs_shell_continuations(self):
        check("sh", "curl --get \\\n  --data-urlencode 'code=4' localhost")
        with self.assertRaisesRegex(ValueError, "one line"):
            check("sh", "claude mcp add decline \\\n  -- npx @pwngh/decline --mcp")
        with self.assertRaisesRegex(ValueError, "Expecting value"):
            check("sh", "curl --json '{\"code\":}' localhost")

    def test_markdown_reports_the_original_line_and_rejects_truncated_fences(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "README.md"
            path.write_text("## Client\n```text\noutput\n```\n```js\n# comment\n```\n")
            (example,) = markdown(path)
            self.assertEqual((example.label, example.line), ("Client", 6))
            path.write_text("```php\n")
            with self.assertRaisesRegex(ValueError, "unclosed code fence"):
                list(markdown(path))
            path.write_text("Load `require_once 'x.php' ;` first.")
            with self.assertRaisesRegex(ValueError, "space before semicolon"):
                list(markdown(path))

    def test_only_multiline_mappings_need_one_property_per_line(self):
        for language, source in [
            ("js", "const obj = {\n  api, field,\n};"),
            ("js", "const obj = {\n  a: p / q, b: x / y,\n};"),
            ("json", '{\n  "api": 1, "field": 2\n}'),
            ("python", 'obj = {\n    "api": 1, "field": 2,\n}'),
            ("php", "$obj = [\n    'api' => 1, 'field' => 2,\n];"),
            ("php", "$obj = array(\n    'api' => 1, 'field' => 2,\n);"),
            ("sh", 'curl --json @- localhost <<\'JSON\'\n{\n  "a": 1, "b": 2\n}\nJSON'),
        ]:
            with self.subTest(language=language, source=source):
                with self.assertRaisesRegex(ValueError, "one property per line"):
                    check(language, source)
                check(language, source.replace(", ", ",\n    "))

    def test_ignore_comments_strings_and_nested_arguments(self):
        check("js", 'const obj = {\n  code: f(1, 2), // a, b,\n  data: { a, b },\n  msg: "a, b",\n};')
        check("php", "$obj = [\n    'text' => ' ;', // ;\n    'a' => f(1, 2),\n];")
        check("python", 'obj = {\n    "data": {"api": 1, "field": 2},\n    "code": f(1, 2),\n}')
        check("json", '{\n  "data": {"a": 1, "b": 2},\n  "key": "a, b"\n}')

    def test_php_call_and_semicolon_spacing(self):
        with self.assertRaisesRegex(ValueError, "space before semicolon"):
            check("js", 'console.log("status") ;')
        with self.assertRaisesRegex(ValueError, "space before semicolon"):
            check("php", "<?php\nrequire_once 'vendor/autoload.php' ;")
        with self.assertRaisesRegex(ValueError, "trailing comma"):
            check("php", "print_r([\n    'a' => 1,\n],);")

    def test_nested_ternaries(self):
        for language, source in [
            ("js", "const x = ok ? value : (retry ? 1 : 0);"),
            ("php", "$x = $ok ? ($retry ? 1 : 0) : null;"),
            ("python", "x = value if ok else 1 if retry else 0"),
        ]:
            with self.subTest(language=language), self.assertRaisesRegex(ValueError, "nested ternaries"):
                check(language, source)
        check("js", "const x = first?.code ?? (ok ? 1 : 0);")

    def test_syntax_before_style(self):
        for language, source in [
            ("js", "const x = ;"),
            ("python", "return 1"),
            ("json", '{"code":}'),
            ("json", '{"code":NaN}'),
            ("sh", "curl --json @- localhost <<'JSON'\n{}\n"),
            ("php", "echo ;"),
            ("sh", "echo 'oops"),
            ("xml", "<stubs>"),
        ]:
            with self.subTest(language=language), self.assertRaises((ValueError, SyntaxError)):
                check(language, source)
