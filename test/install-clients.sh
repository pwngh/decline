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

archive=$(cd "$root" && npm pack --silent --pack-destination "$scratch")
npm install --ignore-scripts --no-audit --no-fund "./$archive"
node --input-type=module > js.json <<'JS'
import {decline} from 'decline';
console.log(JSON.stringify(decline.elavon.sale(process.env.DECLINE_XML)));
JS

python3 -m venv venv
venv/bin/python -m pip install "$root"
venv/bin/python -I > python.json <<'PY'
import json
import os
from decline import decline

print(json.dumps(decline.elavon.sale(os.environ["DECLINE_XML"])))
PY

composer init --name=example/consumer --no-interaction
composer config repositories.packagist.org false
composer config repositories.decline path "$root"
composer require 'pwngh/decline:@dev' --no-interaction --no-plugins --no-scripts
php > php.json <<'PHP'
<?php
require __DIR__ . '/vendor/autoload.php' ;
$result = \Decline\decline()->elavon->sale(getenv('DECLINE_XML')) ;
echo json_encode($result, JSON_THROW_ON_ERROR) ;
PHP

python3 - <<'PY'
import json
from pathlib import Path

def result(language):
    return json.loads(Path(f"{language}.json").read_bytes())

payment = result("js")
assert payment == result("python") == result("php")
assert payment["reason"] == "partial_approval"
assert payment["sources"] and payment["dataVersion"]
print("All three installed clients returned the same sourced partial approval.")
PY
