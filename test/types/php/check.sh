#!/bin/sh
# Run from a Composer consumer that has pwngh/decline and dev-only PHPStan 2.x available.
set -eu
fixtures=$(cd "$(dirname "$0")" && pwd)
consumer=$(pwd)
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT

cp "$fixtures/consumer.php" "$fixtures/invalid.php" "$scratch/"
cat > "$scratch/phpstan.neon" <<EOF
includes:
    - "$consumer/vendor/pwngh/decline/clients/php/phpstan/extension.neon"
parameters:
    level: max
EOF
stan=${PHPSTAN_BIN:-"$consumer/vendor/bin/phpstan"}
"$stan" analyse --no-progress -c "$scratch/phpstan.neon" "$scratch/consumer.php" "$@"
if "$stan" analyse --no-progress -c "$scratch/phpstan.neon" --error-format=json "$scratch/invalid.php" > "$scratch/errors.json" 2> "$scratch/stderr" ; then
    echo "PHPStan accepted the invalid calls." >&2
    exit 1
fi
php -r '
    $report = json_decode(file_get_contents($argv[1]), true, 512, JSON_THROW_ON_ERROR) ;
    $file = array_values($report["files"]) ;
    $messages = $file[0]["messages"] ?? [] ;
    $expected = ["argument.type", "argument.type", "method.notFound", "argument.type", "offsetAccess.notFound", "identical.alwaysFalse", "identical.alwaysFalse",
                 "argument.type", "argument.type", "argument.type", "argument.type", "offsetAccess.notFound",
                 "argument.type", "offsetAccess.notFound", "offsetAccess.notFound",
                 "offsetAccess.notFound", "offsetAccess.notFound"] ;
    if ($report["errors"] || count($file) !== 1 || array_column($messages, "identifier") !== $expected)
    {
        fwrite(STDERR, json_encode($report) . PHP_EOL) ;
        exit(1) ;
    }
    echo "PHPStan rejected the numeric codes, invalid field, missing method, mistyped source key, invented action, impossible Stripe result, decoded Elavon XML and absent decision fields." . PHP_EOL ;
' "$scratch/errors.json"
