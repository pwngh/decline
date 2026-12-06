<?php
declare(strict_types=1) ;

namespace Decline\Internal ;

use function Decline\catalog ;

require_once __DIR__ . '/responses.php' ;

function inspectBatchResponses(mixed $items): array
{
    if (!is_array($items) || !array_is_list($items))
    {
        return ['error' => 'invalid_input'] ;
    }
    if ($items === [])
    {
        return [] ;
    }

    $catalog = catalog(true) ;
    $bindings = responseBindings() ;
    return array_map(static fn (mixed $item) => inspectResponse($item, $catalog, $bindings), $items) ;
}

function inspectResponse(mixed $input, ?\stdClass $catalog = null, ?array $bindings = null): array
{
    $invalid = ['error' => 'invalid_input'] ;
    $input = isRecord($input) ? recordProperties($input) : [] ;
    if (!is_string($input['processor'] ?? null) || !array_key_exists('response', $input)
        || array_diff(array_keys($input), ['processor', 'operation', 'response']))
    {
        return $invalid ;
    }
    $explicit = array_key_exists('operation', $input) ;
    if ($explicit && !is_string($input['operation']))
    {
        return $invalid ;
    }

    $operations = [] ;
    $bindings ??= responseBindings() ;
    foreach ($bindings as $name => $binding)
    {
        if ($binding['processor'] === $input['processor'] && $name !== 'authorizeNet.status')
        {
            [, $method] = explode('.', $name, 2) ;
            $operations[$method] = $name ;
        }
    }
    if (!$operations)
    {
        return $invalid ;
    }
    if (!$explicit && count($operations) > 1)
    {
        return ['error' => 'operation_required', 'operations' => array_keys($operations)] ;
    }
    $method = $input['operation'] ?? array_key_first($operations) ;
    if (!isset($operations[$method]))
    {
        return $invalid ;
    }
    $name = $operations[$method] ;
    $binding = $bindings[$name] ;
    $nativeArrays = is_array($input['response']) ;
    $body = inspectionBody($name, $binding, $input['response']) ;
    if (!isRecord($body))
    {
        return $invalid ;
    }

    $envelope = $binding['requestEnvelope'] ?? null ;
    $requestError = false ;
    if ($envelope !== null)
    {
        $statusPath = $envelope['status'] ;
        $root = explode('.', $statusPath, 2)[0] ;
        if (property($body, $root) !== ResponseSlot::Missing)
        {
            $status = inspectionProperty($body, $statusPath) ;
            $requestError = $status === $envelope['error'] ;
            if (($envelope['useRequestOutcome'] ?? false) && !$requestError && $status !== $envelope['ok'])
            {
                return $invalid ;
            }
        }
    }

    $priority = $requestError && ($envelope['useRequestOutcome'] ?? false)
        ? $envelope['fields']
        : inspectionFields($name, $body, $binding['primary']) ;
    $fields = array_unique([...$priority, ...$binding['primary'], ...($binding['extra'] ?? []), ...($envelope['fields'] ?? [])]) ;
    $scope = ['processor' => $binding['processor'], 'api' => $binding['api']] ;
    $signals = [] ;
    $primary = null ;
    $primaryChosen = false ;
    $detailRule = null ;
    foreach ($fields as $field)
    {
        $start = count($signals) ;
        $indexed = str_contains($field, '[]') || ($name === 'paypal.order' && $field !== 'status') ;
        $values = responseValues($name, $body, $field, $nativeArrays,
                                 strict: true, singletonLists: $binding['singletonLists'] ?? []) ;
        if ($values === null)
        {
            return $invalid ;
        }
        foreach ($values as $index => $value)
        {
            $value = inspectionValue($binding, $field, $value) ;
            if ($value === ResponseSlot::Missing)
            {
                continue ;
            }
            $catalog ??= catalog(true) ;
            $result = responseResult($name, $binding, $field, $value, $body, $catalog) ;
            if ($result === null)
            {
                continue ;
            }
            $signal = ['field' => $field, 'result' => $result] ;
            if ($indexed)
            {
                $signal['index'] = $index ;
            }
            $signals[] = $signal ;
        }

        $found = count($signals) - $start ;
        if ($field === ($detailRule['field'] ?? null) && $found !== count($values))
        {
            $detailRule = null ;
        }
        if (!$primaryChosen && $found > 0 && in_array($field, $priority, true))
        {
            $primaryChosen = true ;
            if ($found === 1 && isset($signals[$start]['result']['sources']))
            {
                $candidate = $signals[$start]['result'] ;
                $errorDetail = $requestError && $field === $envelope['fields'][0] ;
                if (!$errorDetail || str_starts_with($candidate['code'], $envelope['errorPrefix']))
                {
                    $primary = $candidate ;
                    $detailRule = primaryRule($binding, $primary) ;
                }
            }
        }
    }
    $primary = detailPrimary($detailRule, $primary, $signals) ;
    return $scope + ['operation' => $method, 'primary' => $primary, 'signals' => $signals] ;
}

function primaryRule(array $binding, array $primary): ?array
{
    $rule = $binding['detailPrimary'] ?? null ;
    if ($rule !== null && $primary['field'] === $rule['whenField'] && in_array($primary['code'], $rule['whenCodes'], true))
    {
        return $rule ;
    }
    return $binding['stageDetails'][$primary['field']][$primary['code']] ?? null ;
}

function detailPrimary(?array $rule, ?array $primary, array $signals): ?array
{
    if ($rule === null)
    {
        return $primary ;
    }
    $detail = null ;
    foreach ($signals as $signal)
    {
        $result = $signal['result'] ;
        if ($signal['field'] === ($rule['unless']['field'] ?? null)
            && ($result['code'] ?? null) === $rule['unless']['code'])
        {
            return $primary ;
        }
        if ($signal['field'] !== $rule['field'])
        {
            continue ;
        }
        if (!isset($result['sources']) || !str_starts_with($result['code'], $rule['codePrefix'] ?? ''))
        {
            return $primary ;
        }
        if (in_array($result['reason'], $rule['conflictingReasons'] ?? [], true))
        {
            return $primary ;
        }
        if (in_array($result['reason'], $rule['genericReasons'] ?? [], true))
        {
            continue ;
        }
        if ($detail !== null && $detail['code'] !== $result['code'])
        {
            return $primary ;
        }
        $detail = $result ;
    }
    return $detail ?? $primary ;
}

function inspectionProperty(mixed $body, string $path): mixed
{
    foreach (explode('.', $path) as $key)
    {
        $body = property($body, $key) ;
    }
    return $body ;
}

function inspectionEventBody(mixed $body, array $binding): mixed
{
    $rule = $binding['inspectEvent'] ;
    $kind = property($body, 'type') ;
    $data = property($body, 'data') ;
    $matched = true ;
    foreach ($rule['data'] as $key => $value)
    {
        if (property($data, $key) !== $value)
        {
            $matched = false ;
            break ;
        }
    }
    if (!is_string($kind) || !str_contains($kind, '.'))
    {
        return $matched ? null : $body ;
    }
    foreach ([...$binding['primary'], ...($binding['extra'] ?? [])] as $field)
    {
        $root = rtrim(explode('.', $field, 2)[0], '[]') ;
        if (property($body, $root) !== ResponseSlot::Missing)
        {
            return null ;
        }
    }
    if ($kind !== $rule['type'])
    {
        return $body ;
    }
    return $matched ? $data : null ;
}

function projectedError(mixed $body, array $sources): mixed
{
    $kind = property($body, 'object') ;
    $source = is_string($kind) ? ($sources[$kind] ?? null) : null ;
    $apiError = property($body, 'error') !== ResponseSlot::Missing ;
    if ($apiError && $kind !== ResponseSlot::Missing)
    {
        return null ;
    }
    if (!$apiError && $source === null)
    {
        return $body ;
    }

    foreach ($sources as $name => $other)
    {
        if ($name === $kind)
        {
            continue ;
        }
        if (inspectionProperty($body, $other['marker']) !== ResponseSlot::Missing)
        {
            return null ;
        }
        foreach (($other['when'] ?? []) as $path => $value)
        {
            if (inspectionProperty($body, $path) === $value)
            {
                return null ;
            }
        }
    }
    if ($source === null)
    {
        return $body ;
    }
    foreach (($source['when'] ?? []) as $path => $required)
    {
        if (inspectionProperty($body, $path) !== $required)
        {
            return $body ;
        }
    }
    $error = inspectionProperty($body, $source['path']) ;
    if ($error === null || $error === ResponseSlot::Missing || $error === [])
    {
        return new \stdClass() ;
    }
    return isRecord($error) ? ['error' => $error] : null ;
}

function inspectionBody(string $name, array $binding, mixed $input): mixed
{
    if (isset($binding['inspectEvent']))
    {
        return inspectionEventBody(responseBody($name, $binding, $input), $binding) ;
    }
    if (isset($binding['inspectErrorSources']))
    {
        return projectedError(responseBody($name, $binding, $input), $binding['inspectErrorSources']) ;
    }
    $wrappers = $binding['inspectWrappers'] ?? null ;
    if ($wrappers === null)
    {
        return responseBody($name, $binding, $input) ;
    }
    $body = decodeBody($input, $binding['format'] ?? 'json') ;
    if (!isRecord($body))
    {
        return null ;
    }
    $properties = recordProperties($body) ;
    foreach (array_intersect_key($wrappers, $properties) as $wrapper => $rule)
    {
        $inner = $properties[$wrapper] ;
        if ($rule === false || count($properties) !== 1 || !isRecord($inner))
        {
            return null ;
        }
        if (array_intersect_key($wrappers, recordProperties($inner)))
        {
            return null ;
        }
        if (is_array($rule))
        {
            foreach ($rule as $path => $required)
            {
                if (inspectionProperty($inner, $path) !== $required)
                {
                    return null ;
                }
            }
        }
        $body = $inner ;
    }
    return isset($binding['requestEnvelope']) ? $body : prepareResponse($name, $body) ;
}

function inspectionValue(array $binding, string $field, mixed $value): mixed
{
    if ($value === null && in_array($field, $binding['nullable'] ?? [], true))
    {
        return ResponseSlot::Missing ;
    }
    if ($value === '' && in_array($field, $binding['ignoreEmptyString'] ?? [], true))
    {
        return ResponseSlot::Missing ;
    }
    if (in_array($field, $binding['integerFields'] ?? [], true) && integerInRange($value, -MAX_SAFE_INTEGER, MAX_SAFE_INTEGER))
    {
        return (string) (int) $value ;
    }
    return $value ;
}

function inspectionFields(string $name, mixed $body, array $primary): array
{
    if ($name === 'affiniPay.charge' && property($body, 'status') !== 'FAILED')
    {
        return ['status', 'messages[].code', 'failure_code'] ;
    }
    $fields = defaultFields($name, $body, $primary) ;
    if ($name === 'braintree.transaction')
    {
        foreach (['gatewayRejectionReason', 'processorSettlementResponseCode', 'processorResponseType'] as $companion)
        {
            if (optionalProperty($body, $companion) !== null)
            {
                return $fields ;
            }
        }
        $fields[] = 'processorResponseCode' ;
    }
    return $fields ;
}
