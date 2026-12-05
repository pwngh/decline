#!/usr/bin/env bash
# Install from local sources with empty package caches.
set -euo pipefail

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

archive=$(cd "$root" && npm pack --silent --pack-destination "$scratch")
npm install --ignore-scripts --no-audit --no-fund "./$archive"
node --input-type=module > js.json <<'JS'
import {decline, lookup} from 'decline';
const scope = JSON.parse(process.env.DECLINE_SCOPE);
const sale = decline.elavon.sale(process.env.DECLINE_XML);
const statuses = ['4', '04', 4].map((code) => [
  decline.authorizeNet.status({code}),
  lookup({...scope, code}),
]);
const inspection = decline.inspect(JSON.parse(process.env.DECLINE_INSPECTION));
const text = decline.customerText(JSON.parse(process.env.DECLINE_CHECKOUT));
console.log(JSON.stringify({sale, statuses, inspection, text}));
JS

echo '{"transactionResponse":{"responseCode":"4"}}' | ./node_modules/.bin/decline inspect --processor authorize.net --operation transaction > cli-inspect.json
echo '{"processor":"authorize.net","api":"json","field":"transactionResponse.responseCode","code":"4"}' | ./node_modules/.bin/decline lookup > cli-lookup.json

python3 -m venv venv
sdist=$(PYTHONPATH="$root/scripts" venv/bin/python -B -c 'from build_python import build_sdist; print(build_sdist("."))')
venv/bin/python -m pip wheel --wheel-dir . "./$sdist"
venv/bin/python -m pip install ./decline-*.whl
venv/bin/python -I > python.json <<'PY'
import json
import os
from decline import decline, inspect, lookup

scope = json.loads(os.environ["DECLINE_SCOPE"])
sale = decline.elavon.sale(os.environ["DECLINE_XML"])
statuses = []
for code in ("4", "04", 4):
    named = decline.authorize_net.status({"code": code})
    statuses.append([named, lookup({**scope, "code": code})])
inspection = inspect(json.loads(os.environ["DECLINE_INSPECTION"]))
text = decline.customer_text(json.loads(os.environ["DECLINE_CHECKOUT"]))
print(json.dumps({"sale": sale, "statuses": statuses, "inspection": inspection, "text": text}))
PY

composer --working-dir="$root" archive --format=zip --file=decline-composer --dir="$scratch" --no-interaction
composer init --name=example/consumer --no-interaction
composer config repositories.packagist.org false
composer config repositories.decline path "$root"
composer require 'pwngh/decline:@dev' --no-interaction --no-plugins --no-scripts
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
echo json_encode(['sale' => $sale, 'statuses' => $statuses, 'inspection' => $inspection, 'text' => $text], JSON_THROW_ON_ERROR) ;
PHP

python3 -I - "$archive" "$sdist" <<'PY'
import json
import sys
import tarfile
import zipfile
from pathlib import Path

def check_members(archive, names, prefix=""):
    for name in names:
        if name.rstrip("/") == prefix + "docs" or name.startswith(prefix + "docs/"):
            raise AssertionError(f"{archive} contains site documentation: {name}")

npm_archive, source_archive = sys.argv[1:]
with tarfile.open(npm_archive) as archive:
    check_members(npm_archive, archive.getnames(), "package/")
with tarfile.open(source_archive) as archive:
    check_members(source_archive, archive.getnames(), source_archive[:-len(".tar.gz")] + "/")
for package in (next(Path.cwd().glob("decline-*.whl")), Path("decline-composer.zip")):
    with zipfile.ZipFile(package) as archive:
        check_members(package, archive.namelist())
assert not Path("vendor/pwngh/decline/docs").exists(), "Composer mirror contains site documentation"

def result(language):
    return json.loads(Path(f"{language}.json").read_bytes())

results = result("js")
for language in ("python", "php"):
    assert results == result(language), f"{language} differs from JavaScript"

assert results["text"] == "Please check your card’s security code."
payment = results["sale"]
assert payment["reason"] == "partial_approval"
assert payment["sources"] and payment["dataVersion"]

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
print("All three installed clients passed lookup, wire, inspection and customer guidance checks.")
PY

venv/bin/python -I "$root/test/replay-merchant-vectors.py" "$root/docs/merchant-test-vectors.json"

if [[ ${1:-} == --types ]]; then
    cp "$root/test/types/javascript/consumer.mts" .
    "${TSC:-tsc}" --strict --noEmit --module NodeNext --moduleResolution NodeNext consumer.mts
    cp "$root/test/types/python/"*.py .
    venv/bin/python -I positive.py
    "${MYPY:-mypy}" --strict --warn-unused-ignores --python-executable "$PWD/venv/bin/python" positive.py negative.py
    sh "$root/test/types/php/check.sh"
fi
