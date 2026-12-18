#!/usr/bin/env bash
# Install local distribution archives with empty package caches.
set -euo pipefail

types=false
if [[ ${1:-} == --types ]]; then
    types=true
    shift
fi
artifacts=
if (( $# )); then
    if [[ $# != 2 || $1 != --artifacts || -z $2 ]]; then
        echo "Usage: bash test/install-clients.sh [--types] [--artifacts NEW_DIRECTORY]" >&2
        exit 2
    fi
    case $2 in
        /*) artifacts=$2 ;;
        *) artifacts=$PWD/$2 ;;
    esac
fi

root=$(cd "$(dirname "$0")/.." && pwd)
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
cd "$scratch"

export npm_config_cache="$scratch/npm-cache"
export npm_config_offline=true
export PIP_NO_INDEX=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
export COMPOSER_HOME="$scratch/composer-home" COMPOSER_DISABLE_NETWORK=1
export COMPOSER_MIRROR_PATH_REPOS=1
export DECLINE_XML='<txn><ssl_result>0</ssl_result><ssl_result_message>PARTIAL APPROVAL</ssl_result_message></txn>'
export DECLINE_INSPECTION='{"processor":"braintree","response":{"processorResponseCode":"2001","merchantAdviceCode":"21"}}'
export DECLINE_CHECKOUT='{"processor":"stripe","response":{"error":{"type":"card_error","code":"card_declined","decline_code":"incorrect_cvc"}}}'
export DECLINE_SCOPE='{"processor":"authorize.net","api":"json","field":"transactionResponse.responseCode"}'
export DECLINE_DECISION='{"processor":"authorize.net","field":"transactionResponse.errors[].errorCode","code":"27","avs":"Y"}'
export DECLINE_RAW_DECISION='{"processor":"authorize.net","operation":"transaction","response":{"transactionResponse":{"responseCode":"2","errors":[{"errorCode":"27"}],"avsResultCode":"Y"}}}'

archive=$(cd "$root" && npm pack --silent --pack-destination "$scratch")
for guide in skills/decline/SKILL.md skills/decline/references/registration.md; do
    tar -xOf "$scratch/$archive" "package/$guide" | cmp - "$root/$guide"
done
npm install --ignore-scripts --no-audit --no-fund "./$archive"
node --input-type=module > js.json <<'JS'
import {decide, decline, lookup} from '@pwngh/decline';
const scope = JSON.parse(process.env.DECLINE_SCOPE);
const sale = decline.elavon.sale(process.env.DECLINE_XML);
const statuses = ['4', '04', 4].map((code) => [
  decline.authorizeNet.status({code}),
  lookup({...scope, code}),
]);
const inspection = decline.inspect(JSON.parse(process.env.DECLINE_INSPECTION));
const text = decline.customerText(JSON.parse(process.env.DECLINE_CHECKOUT));
const input = JSON.parse(process.env.DECLINE_DECISION);
const first = decide(input);
const original = structuredClone(first);
first.sources[0].quote = 'changed';
first.usedContext.length = 0;
const decisions = [original, decline.decide(input)];
const rawInput = JSON.parse(process.env.DECLINE_RAW_DECISION);
const raw = decline.decide(rawInput);
const rawDecision = structuredClone(raw.primaryDecision);
for (const source of raw.primaryDecision.sources) source.quote = 'changed';
const rawReports = [raw.report, decline.inspect(rawInput)];
const batch = decline.inspectBatch([rawInput, null]);
const detection = decline.detectAndInspect(rawInput.response);
console.log(JSON.stringify({sale, statuses, inspection, text, decisions, rawDecision, rawReports, batch, detection}));
JS

echo '{"transactionResponse":{"responseCode":"4"}}' | ./node_modules/.bin/decline inspect --processor authorize.net --operation transaction > cli-inspect.json
echo '{"processor":"authorize.net","api":"json","field":"transactionResponse.responseCode","code":"4"}' | ./node_modules/.bin/decline lookup > cli-lookup.json

# The README's offline install from a checkout copies the package, then answers like the tarball.
mkdir npm-checkout-consumer
(
    cd npm-checkout-consumer
    echo '{"private": true}' > package.json
    npm install --offline --install-links "$root"
    test ! -L node_modules/@pwngh/decline
    cmp node_modules/@pwngh/decline/data/catalog.json "$root/data/catalog.json"
    echo '{"processor":"authorize.net","api":"json","field":"transactionResponse.responseCode","code":"4"}' |
        ./node_modules/.bin/decline lookup | cmp - ../cli-lookup.json
)

python3 -m venv venv
sdist=$(PYTHONPATH="$root/scripts" venv/bin/python -B -c 'from build_python import build_sdist; print(build_sdist("."))')
venv/bin/python -m pip wheel --wheel-dir . "./$sdist"
venv/bin/python -m pip install --no-index --find-links . "decline==$(node -p 'require(process.argv[1]).version' "$root/package.json")"
venv/bin/python -I > python.json <<'PY'
import json
import os
from copy import deepcopy
from decline import decide, decline, inspect, lookup

scope = json.loads(os.environ["DECLINE_SCOPE"])
sale = decline.elavon.sale(os.environ["DECLINE_XML"])
statuses = []
for code in ("4", "04", 4):
    named = decline.authorize_net.status({"code": code})
    statuses.append([named, lookup({**scope, "code": code})])
inspection = inspect(json.loads(os.environ["DECLINE_INSPECTION"]))
text = decline.customer_text(json.loads(os.environ["DECLINE_CHECKOUT"]))
args = json.loads(os.environ["DECLINE_DECISION"])
first = decide(args)
original = deepcopy(first)
first["sources"][0]["quote"] = "changed"
first["usedContext"].clear()
decisions = [original, decline.decide(args)]
raw_input = json.loads(os.environ["DECLINE_RAW_DECISION"])
raw = decline.decide(raw_input)
raw_decision = deepcopy(raw["primaryDecision"])
for source in raw["primaryDecision"]["sources"]:
    source["quote"] = "changed"
print(json.dumps({"sale": sale, "statuses": statuses, "inspection": inspection, "text": text, "decisions": decisions,
                  "rawDecision": raw_decision, "rawReports": [raw["report"], inspect(raw_input)],
                  "batch": decline.inspect_many([raw_input, None]),
                  "detection": decline.detect_and_inspect(raw_input["response"])}))
PY

# GitHub dist downloads use Git's export rules. Composer also reads archive.exclude.
git -C "$root" archive --worktree-attributes --format=zip HEAD > decline-git.zip
composer --working-dir="$root" archive --format=zip --file=decline-composer --dir="$scratch" --no-interaction
mkdir checkout-consumer
(
    cd checkout-consumer
    composer init --name=example/consumer --no-interaction
    composer config repositories.packagist.org false
    composer config repositories.decline path "$root"
    composer require 'pwngh/decline:@dev' --no-interaction --no-plugins --no-scripts
    test ! -e vendor/pwngh/decline/docs
    php -r '
        require "vendor/autoload.php" ;
        $status = \Decline\decline()->authorizeNet->status(["code" => "4"]) ;
        exit($status["reason"] === "held_for_review" ? 0 : 1) ;
    '
)

# Supply Composer with the archived manifest and the version it resolved from the checkout.
python3 -I - <<'PYTHON'
import json
import zipfile
from pathlib import Path

archive = Path("decline-composer.zip").resolve()
with zipfile.ZipFile(archive) as dist:
    package = json.loads(dist.read("composer.json"))
packages = json.loads(Path("checkout-consumer/composer.lock").read_bytes())["packages"]
version = next(item["version"] for item in packages if item["name"] == "pwngh/decline")
package.setdefault("version", version)
package["dist"] = {"type": "zip", "url": str(archive)}
consumer = {
    "name": "example/dist-consumer",
    "repositories": [{"type": "package", "package": package}, {"packagist.org": False}],
    "require": {"pwngh/decline": version},
}
Path("composer.json").write_text(json.dumps(consumer), encoding="utf-8")
PYTHON
composer update --prefer-dist --no-interaction --no-plugins --no-scripts
php > php.json <<'PHP'
<?php
require __DIR__ . '/vendor/autoload.php' ;
$client = \Decline\decline() ;
$scope = json_decode(getenv('DECLINE_SCOPE'), true, 512, JSON_THROW_ON_ERROR) ;
$sale = $client->elavon->sale(getenv('DECLINE_XML')) ;
$statuses = [] ;
foreach (['4', '04', 4] as $code)
{
    $named = $client->authorizeNet->status(['code' => $code]) ;
    $statuses[] = [$named, \Decline\lookup($scope + ['code' => $code])] ;
}
$inspection = \Decline\inspect(json_decode(getenv('DECLINE_INSPECTION'), false, 512, JSON_THROW_ON_ERROR)) ;
$text = \Decline\customerText(json_decode(getenv('DECLINE_CHECKOUT'), false, 512, JSON_THROW_ON_ERROR)) ;
$args = json_decode(getenv('DECLINE_DECISION'), false, 512, JSON_THROW_ON_ERROR) ;
$first = \Decline\decide($args) ;
$original = $first ;
$first['sources'][0]['quote'] = 'changed' ;
$first['usedContext'] = [] ;
$decisions = [$original, \Decline\decide(get_object_vars($args))] ;
$rawInput = json_decode(getenv('DECLINE_RAW_DECISION'), false, 512, JSON_THROW_ON_ERROR) ;
$raw = \Decline\decide($rawInput) ;
$rawDecision = $raw['primaryDecision'] ;
foreach (array_keys($raw['primaryDecision']['sources']) as $index)
{
    $raw['primaryDecision']['sources'][$index]['quote'] = 'changed' ;
}
$rawReports = [$raw['report'], \Decline\inspect($rawInput)] ;
$batch = \Decline\inspectBatch([$rawInput, null]) ;
$detection = \Decline\detectAndInspect($rawInput->response) ;
echo json_encode(compact('sale', 'statuses', 'inspection', 'text', 'decisions', 'rawDecision', 'rawReports', 'batch', 'detection'), JSON_THROW_ON_ERROR) ;
PHP

python3 -I - "$archive" "$sdist" "$root/data/catalog.json" <<'PY'
import hashlib
import json
import stat
import sys
import tarfile
import zipfile
from pathlib import Path

npm_archive, source_archive, catalog_path = sys.argv[1:]
catalog = Path(catalog_path).read_bytes()

def check_members(package, archive, catalog_member, prefix=""):
    tar = isinstance(archive, tarfile.TarFile)
    names = archive.getnames() if tar else archive.namelist()
    for name in names:
        if name.rstrip("/") == prefix + "docs" or name.startswith(prefix + "docs/"):
            raise AssertionError(f"{package} contains site documentation: {name}")
    member = prefix + catalog_member
    vector_member = member.replace("catalog.json", "merchant-test-vectors.json")
    assert names.count(vector_member) == 1
    vectors = archive.extractfile(vector_member).read() if tar else archive.read(vector_member)
    assert vectors == Path(catalog_path).with_name("merchant-test-vectors.json").read_bytes()
    assert json.loads(vectors)["dataVersion"] == json.loads(catalog)["dataVersion"]
    count = names.count(member)
    if count != 1:
        raise AssertionError(f"{package}: expected one {member}, found {count}")
    if tar:
        info = archive.getmember(member)
        is_file = info.isfile()
    else:
        info = archive.getinfo(member)
        # Some ZIP writers record only permissions and omit the Unix file type.
        mode = stat.S_IFMT(info.external_attr >> 16) if info.create_system == 3 else 0
        is_file = not info.is_dir() and mode in (0, stat.S_IFREG)
    if not is_file:
        raise AssertionError(f"{package}: {member} must be a regular file")
    with (archive.extractfile(info) if tar else archive.open(info)) as file:
        if file.read() != catalog:
            raise AssertionError(f"{package}: {member} differs from the repository's data/catalog.json")

# A source download must still install offline via npm or pip. PKG-INFO is
# generated during the sdist build, so it has no corresponding source file.
required = {"composer.json", "clients/php/decline.php", "Dockerfile", ".dockerignore"}
source_prefix = source_archive[:-len(".tar.gz")] + "/"
for package, prefix in ((npm_archive, "package/"), (source_archive, source_prefix)):
    with tarfile.open(package) as archive:
        check_members(package, archive, "data/catalog.json", prefix)
        required.update(entry.name[len(prefix):] for entry in archive
                        if entry.isfile() and entry.name != source_prefix + "PKG-INFO")

scripts = {"scripts/build_python.py", "scripts/http_gateway.py", "scripts/http_pins.py",
           "scripts/release_cbom.py", "scripts/release_manifest.py", "scripts/verify_attestation.py"}
for name in ("decline-git.zip", "decline-composer.zip"):
    with zipfile.ZipFile(name) as dist:
        files = {item.filename for item in dist.infolist() if not item.is_dir()}
    assert required <= files, (name, "missing installation inputs", sorted(required - files))
    forbidden = {".git", ".github", "docs", "examples", "test", "PLAN.md"}
    extra = {path.split("/", 1)[0] for path in files} & forbidden
    assert not extra, (name, "unexpected tooling", sorted(extra))
    actual = {path for path in files if path.startswith("scripts/")}
    assert actual == scripts, (name, "script mismatch", sorted(actual ^ scripts))

wheel, = Path.cwd().glob("decline-*.whl")
for package, member in ((wheel, "decline/catalog.json"), ("decline-composer.zip", "data/catalog.json")):
    with zipfile.ZipFile(package) as archive:
        check_members(package, archive, member)
release = json.loads(catalog)["dataVersion"]
with tarfile.open(npm_archive) as tar:
    package = json.load(tar.extractfile("package/package.json"))
    assert (package["name"], package["version"]) == ("@pwngh/decline", release)
with zipfile.ZipFile("decline-composer.zip") as dist:
    package = json.loads(dist.read("composer.json"))
    assert (package["name"], package["version"]) == ("pwngh/decline", release)
installed = json.loads(Path("vendor/composer/installed.json").read_bytes())["packages"]
php_package = next(item for item in installed if item["name"] == "pwngh/decline")
assert php_package["installation-source"] == "dist", "Expected a Composer distribution install"
assert php_package["dist"]["url"] == str(Path("decline-composer.zip").resolve()), "Composer installed another archive"
version = json.loads(catalog)["dataVersion"]
print(f"All four package archives contain catalog {version} (SHA-256 {hashlib.sha256(catalog).hexdigest()}).")

def result(language):
    return json.loads(Path(f"{language}.json").read_bytes())

results = result("js")
for language in ("python", "php"):
    assert results == result(language), f"{language} differs from JavaScript"

assert results["text"] == "Please check your card’s security code."
payment = results["sale"]
assert payment["reason"] == "partial_approval"
assert payment["sources"] and payment["dataVersion"] == version

statuses = results["statuses"]
for named, generic in statuses:
    assert named == generic, "Named status differs from generic lookup"
held, unknown, invalid = (named for named, generic in statuses)
assert result("cli-lookup") == result("cli-inspect")["primary"] == held
assert held["code"] == "4" and held["reason"] == "held_for_review"
assert held["baseAction"] == "check_status_first" and held["sources"]
assert held["dataVersion"] == payment["dataVersion"]
assert unknown == {"reason": "unknown", "code": "04", "dataVersion": held["dataVersion"]}
assert invalid == {"error": "invalid_input"}
inspection = results["inspection"]
assert inspection["primary"]["reason"] == "insufficient_funds"
assert inspection["signals"][1]["result"]["baseAction"] == "stop_recurring"
first, fresh = results["decisions"]
assert first == fresh and first["usedContext"] == ["avs"] and first["sources"][0]["quote"] != "changed"
assert first["reason"] == "avs_mismatch" and first["action"] == "reverify_card"
assert "two fields disagree" in first["staffText"] and first["dataVersion"] == version
assert results["rawDecision"] == fresh
raw_report, direct_report = results["rawReports"]
assert raw_report == direct_report and raw_report["primary"]["code"] == "27"
assert results["batch"] == [direct_report, {"error": "invalid_input"}]
assert results["detection"] == {**direct_report, "detectedOperation": "authorizeNet.transaction"}
print("All three installed clients passed lookup, wire, batch and detected inspection, customer guidance, and decisions.")
PY

venv/bin/python -I "$root/test/replay-merchant-vectors.py" "$root/data/merchant-test-vectors.json"

if [[ $types == true ]]; then
    python3 -I "$root/test/readme-examples.py"
    python3 -I "$root/test/guide-examples.py"
    cp -R "$root/examples/safety" .
    node safety/check.mjs ./safety/merchant.mjs
    cp "$root/test/types/javascript/consumer.mts" .
    tsc=$(command -v "${TSC:-tsc}")
    type_roots=$(dirname "$tsc")/../@types
    for exact in false true; do
        "$tsc" --strict --exactOptionalPropertyTypes "$exact" --noEmit --module NodeNext --moduleResolution NodeNext \
            --allowJs --typeRoots "$type_roots" --types node consumer.mts readme-*.mts guide_*.mts
    done
    cp "$root/docs/examples/sdk-replies.mjs" .
    "$tsc" --strict --noEmit --module NodeNext --allowJs --checkJs --typeRoots "$type_roots" --types node \
        guide_*.mjs braintree-advice.mjs sdk-replies.mjs safety/*.mjs
    cp "$root/test/types/python/"*.py "$root/test/types/python/pyrightconfig.json" .
    venv/bin/python -I positive.py
    "${MYPY:-mypy}" --strict --warn-unused-ignores --python-executable "$PWD/venv/bin/python" positive.py negative.py readme.py guide_*.py
    "${PYRIGHT:-pyright}" -p pyrightconfig.json --pythonpath "$PWD/venv/bin/python" readme.py guide_*.py
    sh "$root/test/types/php/check.sh" "$PWD/readme.php" "$PWD"/guide_*.php
    sh "$root/test/types/psalm/check.sh" "$PWD/readme.php" "$PWD"/guide_*.php
fi

if [[ -n $artifacts ]]; then
    mkdir -- "$artifacts"
    cp -- "$archive" "$sdist" ./decline-*.whl decline-composer.zip "$artifacts/"
fi
