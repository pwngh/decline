<?php
declare(strict_types=1);

namespace Decline\Internal;

/** @internal */
enum ResponseSlot
{
    case Missing;
    case Invalid;
}

function isRecord(mixed $value): bool
{
    return $value instanceof \stdClass || (is_array($value) && !array_is_list($value));
}

function isList(mixed $value): bool
{
    return is_array($value) && array_is_list($value);
}

function property(mixed $value, string $key): mixed
{
    if ($value instanceof \stdClass) {
        return property_exists($value, $key) ? $value->{$key} : ResponseSlot::Missing;
    }
    return isRecord($value) && array_key_exists($key, $value) ? $value[$key] : ResponseSlot::Missing;
}

function optionalProperty(mixed $value, string $key): mixed
{
    $field = property($value, $key);
    return $field === ResponseSlot::Missing ? null : $field;
}

function integerInRange(mixed $value, int $min, int $max): bool
{
    return (is_int($value) || (is_float($value) && floor($value) === $value)) && $value >= $min && $value <= $max;
}

function jsonBody(mixed $input): mixed
{
    if (is_string($input)) {
        $input = str_starts_with($input, "\xEF\xBB\xBF") ? substr($input, 3) : $input;
        $input = json_decode($input, false, 512, JSON_THROW_ON_ERROR);
    }
    return isRecord($input) ? $input : null;
}

function formBody(mixed $input): mixed
{
    if (!is_string($input)) {
        return isRecord($input) ? $input : null;
    }
    $values = [];
    $input = str_starts_with($input, '?') ? substr($input, 1) : $input;
    foreach (explode('&', $input) as $parameter) {
        if ($parameter === '') {
            continue;
        }
        [$key, $value] = array_pad(explode('=', $parameter, 2), 2, '');
        $key = urldecode($key);
        $value = urldecode($value);
        if (!array_key_exists($key, $values)) {
            $values[$key] = $value;
        } else {
            $previous = $values[$key];
            $values[$key] = is_array($previous) ? $previous : [$previous];
            $values[$key][] = $value;
        }
    }
    return (object) $values;
}

function xmlRoot(string $input): ?\DOMElement
{
    if ($input === '' || str_contains($input, "\0") || !class_exists(\DOMDocument::class)) {
        return null;
    }
    $document = new \DOMDocument();
    $document->resolveExternals = false;
    $document->substituteEntities = false;
    $document->validateOnParse = false;
    $previous = libxml_use_internal_errors(true);
    $priorErrors = $previous ? count(libxml_get_errors()) : 0;
    try {
        if (!$document->loadXML($input, LIBXML_NONET | LIBXML_NOERROR | LIBXML_NOWARNING) || $document->doctype !== null) {
            return null;
        }
        // libxml can return a document despite namespace errors.
        foreach (array_slice(libxml_get_errors(), $priorErrors) as $error) {
            if ($error->level >= LIBXML_ERR_ERROR) {
                return null;
            }
        }
        return $document->documentElement;
    } finally {
        libxml_use_internal_errors($previous);
    }
}

function xmlMatches(?\DOMElement $node, string $name, string $uri): bool
{
    return $node !== null && $node->localName === $name && ($node->namespaceURI ?? '') === $uri;
}

function xmlChild(?\DOMElement $node, string $name, string $uri = ''): ?\DOMElement
{
    $match = null;
    foreach ($node?->childNodes ?? [] as $child) {
        if (!$child instanceof \DOMElement || !xmlMatches($child, $name, $uri)) {
            continue;
        }
        if ($match !== null) {
            throw new \UnexpectedValueException('Ambiguous response XML');
        }
        $match = $child;
    }
    return $match;
}

function xmlText(?\DOMElement $node): ?string
{
    return $node !== null && $node->childElementCount === 0 ? $node->textContent : null;
}

function porticoInt(mixed $value): ?string
{
    if (is_string($value)) {
        $value = trim($value, " \t\r\n");
        if (!preg_match('/\A[+-]?[0-9]+\z/', $value)) {
            return null;
        }
        $value = (float) $value;
    }
    return integerInRange($value, -2147483648, 2147483647) ? (string) (int) $value : null;
}

function heartlandBody(mixed $input): ?array
{
    $portico = 'http://Hps.Exchange.PosGateway';
    $soap = ['http://schemas.xmlsoap.org/soap/envelope/', 'http://www.w3.org/2003/05/soap-envelope'];
    if (is_string($input)) {
        $root = xmlRoot($input);
        if ($root?->localName === 'Envelope' && in_array($root->namespaceURI, $soap, true)) {
            $body = xmlChild($root, 'Body', $root->namespaceURI);
            $root = xmlChild($body, 'PosResponse', $portico);
        }
        if (!xmlMatches($root, 'PosResponse', $portico)) {
            return null;
        }
        $node = static fn ($parent, $name) => xmlChild($parent, $name, $portico);
        $version = $node($root, 'Ver1.0');
        $gateway = xmlText($node($node($version, 'Header'), 'GatewayRspCode'));
        $query = $node($node($version, 'Transaction'), 'CheckQuery');
        $status = xmlText($node($query, 'TransactionStatus'));
    } else {
        $wrapped = optionalProperty($input, 'PosResponse') ?? $input;
        $body = optionalProperty($wrapped, 'Ver1.0') ?? $wrapped;
        $gateway = property(property($body, 'Header'), 'GatewayRspCode');
        $query = optionalProperty(property($body, 'Transaction'), 'CheckQuery') ?? property($body, 'CheckQuery');
        $status = property($query, 'TransactionStatus');
    }
    $response = [];
    $code = porticoInt($gateway);
    if ($code !== null) {
        $response['Header'] = ['GatewayRspCode' => $code];
    }
    if (is_string($status)) {
        $response['CheckQuery'] = ['TransactionStatus' => $status];
    }
    return $response ?: null;
}

function elavonBody(mixed $input): ?array
{
    if (!is_string($input)) {
        return null;
    }
    $root = xmlRoot($input);
    if (!xmlMatches($root, 'txn', '')) {
        return null;
    }
    $response = [];
    foreach (['ssl_result', 'ssl_result_message', 'ssl_issuer_response', 'errorCode'] as $field) {
        $value = xmlText(xmlChild($root, $field));
        if ($value !== null) {
            $response[$field] = $value;
        }
    }
    return $response ?: null;
}

function nachaBody(mixed $input): ?array
{
    if (is_string($input)) {
        $line = preg_replace('/\r?\n\z/', '', $input);
        if (!preg_match('/\A799[ -~]{91}\z/', $line)) {
            return null;
        }
        $code = substr($line, 3, 3);
    } else {
        $code = property($input, 'returnCode');
    }
    return is_string($code) && preg_match('/\AR[0-9]{2}\z/', $code) ? ['returnCode' => $code] : null;
}

function isoBody(mixed $input): ?array
{
    $response = jsonBody($input);
    $mti = property($response, 'mti');
    if ($mti !== ResponseSlot::Missing && (!is_string($mti) || !preg_match('/\A0[1-8][1357][0-5]\z/', $mti))) {
        return null;
    }
    $fields = optionalProperty($response, 'fields') ?? $response;
    $value = property($fields, '39');
    return is_string($value) ? ['39' => $value] : null;
}

function decodeBody(mixed $input, string $format): mixed
{
    try {
        return match ($format) {
            'json' => jsonBody($input),
            'form' => formBody($input),
            'heartland' => heartlandBody($input),
            'elavon' => elavonBody($input),
            'nacha' => nachaBody($input),
            'iso' => isoBody($input),
        };
    } catch (\JsonException | \UnexpectedValueException) {
        return null;
    }
}
