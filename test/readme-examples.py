"""Run the published README examples inside the installed consumer, then type-check those files."""

import hashlib
import os
import subprocess
from pathlib import Path

package = Path("node_modules/@pwngh/decline")
readme = (package / "README.md").read_text(encoding="utf-8")
digest = hashlib.sha256((package / "data/catalog.json").read_bytes()).hexdigest()


def example(heading, language, filename):
    section = readme.split(f"\n{heading}\n", 1)[1].split("\n##", 1)[0]
    source = section.split(f"```{language}\n", 1)[1].split("```", 1)[0]
    Path(filename).write_text(source, encoding="utf-8")
    return source


def check(command, success, failure, *, source=None):
    env = os.environ.copy()
    env.pop("DECLINE_CATALOG_SHA384", None)
    for pin, expected in [(digest, success), ("0" * 64, failure)]:
        env["DECLINE_CATALOG_SHA256"] = pin
        result = subprocess.run(command, input=source, text=True, capture_output=True, check=True, env=env)
        assert (result.stdout + result.stderr).strip() == expected, result


decision = example("## Inspect a gateway response", "js", "readme-decision.mts")
status = example("### JavaScript", "js", "readme-status.mts")
example("### Python", "python", "readme.py")
example("### PHP", "php", "readme.php")

node = ["node", "--input-type=module"]
check(node, "insufficient_funds contact_customer\nstop_recurring", "Decision failed catalog_integrity_failed", source=decision)
held = "held_for_review check_status_first"
check(node, held, "Lookup failed catalog_integrity_failed", source=status)
check(["venv/bin/python", "-I", "readme.py"], held, "Lookup failed")
check(["php", "readme.php"], held, "Lookup failed")
