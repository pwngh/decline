<?php
declare(strict_types=1) ;

namespace Decline ;

function decline(): \stdClass
{
    static $providers ;
    if ($providers === null)
    {
        require_once __DIR__ . '/responses.php' ;
        $providers = Internal\responseHelpers() ;
    }
    return (object) $providers ;
}

function inspect(mixed $input = null): array
{
    require_once __DIR__ . '/inspection.php' ;
    return Internal\inspectResponse($input) ;
}

function inspectBatch(mixed $items): array
{
    require_once __DIR__ . '/inspection.php' ;
    return Internal\inspectBatchResponses($items) ;
}

function detectAndInspect(mixed $input): array
{
    require_once __DIR__ . '/inspection.php' ;
    return Internal\detectOperationAndInspect($input) ;
}

/** Return a field decision or inspect a response and explain its primary signal. */
function decide(mixed $input = null): array
{
    require_once __DIR__ . '/decision.php' ;
    $members = $input instanceof \stdClass ? get_object_vars($input) : $input ;
    if (is_array($members) && array_key_exists('response', $members))
    {
        return Internal\responseDecision(inspect($input)) ;
    }
    return Internal\fieldDecision($input) ;
}

/** Return reviewed checkout text for a supported response, or null. */
function customerText(mixed $input = null): ?string
{
    require_once __DIR__ . '/customer-text.php' ;
    return Internal\stripeCustomerText($input) ;
}

/** @internal Only internal readers share parsed objects. */
function catalog(bool $shared = false): \stdClass
{
    $path = dirname(__DIR__, 2) . '/data/catalog.json' ;
    if (!$shared)
    {
        $source = file_get_contents($path) ;
        if ($source === false)
        {
            throw new \RuntimeException('Cannot read the decline catalog.') ;
        }
        return json_decode($source, false, 512, JSON_THROW_ON_ERROR) ;
    }

    static $previous, $parsed ;
    clearstatcache(true, $path) ;
    $metadata = stat($path) ;
    if ($metadata !== false && catalogFileVersion($metadata) === $previous)
    {
        return $parsed ;
    }

    $file = fopen($path, 'rb') ;
    if ($file === false)
    {
        throw new \RuntimeException('Cannot read the decline catalog.') ;
    }
    try
    {
        $metadata = fstat($file) ;
        $source = stream_get_contents($file) ;
        if ($metadata === false || $source === false)
        {
            throw new \RuntimeException('Cannot read the decline catalog.') ;
        }
        $catalog = json_decode($source, false, 512, JSON_THROW_ON_ERROR) ;
        $previous = catalogFileVersion($metadata) ;
        $parsed = $catalog ;
        return $catalog ;
    }
    finally
    {
        fclose($file) ;
    }
}

/** @internal */
function catalogFileVersion(array $metadata): array
{
    return [$metadata['dev'], $metadata['ino'], $metadata['size'], $metadata['mtime']] ;
}

function processors(): array
{
    return catalogValue(catalog(true)->processors) ;
}

function lookup($input = null): array
{
    return lookupIn($input) ;
}

/** @internal Reuse one catalog snapshot across a response's lookups. */
function lookupIn(mixed $input, ?\stdClass $catalog = null): array
{
    if ($input instanceof \stdClass)
    {
        $input = get_object_vars($input) ;
    }
    if (!is_array($input))
    {
        return ['error' => 'invalid_input'] ;
    }

    $required = ['processor', 'field', 'code'] ;
    $allowed = [...$required, 'api'] ;
    $keys = array_keys($input) ;

    $missing = array_diff($required, $keys) ;
    $unexpected = array_diff($keys, $allowed) ;
    if ($missing || $unexpected)
    {
        return ['error' => 'invalid_input'] ;
    }
    foreach ($input as $value)
    {
        if (!is_string($value) || $value === '' || strlen($value) > 128)
        {
            return ['error' => 'invalid_input'] ;
        }
    }

    ['processor' => $processor, 'field' => $field, 'code' => $code] = $input ;
    if (preg_match('/[^\x20-\x7E]/', $code))
    {
        return ['error' => 'invalid_input'] ;
    }

    $catalog ??= catalog(true) ;
    $source = null ;
    foreach ($catalog->processors as $row)
    {
        if ($row->processor !== $processor || !property_exists($row->fields, $field)
            || (isset($input['api']) && $row->api !== $input['api']))
        {
            continue ;
        }
        if ($source !== null)
        {
            return ['error' => 'invalid_input'] ;
        }
        $source = $row ;
    }
    if ($source === null)
    {
        return ['error' => 'invalid_input'] ;
    }
    $pattern = $source->codePatterns->{$field} ?? '[0-9]{1,2}' ;
    // A nonprinting delimiter leaves punctuation in the catalog pattern intact.
    if (!preg_match("\x1f\\A(?:{$pattern})\\z\x1f", $code))
    {
        return ['error' => 'invalid_input'] ;
    }

    $scope = $catalog->entriesByScope->{"{$processor}|{$source->api}|{$field}"} ?? null ;
    $entry = $scope->exact->{$code} ?? null ;
    if ($entry === null && preg_match('/^[0-9]+$/D', $code) === 1)
    {
        foreach ($scope->ranges ?? [] as $row)
        {
            $bounds = $row->codeRange ;
            if (strlen($code) === strlen($bounds->first) &&
                strcmp($code, $bounds->first) >= 0 && strcmp($code, $bounds->last) <= 0)
            {
                $entry = $row ;
                break ;
            }
        }
    }
    if ($entry !== null)
    {
        $result = catalogValue($entry) ;
        unset($result['sourceIds']) ;
        $result['sources'] = array_map(
            static fn (int $id) => catalogValue($catalog->sources[$id]), $entry->sourceIds
        ) ;
        $result['code'] = $code ;
        $result['dataVersion'] = $catalog->dataVersion ;
        return $result ;
    }
    return ['reason' => 'unknown', 'code' => $code, 'dataVersion' => $catalog->dataVersion] ;
}

/** @internal Preserve JSON objects that PHP would otherwise encode as lists. */
function catalogValue($value)
{
    if (!is_array($value) && !($value instanceof \stdClass))
    {
        return $value ;
    }

    $fields = [] ;
    foreach ($value as $key => $field)
    {
        $fields[$key] = catalogValue($field) ;
    }
    if ($value instanceof \stdClass && array_values($fields) === $fields)
    {
        return (object) $fields ;
    }
    return $fields ;
}
