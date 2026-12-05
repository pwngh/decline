#!/bin/sh
# Run independent SDKs against the installed npm executable, outside the checkout.
set -eu
root=$(CDPATH='' cd -- "$(dirname "$0")/.." && pwd)
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
mkdir "$scratch/app" "$scratch/peers"
archive=$(npm pack "$root" --pack-destination "$scratch" --silent)
npm install --prefix "$scratch/app" --offline --ignore-scripts --no-save --no-audit --no-fund "$scratch/$archive"
npm install --prefix "$scratch/peers" --ignore-scripts --no-save --no-audit --no-fund \
  @modelcontextprotocol/client@2.4.0 @modelcontextprotocol/sdk@1.32.2
cp "$root/test/mcp-sdk.mjs" "$scratch/peers/proof.mjs"
node "$scratch/peers/proof.mjs" "$scratch/app"
