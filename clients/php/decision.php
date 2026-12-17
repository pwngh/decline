<?php
declare(strict_types=1) ;

namespace Decline\Internal ;

use function Decline\catalog ;
use function Decline\catalogValue ;
use function Decline\lookupIn ;

function decisionContext(): array
{
    static $context ;
    if ($context === null)
    {
        $source = file_get_contents(dirname(__DIR__) . '/decision-context.json') ;
        if ($source === false)
        {
            throw new \RuntimeException('Cannot read the decline decision context.') ;
        }
        $context = json_decode($source, true, 512, JSON_THROW_ON_ERROR) ;
    }
    return $context ;
}

function validDecisionToken(mixed $value): bool
{
    if (!is_string($value) || $value === '' || strlen($value) > 384)
    {
        return false ;
    }
    // The wire contract allows 128 UTF-16 units. Supplementary characters take two.
    $characters = preg_match_all('/./us', $value) ;
    return $characters !== false
        && $characters + preg_match_all('/[\x{10000}-\x{10FFFF}]/u', $value) <= 128 ;
}

function invalidDecision(string $issue): array
{
    return ['error' => 'invalid_input', 'issue' => $issue] ;
}

function decisionEntry(\stdClass $catalog, array $input): array
{
    $candidates = [] ;
    $fields = [] ;
    foreach ($catalog->processors as $profile)
    {
        if ($profile->processor !== $input['processor'])
        {
            continue ;
        }
        $fields += get_object_vars($profile->fields) ;
        if (!isset($input['api']) || $profile->api === $input['api'])
        {
            $candidates[] = $profile ;
        }
    }
    if (!$candidates)
    {
        return invalidDecision('invalid_lookup') ;
    }
    if (!isset($input['field']) && count($fields) !== 1)
    {
        return invalidDecision('field_required') ;
    }
    // PHP turns decimal property names such as ISO 8583 field "39" into integer array keys.
    $field = $input['field'] ?? (string) array_key_first($fields) ;
    $api = null ;
    foreach ($candidates as $profile)
    {
        if (!property_exists($profile->fields, $field))
        {
            continue ;
        }
        if ($api !== null)
        {
            return invalidDecision('api_required') ;
        }
        $api = $profile->api ;
    }
    if ($api === null)
    {
        return invalidDecision('invalid_lookup') ;
    }
    $tuple = ['processor' => $input['processor'], 'api' => $api, 'field' => $field, 'code' => $input['code']] ;
    $entry = lookupIn($tuple, $catalog) ;
    return isset($entry['error']) ? invalidDecision('invalid_lookup') : $entry ;
}

function decisionNeedsRules(array $entry): bool
{
    return $entry['rules'] !== [] || $entry['baseAction'] === 'retry' ;
}

function fieldDecision(mixed $input, ?\stdClass $catalog = null): array
{
    if ($input instanceof \stdClass && $input::class === \stdClass::class)
    {
        $input = get_object_vars($input) ;
    }
    if (!is_array($input) || !isset($input['processor'], $input['code']))
    {
        return invalidDecision('invalid_parameters') ;
    }
    $unexpected = array_diff(array_keys($input), ['processor', 'api', 'field', 'code', 'avs']) ;
    if ($unexpected)
    {
        return invalidDecision('invalid_parameters') ;
    }
    foreach ($input as $value)
    {
        if (!validDecisionToken($value))
        {
            return invalidDecision('invalid_parameters') ;
        }
    }
    if (isset($input['avs']) && preg_match('/^[A-Z]$/D', $input['avs']) !== 1)
    {
        return invalidDecision('invalid_avs') ;
    }

    $catalog ??= catalog(true) ;
    $entry = decisionEntry($catalog, $input) ;
    if (isset($entry['error']))
    {
        return $entry ;
    }
    if (!isset($entry['sources']))
    {
        return ['reason' => 'unknown', 'dataVersion' => $entry['dataVersion']] ;
    }
    $policy = decisionContext()['avs'] ;
    $decision = baseDecision($entry, $policy) ;
    if (isset($decision['error']) || !isset($input['avs']))
    {
        return $decision ;
    }
    if (!supportsDecisionAvs($entry, $policy))
    {
        return invalidDecision('unsupported_context') ;
    }
    $avs = lookupIn([
        'processor' => $entry['processor'], 'api' => $entry['api'],
        'field' => $policy['field'], 'code' => $input['avs'],
    ], $catalog) ;
    if (!isset($avs['sources']))
    {
        return invalidDecision('invalid_avs') ;
    }
    return applyDecisionAvs($decision, $avs, $policy) ;
}

function responseDecision(array $report): array
{
    if (isset($report['error']))
    {
        return $report ;
    }
    $stops = [] ;
    foreach ($report['signals'] as $index => $signal)
    {
        $action = $signal['result']['baseAction'] ?? null ;
        if ($action === 'stop' || $action === 'stop_recurring')
        {
            $stops[] = ['signalIndex' => $index, 'action' => $action] ;
        }
    }
    $entry = $report['primary'] ;
    if ($entry === null)
    {
        return ['primaryDecision' => null, 'stops' => $stops, 'report' => $report] ;
    }

    $policy = decisionContext()['avs'] ;
    $decision = baseDecision($entry, $policy) ;
    if (!isset($decision['error']) && supportsDecisionAvs($entry, $policy))
    {
        $observations = array_values(array_filter(
            $report['signals'], static fn (array $signal) => $signal['field'] === $policy['field']
        )) ;
        if (count($observations) === 1 && isset($observations[0]['result']['sources']))
        {
            $decision = applyDecisionAvs($decision, $observations[0]['result'], $policy) ;
        }
    }
    return ['primaryDecision' => $decision, 'stops' => $stops, 'report' => $report] ;
}

function supportsDecisionAvs(array $entry, array $policy): bool
{
    return $entry['processor'] === $policy['processor'] && $entry['api'] === $policy['api']
        && in_array($entry['code'], $policy['primaryFields'][$entry['field']] ?? [], true) ;
}

function baseDecision(array $entry, array $policy): array
{
    if (decisionNeedsRules($entry))
    {
        return ['error' => 'decision_unavailable'] ;
    }

    $decision = [] ;
    foreach (['processor', 'api', 'field', 'code', 'reason', 'errorKind', 'audience', 'cardStatus'] as $key)
    {
        $decision[$key] = $entry[$key] ;
    }
    $decision += [
        'action' => $entry['baseAction'], 'usedContext' => [], 'wouldChangeWith' => [],
        'staffText' => $entry['processorText'], 'sources' => $entry['sources'],
        'dataVersion' => $entry['dataVersion'],
    ] ;
    foreach (['processorDeclineType', 'networkDeclineCategory', 'tested'] as $key)
    {
        if (isset($entry[$key]))
        {
            $decision[$key] = catalogValue($entry[$key]) ;
        }
    }
    if (supportsDecisionAvs($entry, $policy))
    {
        $decision['wouldChangeWith'][] = ['field' => 'avs', 'changes' => ['staffText', 'sources']] ;
    }
    return $decision ;
}

function applyDecisionAvs(array $decision, array $avs, array $policy): array
{
    if (decisionNeedsRules($avs))
    {
        return ['error' => 'decision_unavailable'] ;
    }
    $decision['wouldChangeWith'] = [] ;
    $decision['usedContext'][] = 'avs' ;
    $addressError = $decision['field'] === $policy['errorField'] ;
    if ($addressError)
    {
        $prefix = str_replace('{code}', $decision['code'], $policy['errorPrefix']) ;
        $decision['staffText'] = $prefix . ' ' . $decision['staffText'] ;
    }
    $observation = str_replace('{code}', $avs['code'], $policy['observation']) ;
    $decision['staffText'] .= ' ' . $observation . ' ' . $avs['processorText'] ;
    if ($addressError && in_array($avs['reason'], $policy['conflictingReasons'], true))
    {
        $decision['staffText'] .= ' ' . $policy['conflictText'] ;
    }
    foreach ($avs['sources'] as $source)
    {
        if (!decisionHasSource($decision['sources'], $source))
        {
            $decision['sources'][] = $source ;
        }
    }
    return $decision ;
}

function decisionHasSource(array $sources, array $source): bool
{
    foreach ($sources as $cited)
    {
        // Source values are strings. Key order can differ between catalog rows.
        if (array_diff_assoc($source, $cited) === [])
        {
            return true ;
        }
    }
    return false ;
}
