#!/bin/sh
# Run the native SDK contract in a separate Composer consumer.
set -eu
root=$(CDPATH='' cd -- "$(dirname "$0")/.." && pwd)
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
cd "$scratch"
composer init --name=example/braintree-consumer --no-interaction
composer config repositories.decline path "$root"
composer require 'pwngh/decline:@dev' braintree/braintree_php:6.40.1 --no-interaction --no-plugins --no-scripts
php "$root/test/braintree-php.php"
