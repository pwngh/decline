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
console.log(JSON.stringify({sale, statuses}));
JS

python3 -m venv venv
venv/bin/python -m pip install "$root"
venv/bin/python -I > python.json <<'PY'
import json
import os
from decline import decline, lookup

scope = json.loads(os.environ["DECLINE_SCOPE"])
sale = decline.elavon.sale(os.environ["DECLINE_XML"])
statuses = []
for code in ("4", "04", 4):
    named = decline.authorize_net.status({"code": code})
    statuses.append([named, lookup({**scope, "code": code})])
print(json.dumps({"sale": sale, "statuses": statuses}))
PY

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
echo json_encode(['sale' => $sale, 'statuses' => $statuses], JSON_THROW_ON_ERROR) ;
PHP

python3 -I - <<'PY'
import json
from pathlib import Path

def result(language):
    return json.loads(Path(f"{language}.json").read_bytes())

results = result("js")
for language in ("python", "php"):
    assert results == result(language), f"{language} differs from JavaScript"

payment = results["sale"]
assert payment["reason"] == "partial_approval"
assert payment["sources"] and payment["dataVersion"]

statuses = results["statuses"]
for named, generic in statuses:
    assert named == generic, "Named status differs from generic lookup"
held, unknown, invalid = (named for named, generic in statuses)
assert held["code"] == "4" and held["reason"] == "held_for_review"
assert held["baseAction"] == "check_status_first" and held["sources"]
assert held["dataVersion"] == payment["dataVersion"]
assert unknown == {"reason": "unknown", "code": "04", "dataVersion": held["dataVersion"]}
assert invalid == {"error": "invalid_input"}
print("All three installed clients passed the XML and Authorize.net lookup checks.")
PY
