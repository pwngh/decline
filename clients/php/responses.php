<?php
declare(strict_types=1) ;

namespace Decline\Internal ;

use function Decline\lookup ;
use function Decline\lookupIn ;

require_once __DIR__ . '/wire.php' ;

const MAX_SAFE_INTEGER = 9007199254740991 ;
const AUTHORIZE_STATUS = 'transactionResponse.responseCode' ;
const AUTHORIZE_MESSAGES = 'messages.message[].code' ;
const AUTHORIZE_RESULT = 'messages.resultCode' ;

/** @internal Dispatches only the operations available for this provider. */
final class ResponseFamily
{
    public function __construct(private string $provider, private array $operations)
    {
    }

    public function __call(string $method, array $arguments): array
    {
        if (!isset($this->operations[$method]))
        {
            return ['error' => 'invalid_input'] ;
        }
        $binding = $this->operations[$method] ;
        return readResponse($this->provider . '.' . $method, $binding, ...$arguments) ;
    }
}

function responseBindings(): array
{
    static $bindings ;
    if ($bindings !== null)
    {
        return $bindings ;
    }
    $source = file_get_contents(dirname(__DIR__) . '/operations.json') ;
    if ($source === false)
    {
        throw new \RuntimeException('Cannot read the decline response operations.') ;
    }
    $bindings = json_decode($source, true, 512, JSON_THROW_ON_ERROR) ;
    return $bindings ;
}

function responseHelpers(): array
{
    $groups = [] ;
    foreach (responseBindings() as $operation => $binding)
    {
        [$provider, $method] = explode('.', $operation, 2) ;
        $groups[$provider][$method] = $binding ;
    }
    foreach ($groups as $provider => $operations)
    {
        $groups[$provider] = new ResponseFamily($provider, $operations) ;
    }
    return $groups ;
}

function readResponse(string $operation, array $binding, mixed $body = null, mixed $options = []): array
{
    $invalid = ['error' => 'invalid_input'] ;
    $scope = ['processor' => $binding['processor'], 'api' => $binding['api']] ;
    if ($operation === 'authorizeNet.status')
    {
        $input = isRecord($body) ? recordProperties($body) : [] ;
        $code = array_keys($input) === ['code'] ? $input['code'] : null ;
        return lookup($scope + ['field' => $binding['primary'][0], 'code' => $code]) ;
    }

    if ($options instanceof \stdClass)
    {
        $options = recordProperties($options) ;
    }
    if (!is_array($options) || array_diff(array_keys($options), ['field', 'index']))
    {
        return $invalid ;
    }
    $indexed = array_key_exists('index', $options) ;
    if ($indexed && !integerInRange($options['index'], 0, MAX_SAFE_INTEGER))
    {
        return $invalid ;
    }
    $nativeArrays = is_array($body) ;
    $field = $options['field'] ?? null;
    if (isset($binding['extraWhen']) && in_array($field, $binding['extra'], true))
    {
        require_once __DIR__ . '/inspection.php';
        $body = inspectionBody($operation, $binding, $body);
        if (!fieldApplies($body, $binding, $field))
        {
            return $invalid;
        }
    }
    else
    {
        $body = responseBody($operation, $binding, $body);
    }
    if (!isRecord($body))
    {
        return $invalid ;
    }

    $primary = $binding['primary'] ;
    $fields = [...$primary, ...($binding['extra'] ?? [])] ;
    $explicit = array_key_exists('field', $options) ;
    $candidates = $explicit ? [$options['field']] : defaultFields($operation, $body, $primary) ;
    foreach ($candidates as $field)
    {
        if (!in_array($field, $fields, true))
        {
            return $invalid ;
        }
        $values = responseValues($operation, $body, $field, $nativeArrays) ;
        $indices = [] ;
        foreach ($values as $index => $value)
        {
            if ($value !== ResponseSlot::Missing)
            {
                $indices[] = $index ;
            }
        }

        if (!$indices)
        {
            continue ;
        }
        if (count($indices) > 1 && !$indexed)
        {
            $result = ['error' => 'multiple_matches', 'field' => $field, 'count' => count($indices)] ;
            if ($indices !== array_keys($indices))
            {
                $result['indices'] = $indices ;
            }
            return $result ;
        }
        $index = $indexed ? (int) $options['index'] : $indices[0] ;
        $value = array_key_exists($index, $values) ? $values[$index] : ResponseSlot::Invalid ;
        if (!$explicit && $value === null && in_array($field, $binding['nullable'] ?? [], true))
        {
            continue ;
        }
        $result = responseResult($operation, $binding, $field, $value, $body) ;
        if ($result !== null)
        {
            return $result ;
        }
    }
    return $invalid ;
}

function responseBody(string $operation, array $binding, mixed $body): mixed
{
    $body = decodeBody($body, $binding['format'] ?? 'json') ;
    if (!isRecord($body))
    {
        return null ;
    }
    // A code shared by several event families is read only from the declared family.
    foreach ($binding['require'] ?? [] as $path => $expected)
    {
        $value = $body ;
        foreach (explode('.', (string) $path) as $key)
        {
            $value = property($value, $key) ;
        }
        if ($value !== $expected)
        {
            return null ;
        }
    }
    if (isset($binding['wrapper']))
    {
        $wrapped = property($body, $binding['wrapper']) ;
        if ($wrapped !== ResponseSlot::Missing)
        {
            if (!isRecord($wrapped) || count(recordProperties($body)) !== 1)
            {
                return null ;
            }
            $body = $wrapped ;
        }
    }
    return prepareResponse($operation, $body) ;
}

function prepareResponse(string $operation, mixed $body): mixed
{
    if ($operation === 'braintree.transaction')
    {
        return braintreeTransaction($body, responseBindings()[$operation]) ;
    }
    if ($operation === 'authorizeNet.getTransactionDetails')
    {
        $messages = property($body, 'messages') ;
        return $messages === ResponseSlot::Missing || property($messages, 'resultCode') === 'Ok' ? $body : null ;
    }
    if ($operation === 'nuvei.sale')
    {
        $type = property($body, 'transactionType') ;
        return $type === ResponseSlot::Missing || $type === 'Sale' ? $body : null ;
    }
    return $body ;
}

function braintreeTransaction(mixed $body, array $binding): mixed
{
    $class = get_debug_type($body) ;
    if ($class === \Braintree\Result\Successful::class || $class === \Braintree\Result\Error::class)
    {
        $body = $body->transaction ?? null ;
        if (get_debug_type($body) !== \Braintree\Transaction::class)
        {
            return null ;
        }
    }
    elseif ($class !== \Braintree\Transaction::class)
    {
        $inner = property($body, 'transaction') ;
        $body = $inner === ResponseSlot::Missing ? $body : $inner ;
    }

    if (get_debug_type($body) !== \Braintree\Transaction::class)
    {
        return $body ;
    }
    $fields = new \stdClass() ;
    foreach ([...$binding['primary'], ...$binding['extra']] as $field)
    {
        if (isset($body->{$field}))
        {
            $fields->{$field} = $body->{$field} ;
        }
    }
    return $fields ;
}

function defaultFields(string $operation, mixed $body, array $primary): array
{
    return match ($operation)
    {
        'authorizeNet.transaction' => authorizationFields($body),
        'affiniPay.charge' => property($body, 'status') === 'FAILED' ? ['failure_code', 'status'] : $primary,
        'jpmorgan.payment' => match (property($body, 'responseStatus'))
        {
            'DENIED' => ['responseCode', 'responseStatus'],
            'SUCCESS' => ['transactionState', 'responseStatus'],
            default => ['responseStatus', 'transactionState'],
        },
        'stax.transaction' => property($body, 'message') === 'terminalservice.waiting' ? ['status', 'message'] : ['status', 'success'],
        default => $primary,
    } ;
}

function authorizationFields(mixed $body): array
{
    $result = property(property($body, 'messages'), 'resultCode') ;
    $status = property(property($body, 'transactionResponse'), 'responseCode') ;
    if ($status === '1' && $result !== 'Ok')
    {
        return $result === 'Error' ? [AUTHORIZE_MESSAGES, AUTHORIZE_RESULT] : [] ;
    }
    return $result === 'Error' ? [AUTHORIZE_STATUS, AUTHORIZE_MESSAGES, AUTHORIZE_RESULT] : [AUTHORIZE_STATUS] ;
}

function normalizeCode(string $operation, string $field, mixed $value, mixed $body): mixed
{
    if ($operation === 'authorizeNet.transaction' && $field === AUTHORIZE_STATUS && $value === '1' &&
        property(property($body, 'messages'), 'resultCode') !== 'Ok')
    {
        return null ;
    }
    if ($operation === 'checkout.payment' && $field === 'response_code' && integerInRange($value, 10000, 99999))
    {
        return (string) (int) $value ;
    }
    if ($operation === 'usaEpay.transaction' && in_array($field, ['errorcode', 'error_code'], true) &&
        integerInRange($value, -MAX_SAFE_INTEGER, MAX_SAFE_INTEGER))
    {
        return (string) (int) $value ;
    }
    if ($operation === 'stax.transaction' && $field === 'success')
    {
        return is_bool($value) ? ($value ? 'true' : 'false') : null ;
    }
    return $value ;
}

function responseResult(string $operation, array $binding, string $field, mixed $value, mixed $body, ?\stdClass $catalog = null): ?array
{
    $code = normalizeCode($operation, $field, $value, $body) ;
    $result = lookupIn(['processor' => $binding['processor'], 'api' => $binding['api'], 'field' => $field, 'code' => $code], $catalog) ;
    if (in_array($field, $binding['knownOnly'] ?? [], true) && !isset($result['sources']))
    {
        return null ;
    }
    return $result ;
}

function responseValues(
    string $operation,
    mixed $body,
    string $field,
    bool $nativeArrays,
    bool $strict = false,
    array $singletonLists = [],
    bool $optional = false
): ?array
{
    return $operation === 'paypal.order'
        ? orderValues($body, $field, $nativeArrays, $strict)
        : valuesAt($body, $field, $nativeArrays, $singletonLists, $optional) ;
}

// Gateways send null or '' for a detail they did not return, so an optional field
// is missing when anything on its path is blank.
function valuesAt(
    mixed $body,
    string $field,
    bool $nativeArrays,
    array $singletonLists = [],
    bool $optional = false
): array
{
    $present = static fn (mixed $value): mixed =>
        $optional && ($value === null || $value === '') ? ResponseSlot::Missing : $value ;
    $values = [$present($body)] ;
    $prefix = '' ;
    foreach (explode('.', $field) as $part)
    {
        $prefix = $prefix === '' ? $part : $prefix . '.' . $part ;
        $many = str_ends_with($part, '[]') ;
        $singleton = $many && in_array($prefix, $singletonLists, true) ;
        $key = $many ? substr($part, 0, -2) : $part ;
        $next = [] ;
        foreach ($values as $value)
        {
            // An empty native PHP array can represent an empty record in this position.
            $canRead = $value === ResponseSlot::Missing || isRecord($value) || ($nativeArrays && $value === []) ;
            // Keep missing slots so an index always selects the original item.
            $child = $present($canRead ? property($value, $key) : ResponseSlot::Invalid) ;
            if ($singleton && isRecord($child))
            {
                $child = [$child] ;
            }
            if ($many && isList($child))
            {
                foreach ($child as $item)
                {
                    $next[] = $present($item) ;
                }
            }
            else
            {
                $next[] = $many && $child !== ResponseSlot::Missing ? ResponseSlot::Invalid : $child ;
            }
        }
        $values = $next ;
    }
    return $values ;
}

function orderValues(mixed $order, string $field, bool $nativeArrays, bool $strict): ?array
{
    if ($field === 'status')
    {
        return valuesAt($order, $field, $nativeArrays) ;
    }
    $path = str_replace('payment.', '', $field) ;
    // Every field below status is optional, so inspection skips a blank section.
    $blank = static fn (mixed $value): bool => $strict && ($value === null || $value === '') ;
    $units = property($order, 'purchase_units') ;
    if ($blank($units))
    {
        return [] ;
    }
    if (!isList($units))
    {
        return $strict && $units !== ResponseSlot::Missing ? null : [] ;
    }
    $invalid = $strict ? null : [ResponseSlot::Invalid] ;
    $values = [] ;
    foreach ($units as $unit)
    {
        if ($blank($unit) || ($nativeArrays && $unit === []))
        {
            continue ;
        }
        if (!isRecord($unit))
        {
            return $invalid ;
        }
        $payments = property($unit, 'payments') ;
        if ($payments === ResponseSlot::Missing || $blank($payments) || ($nativeArrays && $payments === []))
        {
            continue ;
        }
        if (!isRecord($payments))
        {
            return $invalid ;
        }
        foreach (['authorizations', 'captures'] as $kind)
        {
            $records = property($payments, $kind) ;
            if ($records === ResponseSlot::Missing || $blank($records))
            {
                continue ;
            }
            if (!isList($records))
            {
                return $invalid ;
            }
            foreach ($records as $payment)
            {
                foreach (valuesAt($payment, $path, $nativeArrays, optional: $strict) as $value)
                {
                    $values[] = $value ;
                }
            }
        }
    }
    return $values ;
}
