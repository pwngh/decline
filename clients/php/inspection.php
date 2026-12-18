<?php
declare(strict_types=1) ;

namespace Decline\Internal ;

use function Decline\catalog ;

require_once __DIR__ . '/responses.php' ;

function detectionValue(mixed $input, string $path): mixed
{
    foreach (explode('.', $path) as $key)
    {
        $input = isList($input) && preg_match('/^[0-9]+$/D', $key) === 1
            ? ($input[$key] ?? ResponseSlot::Missing)
            : property($input, $key) ;
    }
    return $input ;
}

// A null alternative also allows an absent property. Check types so 0 never stands in for false.
function fieldApplies(mixed $body, array $binding, string $field): bool
{
    if (!isset($binding['extraWhen']) || !in_array($field, $binding['extra'], true))
    {
        return true;
    }
    foreach ($binding['extraWhen'] as $path => $allowed)
    {
        $value = inspectionProperty($body, $path);
        if (!in_array($value === ResponseSlot::Missing ? null : $value, $allowed, true))
        {
            return false;
        }
    }
    if (str_starts_with($field, 'processing.'))
    {
        $processing = property($body, 'processing');
        return $processing !== null && $processing !== [];
    }
    return true;
}

function detectionMatches(mixed $input, array $conditions, array $binding = []): bool
{
    foreach ($conditions as $path => $expected)
    {
        if (!fieldApplies($input, $binding, (string) $path))
        {
            return false;
        }
        $value = detectionValue($input, (string) $path) ;
        if (is_array($expected))
        {
            // A pattern must match the whole string, anchored like the catalog's code patterns.
            if (!is_string($value) || preg_match("\x1f\\A(?:{$expected['pattern']})\\z\x1f", $value) !== 1)
            {
                return false ;
            }
        }
        elseif ($expected === true ? $value === ResponseSlot::Missing || $value === null : $value !== $expected)
        {
            return false ;
        }
    }
    return true ;
}

// true requires a present, non-null value. A list allows its values, and null in it also allows absence.
function resourceFieldApplies(mixed $resource, array $conditions): bool
{
    foreach ($conditions as $path => $allowed)
    {
        $value = detectionValue($resource, (string) $path) ;
        if ($allowed === true
            ? $value === ResponseSlot::Missing || $value === null
            : !in_array($value === ResponseSlot::Missing ? null : $value, $allowed, true))
        {
            return false ;
        }
    }
    return true ;
}

// Each whenObjects path must hold a non-empty object. Associative PHP decoding cannot tell {} from [].
function resourceMatches(mixed $value, array $rule): bool
{
    if (!detectionMatches($value, $rule['when']))
    {
        return false ;
    }
    foreach ($rule['whenObjects'] ?? [] as $path)
    {
        $object = detectionValue($value, $path) ;
        if (!isRecord($object) || recordProperties($object) === [])
        {
            return false ;
        }
    }
    return true ;
}

function resourceTarget(mixed $body, array $rule): mixed
{
    if (resourceMatches($body, $rule))
    {
        return $body ;
    }
    $event = $rule['event'] ?? null ;
    if ($event !== null && detectionMatches($body, $event['when']))
    {
        $resource = detectionValue($body, $event['path']) ;
        if (resourceMatches($resource, $rule))
        {
            return $resource ;
        }
    }
    return null ;
}

// Copy only the declared fields, under the catalog field names they carry.
function projectResource(mixed $resource, array $rule): \stdClass
{
    $error = new \stdClass() ;
    foreach ($rule['fields'] as $field => $path)
    {
        if (!resourceFieldApplies($resource, $rule['fieldsWhen'][$field] ?? []))
        {
            continue ;
        }
        $value = detectionValue($resource, $path) ;
        if ($value !== ResponseSlot::Missing)
        {
            $error->{substr($field, strlen('error.'))} = $value ;
        }
    }
    return (object) ['error' => $error] ;
}

// Returns null for another shape, false for a resource mixed with another error source, or the projection.
function resourceError(array $binding, mixed $input): \stdClass|false|null
{
    $rule = $binding['inspectResource'] ?? null ;
    if ($rule === null)
    {
        return null ;
    }
    $body = decodeBody($input, $binding['format'] ?? 'json') ;
    $resource = isRecord($body) ? resourceTarget($body, $rule) : null ;
    if ($resource === null)
    {
        return null ;
    }
    if (competingErrorSource($body, $binding['inspectErrorSources'] ?? []))
    {
        return false ;
    }
    return projectResource($resource, $rule) ;
}

// Empty or diagnostic-only errors cannot distinguish operations. Unknown and invalid values can.
function usablePrimary(array $binding, mixed $body): bool
{
    foreach ($binding['primary'] as $field)
    {
        $value = detectionValue($body, $field) ;
        if ($value !== ResponseSlot::Missing
            && ($value !== null || !in_array($field, $binding['nullable'] ?? [], true)))
        {
            return true ;
        }
    }
    return false ;
}

function detectsOperation(mixed $input, array $binding): bool
{
    foreach ($binding['detect'] ?? [] as $rule)
    {
        if (detectionMatches($input, $rule, $binding))
        {
            return true ;
        }
    }
    $resource = isset($binding['inspectResource']) ? resourceTarget($input, $binding['inspectResource']) : null ;
    if ($resource !== null && usablePrimary($binding, projectResource($resource, $binding['inspectResource'])))
    {
        return true ;
    }
    $wrappers = $binding['inspectWrappers'] ?? (isset($binding['wrapper']) ? [$binding['wrapper'] => true] : []) ;
    foreach ($wrappers as $name => $rule)
    {
        $wrapped = detectionValue($input, $name) ;
        if ($rule && isRecord($wrapped) && ($rule === true || detectionMatches($wrapped, $rule)))
        {
            return true ;
        }
    }
    $event = $binding['inspectEvent'] ?? null ;
    if ($event && detectionValue($input, 'type') === $event['type']
        && detectionMatches(detectionValue($input, 'data'), $event['data']))
    {
        return true ;
    }
    foreach ([...array_values($binding['inspectErrorSources'] ?? []), ...($binding['inspectNestedErrors'] ?? [])] as $source)
    {
        $error = detectionValue($input, $source['path']) ;
        if (!isRecord($error) || !detectionMatches($input, $source['when'] ?? []))
        {
            continue ;
        }
        if (usablePrimary($binding, isset($binding['inspectErrorSources']) ? ['error' => $error] : $error))
        {
            return true ;
        }
    }
    return false ;
}

function validBoundaryData(mixed $value, int $depth = 0): bool
{
    if ($depth > 128)
    {
        return false ;
    }
    if (is_array($value) || (is_object($value) && $value::class === \stdClass::class))
    {
        foreach ($value as $key => $child)
        {
            if (in_array($key, ['__proto__', 'constructor', 'prototype'], true)
                || !validBoundaryData($child, $depth + 1))
            {
                return false ;
            }
        }
        return true ;
    }
    return $value === null || is_scalar($value) ;
}

function detectOperationAndInspect(mixed $input, ?\stdClass $catalog = null): array
{
    $unrecognized = ['error' => 'unrecognized_operation'] ;
    if (!isRecord($input))
    {
        return $unrecognized ;
    }
    if (!validBoundaryData($input))
    {
        return ['error' => 'invalid_input'] ;
    }
    $bindings = responseBindings() ;
    $candidates = [] ;
    foreach ($bindings as $name => $binding)
    {
        if ($name !== 'authorizeNet.status' && detectsOperation($input, $binding))
        {
            $candidates[] = $name ;
        }
    }
    if ($candidates === [])
    {
        return $unrecognized ;
    }
    if (count($candidates) > 1)
    {
        sort($candidates, SORT_STRING) ;
        return ['error' => 'ambiguous_operation', 'candidates' => $candidates] ;
    }
    [$name] = $candidates ;
    [, $operation] = explode('.', $name, 2) ;
    $report = inspectResponse(['processor' => $bindings[$name]['processor'],
                               'operation' => $operation, 'response' => $input], $catalog, $bindings) ;
    return [...$report, 'detectedOperation' => $name] ;
}

function inspectBatchResponses(mixed $items, ?\stdClass $catalog = null): array
{
    if (!is_array($items) || !array_is_list($items) || count($items) > 1000)
    {
        return ['error' => 'invalid_input'] ;
    }
    if ($items === [])
    {
        return [] ;
    }

    $catalog ??= catalog(true) ;
    $bindings = responseBindings() ;
    return array_map(static fn (mixed $item) => validBoundaryData($item)
        ? inspectResponse($item, $catalog, $bindings) : ['error' => 'invalid_input'], $items) ;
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
    $fallback = null ;
    $bindings ??= responseBindings() ;
    foreach ($bindings as $name => $binding)
    {
        if ($binding['processor'] === $input['processor'] && $name !== 'authorizeNet.status')
        {
            [, $method] = explode('.', $name, 2) ;
            $operations[$method] = $name ;
            if ($binding['defaultOperation'] ?? false)
            {
                $fallback = $method ;
            }
        }
    }
    if (!$operations)
    {
        return $invalid ;
    }
    $response = $input['response'] ;
    if (!$explicit && count($operations) > 1)
    {
        $required = ['error' => 'operation_required', 'operations' => array_keys($operations)] ;
        if ($fallback === null)
        {
            return $required ;
        }
        // A tagged webhook must not fall through to the default API error reader.
        $response = decodeBody($response, 'json') ;
        foreach ($operations as $method => $name)
        {
            $rule = $bindings[$name]['require'] ?? null ;
            if ($method !== $fallback && $rule && detectionMatches($response, $rule))
            {
                return $required ;
            }
        }
    }
    $method = $input['operation'] ?? $fallback ?? array_key_first($operations) ;
    if (!isset($operations[$method]))
    {
        return $invalid ;
    }
    $name = $operations[$method] ;
    $binding = $bindings[$name] ;
    $nativeArrays = is_array($input['response']) ;
    $resource = resourceError($binding, $response) ;
    if ($resource === false)
    {
        return $invalid ;
    }
    if ($resource !== null)
    {
        // The resource's own field conditions replace the API error conditions.
        unset($binding['extraWhen'], $binding['inspectErrorSources']) ;
        $response = $resource ;
    }
    $body = inspectionBody($name, $binding, $response) ;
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

    // A field that can decide the outcome stays visible when it is blank.
    $required = [...$binding['primary'], ...($requestError ? $envelope['fields'] : [])] ;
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
        if (!fieldApplies($body, $binding, $field))
        {
            continue;
        }
        $start = count($signals) ;
        $indexed = str_contains($field, '[]') || ($name === 'paypal.order' && $field !== 'status') ;
        $values = responseValues($name, $body, $field, $nativeArrays,
                                 strict: true, singletonLists: $binding['singletonLists'] ?? [],
                                 optional: !in_array($field, $required, true)) ;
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
                    $refusal = $detailRule['refusal'] ?? null ;
                    if ($refusal !== null)
                    {
                        // PayPal completes an order even when it refuses a payment. The order status is then no outcome.
                        $statuses = responseValues($name, $body, $refusal['field'], $nativeArrays, strict: true) ?? [] ;
                        $isRefusal = static fn (mixed $status): bool => in_array($status, $refusal['codes'], true) ;
                        if (array_filter($statuses, $isRefusal))
                        {
                            $primary = null ;
                        }
                        else
                        {
                            $detailRule = null ;
                        }
                    }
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

// Another source's marker or tag means the body mixes two error sources.
function otherErrorSource(mixed $body, array $sources, mixed $kind): bool
{
    foreach ($sources as $name => $other)
    {
        if ($name === $kind)
        {
            continue ;
        }
        if (inspectionProperty($body, $other['marker']) !== ResponseSlot::Missing)
        {
            return true ;
        }
        foreach (($other['when'] ?? []) as $path => $value)
        {
            if (inspectionProperty($body, $path) === $value)
            {
                return true ;
            }
        }
    }
    return false ;
}

// The top level of a body read as a resource must not also carry an API error or another error source.
function competingErrorSource(mixed $body, array $sources): bool
{
    return property($body, 'error') !== ResponseSlot::Missing
        || otherErrorSource($body, $sources, property($body, 'object')) ;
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
    if (otherErrorSource($body, $sources, $kind))
    {
        return null ;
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

// A direct API error, a stored Item error and an Item webhook must never supply competing codes.
function nestedError(mixed $body, array $binding): mixed
{
    if (!isRecord($body))
    {
        return null ;
    }
    $paths = [] ;
    foreach ($binding['inspectNestedErrors'] as $source)
    {
        $matched = isset($source['when'])
            ? detectionMatches($body, $source['when'])
            : property($body, explode('.', $source['path'], 2)[0]) !== ResponseSlot::Missing ;
        if ($matched)
        {
            $paths[] = $source['path'] ;
        }
    }
    $direct = 0 ;
    foreach ($binding['primary'] as $field)
    {
        if (property($body, preg_split('/[.\[]/', $field, 2)[0]) !== ResponseSlot::Missing)
        {
            $direct = 1 ;
        }
    }
    if (count($paths) + $direct > 1)
    {
        return null ;
    }
    if (!$paths)
    {
        return $body ;
    }
    $keys = explode('.', $paths[0]) ;
    $leaf = array_pop($keys) ;
    $parent = $keys ? inspectionProperty($body, implode('.', $keys)) : $body ;
    // Associative decoding represents an empty JSON object as an empty list.
    if ($parent === [])
    {
        return new \stdClass() ;
    }
    if (!isRecord($parent))
    {
        return null ;
    }
    $error = property($parent, $leaf) ;
    if ($error === null || $error === ResponseSlot::Missing || $error === [])
    {
        return new \stdClass() ;
    }
    return isRecord($error) ? $error : null ;
}

function inspectionBody(string $name, array $binding, mixed $input): mixed
{
    if (isset($binding['inspectNestedErrors']))
    {
        return nestedError(responseBody($name, $binding, $input), $binding) ;
    }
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
            if (!in_array(optionalProperty($body, $companion), [null, ''], true))
            {
                return $fields ;
            }
        }
        $fields[] = 'processorResponseCode' ;
    }
    return $fields ;
}
