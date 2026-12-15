#!/bin/sh
# Vendor packages live only in this temporary consumer.
set -eu
root=$(CDPATH='' cd -- "$(dirname "$0")/.." && pwd)
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
archive=$(npm pack "$root" --pack-destination "$scratch" --silent)
npm install --prefix "$scratch" --ignore-scripts --no-save --no-audit --no-fund "$scratch/$archive" \
  stripe@23.3.0 braintree@3.41.1 @adyen/api-library@32.3.0 square@47.0.0 \
  @paypal/paypal-server-sdk@2.5.0 authorizenet@1.0.10
cp "$root/docs/examples/sdk-replies.mjs" "$root/test/sdk-requests.mjs" "$root/test/sdk-recipes.mjs" "$scratch"
node "$scratch/sdk-recipes.mjs"
