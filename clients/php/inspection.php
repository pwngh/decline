<?php
declare(strict_types=1) ;

namespace Decline\Internal ;

use function Decline\catalog ;

require_once __DIR__ . '/responses.php' ;

function inspectResponse(mixed $input): array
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
    foreach (responseBindings() as $name => $binding)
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
    $binding = responseBindings()[$name] ;
    $nativeArrays = is_array($input['response']) ;
    $body = responseBody($name, $binding, $input['response']) ;
    if (!isRecord($body))
    {
        return $invalid ;
    }

    $priority = inspectionFields($name, $body, $binding['primary']) ;
    $fields = array_unique([...$priority, ...$binding['primary'], ...($binding['extra'] ?? [])]) ;
    $scope = ['processor' => $binding['processor'], 'api' => $binding['api']] ;
    $catalog = null ;
    $signals = [] ;
    $primary = null ;
    $primaryChosen = false ;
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
        if (!$primaryChosen && $found > 0 && in_array($field, $priority, true))
        {
            $primaryChosen = true ;
            if ($found === 1 && isset($signals[$start]['result']['sources']))
            {
                $primary = $signals[$start]['result'] ;
            }
        }
    }
    return $scope + ['operation' => $method, 'primary' => $primary, 'signals' => $signals] ;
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
