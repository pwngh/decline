<?php
declare(strict_types=1) ;

namespace Decline\Internal ;

use function Decline\inspect ;

require_once __DIR__ . '/wire.php' ;

function customerTextPolicy(): array
{
    static $policy ;
    if ($policy === null)
    {
        $source = file_get_contents(dirname(__DIR__) . '/customer-text.json') ;
        if ($source === false)
        {
            throw new \RuntimeException('Cannot read the decline customer text policy.') ;
        }
        $policy = json_decode($source, true, 512, JSON_THROW_ON_ERROR) ;
    }
    return $policy ;
}

function stripeCustomerText(mixed $input): ?string
{
    $request = isRecord($input) ? (array) $input : [] ;
    if (($request['processor'] ?? null) !== 'stripe' || !array_key_exists('response', $request)
        || array_diff(array_keys($request), ['processor', 'operation', 'response']))
    {
        return null ;
    }
    if (array_key_exists('operation', $request) && $request['operation'] !== 'error')
    {
        return null ;
    }

    $body = $request['response'] ;
    if (!isRecord($body) || array_keys((array) $body) !== ['error'])
    {
        return null ;
    }
    $error = ((array) $body)['error'] ;
    if (!isRecord($error))
    {
        return null ;
    }
    $policy = customerTextPolicy() ;
    $fields = ['type', 'code', 'decline_code'] ;
    $error = (array) $error ;
    if (array_diff(array_keys($error), [...$fields, ...$policy['diagnosticFields']]))
    {
        return null ;
    }

    foreach ($policy['diagnosticFields'] as $field)
    {
        if (isset($error[$field]) && !is_string($error[$field]))
        {
            return null ;
        }
    }

    // Only catalog fields enter inspection.
    $codes = [] ;
    foreach ($fields as $field)
    {
        if (!is_string($error[$field] ?? null))
        {
            return null ;
        }
        $codes[$field] = $error[$field] ;
    }
    $consistent = in_array($codes['code'], ['card_declined', $codes['decline_code']], true) ;
    if ($codes['type'] !== 'card_error' || !$consistent)
    {
        return null ;
    }

    $report = inspect([
        'processor' => 'stripe',
        'operation' => 'error',
        'response' => ['error' => $codes],
    ]) ;
    $primary = $report['primary'] ?? null ;
    if (($primary['field'] ?? null) !== 'error.decline_code' || count($report['signals']) !== 3)
    {
        return null ;
    }
    foreach ($report['signals'] as $signal)
    {
        if (empty($signal['result']['sources']))
        {
            return null ;
        }
    }

    $key = $policy['declines'][$primary['code']] ?? null ;
    return $key === null ? null : $policy['messages'][$key] ;
}
