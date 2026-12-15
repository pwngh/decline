<?php
declare(strict_types=1) ;

namespace Decline {
    function hash(...$arguments)
    {
        $GLOBALS['hashes'][] = $arguments[0] ;
        return \hash(...$arguments) ;
    }

    function json_decode(...$arguments)
    {
        $GLOBALS['decodes'] = ($GLOBALS['decodes'] ?? 0) + 1 ;
        return \json_decode(...$arguments) ;
    }
}

namespace {
    // test_catalog_pins.py copies this script and the client into a temporary directory.
    require __DIR__ . '/clients/php/decline.php' ;

    function check(bool $value, string $message): void
    {
        if (!$value) throw new RuntimeException($message) ;
    }

    $key = ['processor' => 'test', 'field' => '0', 'code' => '1'] ;
    $failed = ['error' => 'catalog_integrity_failed'] ;
    $path = 'data/catalog.json' ;
    $old = file_get_contents($path) ;
    $new = file_get_contents('data/next.json') ;
    $pin = ['expectedCatalogSha256' => hash('sha256', $old)] ;
    $next = ['expectedCatalogSha256' => hash('sha256', $new)] ;

    Decline\catalog(true)->sources[0]->quote = 'unverified' ;
    $decodes = 0 ;
    $hashes = [] ;
    $row = Decline\lookup($key, $pin) ;
    $row['sources'][0]['quote'] = 'changed' ;
    $profiles = Decline\processors($pin) ;
    unset($profiles[0]['fields']->{'0'}) ;
    check(Decline\lookup($key, $pin)['sources'][0]['quote'] === 'old', 'Caller mutation leaked') ;
    check(Decline\lookup($key, $next) === $failed, 'Wrong per-call pin accepted') ;
    putenv('DECLINE_CATALOG_SHA384=' . strtoupper(hash('sha384', $old))) ;
    check(Decline\lookup($key, $pin)['dataVersion'] === 'old', 'Both pins should match') ;
    putenv('DECLINE_CATALOG_SHA256=' . $next['expectedCatalogSha256']) ;
    check(Decline\lookup($key, $pin) === $failed, 'Conflicting pins accepted') ;
    putenv('DECLINE_CATALOG_SHA256') ;
    putenv('DECLINE_CATALOG_SHA384=' . str_repeat('0', 96)) ;
    check(Decline\lookup($key, $pin) === $failed, 'Wrong SHA384 accepted') ;
    putenv('DECLINE_CATALOG_SHA384') ;
    check($decodes === 1 && $hashes === ['sha256', 'sha384'], 'Repeated digest or decode') ;

    file_put_contents($path, $new) ;
    touch($path, 1000) ;
    check(Decline\lookup($key, $pin) === $failed, 'Missed same-size overwrite') ;
    check(Decline\lookup($key, $next)['dataVersion'] === 'new', 'New snapshot not loaded') ;
    file_put_contents('data/next.json', $old) ;
    touch('data/next.json', 1000) ;
    rename('data/next.json', $path) ;
    check(Decline\lookup($key, $next) === $failed, 'Missed file replacement') ;
    check(Decline\lookup($key, $pin)['dataVersion'] === 'old', 'Restored snapshot not loaded') ;
    file_put_contents($path, 'null') ;
    check(Decline\lookup($key, ['expectedCatalogSha256' => hash('sha256', 'null')]) === $failed, 'Invalid catalog accepted') ;
    unlink($path) ;
    check(Decline\lookup($key, $pin) === $failed, 'Missing catalog accepted') ;

    // A separate deployment process can switch the data directory without
    // invalidating this worker's PHP realpath cache.
    rename('data', 'old') ;
    mkdir('new') ;
    file_put_contents('old/catalog.json', $old) ;
    file_put_contents('new/catalog.json', $new) ;
    mkdir('deploy') ;
    symlink('../old', 'deploy/current') ;
    symlink('deploy/current', 'data') ;
    symlink('../new', 'deploy/swap') ;
    check(Decline\lookup($key, $pin)['dataVersion'] === 'old', 'Initial symlink failed') ;
    $switch = proc_open([PHP_BINARY, '-r', 'exit(rename("deploy/swap", "deploy/current") ? 0 : 1);'], [], $pipes) ;
    check(proc_close($switch) === 0, 'Could not switch data directory') ;
    check(Decline\lookup($key, $pin) === $failed, 'Missed data directory replacement') ;
    check(Decline\lookup($key, $next)['dataVersion'] === 'new', 'Switched snapshot not loaded') ;
}
