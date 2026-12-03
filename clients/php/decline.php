<?php
declare(strict_types=1);

namespace Decline;

/** @internal */
function catalog(): \stdClass
{
    $source = file_get_contents(dirname(__DIR__, 2) . '/data/catalog.json');
    if ($source === false) {
        throw new \RuntimeException('Cannot read the decline catalog.');
    }

    return json_decode($source, false, 512, JSON_THROW_ON_ERROR);
}

function processors(): array
{
    return catalogValue(catalog()->processors);
}

function lookup($input = null): array
{
    if ($input instanceof \stdClass) {
        $input = get_object_vars($input);
    }
    if (!is_array($input) || array_diff(array_keys($input), ['processor', 'api', 'field', 'code'])) {
        return ['error' => 'invalid_input'];
    }

    $processor = $input['processor'] ?? null;
    $api = array_key_exists('api', $input) ? $input['api'] : 'json';
    $field = $input['field'] ?? null;
    $code = $input['code'] ?? null;
    if (!is_string($field) || !is_string($code) || !preg_match('/\A[0-9]{1,2}\z/', $code)) {
        return ['error' => 'invalid_input'];
    }

    $catalog = catalog();
    foreach ($catalog->processors as $source) {
        if ($source->processor !== $processor || $source->api !== $api || !property_exists($source->fields, $field)) {
            continue;
        }
        foreach ($catalog->entries as $row) {
            if ($row->processor === $processor && $row->api === $api && $row->field === $field && $row->code === $code) {
                return catalogValue($row) + ['dataVersion' => $catalog->dataVersion];
            }
        }
        return ['reason' => 'unknown', 'code' => $code, 'dataVersion' => $catalog->dataVersion];
    }
    return ['error' => 'invalid_input'];
}

/** @internal Preserve JSON objects that PHP would otherwise encode as lists. */
function catalogValue($value)
{
    if (!is_array($value) && !($value instanceof \stdClass)) {
        return $value;
    }

    $fields = [];
    foreach ($value as $key => $field) {
        $fields[$key] = catalogValue($field);
    }
    if ($value instanceof \stdClass && array_values($fields) === $fields) {
        return (object) $fields;
    }
    return $fields;
}
