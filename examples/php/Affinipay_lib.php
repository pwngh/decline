<?php

/**
 * CodeIgniter library for AffiniPay / 8am payment transactions.
 * Install as application/libraries/Affinipay_lib.php.
 *
 * Sends card and bank requests and interprets replies and failed-charge
 * events with the local pwngh/decline catalog. Requires PHP 8.2+.
 */

// AffiniPay / 8am Payments API
//
// Base URL    https://api.8am.com/v1
// Reference   https://developers.8am.com/reference/api

// Test-mode values
//
// Credentials        Use a test-mode secret key and a test bank account.
// Visa test card     4242424242424242  Use a future expiration date.
// ACH test decline   Routing 000000013  Account 1000000005  ach_insufficient_funds
// Test matrices      https://developers.8am.com/reference/api#testing

declare(strict_types=1);

if (
    PHP_SAPI !== 'cli'
    && PHP_SAPI !== 'phpdbg'
    && realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__
) {
    defined('BASEPATH') or exit('No direct script access allowed');
}

final class Affinipay_lib
{
    private array $config;
    private ?Closure $transport;

    public function __construct(#[SensitiveParameter] array $config = [], ?Closure $transport = null)
    {
        $this->config = $config;
        $this->transport = $transport;
    }

    public function __debugInfo(): array
    {
        return ['Provider' => 'affinipay'];
    }

    public function __serialize(): array
    {
        throw new LogicException('Gateway credentials cannot be serialized.');
    }

    public function ChargeCard(#[SensitiveParameter] mixed $fields): array
    {
        return $this->request('charge', $fields);
    }

    public function ChargeBank(#[SensitiveParameter] mixed $fields): array
    {
        return $this->request('charge', $fields);
    }

    public function Void(#[SensitiveParameter] mixed $fields): array
    {
        return $this->request('void', $fields);
    }

    public function Refund(#[SensitiveParameter] mixed $fields): array
    {
        return $this->request('refund', $fields);
    }

    public function GetTransactionById(#[SensitiveParameter] mixed $fields): array
    {
        return $this->request('lookup', $fields);
    }

    /** Accept an event after the host has verified its signature. */
    public function FailedChargeEvent(#[SensitiveParameter] mixed $event): array
    {
        try {
            if (!function_exists('Decline\\inspect')) {
                require_once $this->config['autoload'] ?? getcwd() . '/vendor/autoload.php';
            }

            if (!is_array($event) || ($event['type'] ?? null) !== 'transaction.failed') {
                return $this->result([], 200);
            }

            return $this->result(\Decline\inspect([
                'processor' => 'affinipay',
                'operation' => 'charge',
                'response' => $event,
            ]), 200);
        } catch (Throwable) {
            return $this->result([], null);
        }
    }

    private function request(string $operation, #[SensitiveParameter] mixed $fields): array
    {
        $status = null;
        $report = [];

        try {
            if (!is_array($fields)) {
                return $this->result([], null);
            }

            if (!function_exists('Decline\\inspect')) {
                require_once $this->config['autoload'] ?? getcwd() . '/vendor/autoload.php';
            }

            $endpoint = $this->config['endpoint'] ?? 'https://api.8am.com/v1';

            if (parse_url($endpoint, PHP_URL_SCHEME) !== 'https') {
                return $this->result([], null);
            }

            $method = 'POST';
            $headers = $this->config['headers'] ?? [];
            $base = rtrim($endpoint, '/');

            if ($operation === 'charge') {
                $endpoint = $base . '/charges';
            } else {
                $id = $fields['id'] ?? null;

                if (!is_string($id) || !preg_match('/^[A-Za-z0-9_-]+$/D', $id)) {
                    return $this->result([], null);
                }

                unset($fields['id']);
                $endpoint = $base . ($operation === 'refund' ? '/charges/' : '/transactions/') . rawurlencode($id);

                if ($operation === 'lookup') {
                    $method = 'GET';
                } else {
                    $endpoint .= '/' . $operation;
                }
            }

            $headers[] = 'Content-Type: application/json';
            $body = $method === 'GET' ? '' : json_encode((object) $fields, JSON_THROW_ON_ERROR);

            [$status, $response] = $this->send($method, $endpoint, $headers, $body);

            if (!is_int($status) || !is_string($response) || strlen($response) > 1048576) {
                return $this->result([], null);
            }

            $reply = json_decode($response, false, flags: JSON_THROW_ON_ERROR | JSON_BIGINT_AS_STRING);
            $report = \Decline\inspect([
                'processor' => 'affinipay',
                'operation' => 'charge',
                'response' => $reply,
            ]);
        } catch (Throwable) {
            return $this->result([], is_int($status) ? $status : null);
        }

        return $this->result($report, $status, $reply instanceof stdClass ? $reply : null);
    }

    private function send(
        string $method,
        string $endpoint,
        #[SensitiveParameter] array $headers,
        #[SensitiveParameter] string $body
    ): array {
        if ($this->transport !== null) {
            return ($this->transport)($method, $endpoint, $headers, $body);
        }

        if (function_exists('curl_init') && defined('CURL_SSLVERSION_TLSv1_3')) {
            $handle = curl_init($endpoint);

            if (
                $handle === false
                || !curl_setopt_array($handle, [
                    CURLOPT_CUSTOMREQUEST => $method,
                    CURLOPT_RETURNTRANSFER => true,
                    CURLOPT_HTTPHEADER => $headers,
                    CURLOPT_FOLLOWLOCATION => false,
                    CURLOPT_TIMEOUT => 15,
                    CURLOPT_SSL_VERIFYPEER => true,
                    CURLOPT_SSL_VERIFYHOST => 2,
                    CURLOPT_SSLVERSION => CURL_SSLVERSION_TLSv1_3,
                ])
            ) {
                return [0, false];
            }

            if ($method !== 'GET' && !curl_setopt($handle, CURLOPT_POSTFIELDS, $body)) {
                return [0, false];
            }

            $reply = curl_exec($handle);

            return [curl_getinfo($handle, CURLINFO_RESPONSE_CODE), $reply];
        }

        $context = stream_context_create([
            'http' => [
                'method' => $method,
                'header' => implode("\r\n", $headers),
                'content' => $body,
                'timeout' => 15,
                'ignore_errors' => true,
                'follow_location' => 0,
            ],
            'ssl' => [
                'verify_peer' => true,
                'verify_peer_name' => true,
                'crypto_method' => STREAM_CRYPTO_METHOD_TLSv1_3_CLIENT,
            ],
        ]);
        $reply = @file_get_contents($endpoint, false, $context, 0, 1048577);
        preg_match('~^HTTP/\S+ (\d{3})~', $http_response_header[0] ?? '', $match);

        return [(int) ($match[1] ?? 0), $reply];
    }

    private function reference(mixed $value): ?string
    {
        if (!is_string($value) && !is_int($value)) {
            return null;
        }

        $value = (string) $value;

        return preg_match('/^[A-Za-z0-9_-]{1,128}$/D', $value) === 1 ? $value : null;
    }

    private function result(array $report, ?int $status, ?stdClass $reply = null): array
    {
        $primary = $report['primary'] ?? [];
        $signals = $report['signals'] ?? [];
        $ok = $status >= 200 && $status < 300;
        $reason = $primary['reason'] ?? null;
        $declined = in_array($primary['errorKind'] ?? null, ['issuer_decline', 'payment_decline'], true);
        $usable = $ok || ($declined && in_array($status, [400, 402, 422], true));
        $outcome = match (true) {
            !$usable => $status ? 'http_error' : 'transport_error',
            $declined => 'declined',
            $reason === 'approved', $reason === 'held_for_review' => $reason,
            default => 'unresolved',
        };
        $codes = [];
        $advice = [];
        $version = $primary['dataVersion'] ?? null;

        foreach ($signals as $signal) {
            $row = $signal['result'];
            $version ??= $row['dataVersion'] ?? null;

            if (!isset($row['baseAction'])) {
                continue;
            }

            $codes[] = [
                'field' => $signal['field'],
                'code' => $row['code'],
            ];

            if (($row['errorKind'] ?? null) === 'network_advice') {
                $advice[] = $row;
            }
        }

        return [
            'Result' => $outcome === 'approved',
            'Result_Message' => $primary['processorText'] ?? $outcome,
            'Transaction_Ref_Id' => $this->reference($reply->id ?? null),
            'Auth_Code' => $outcome === 'approved'
                ? $this->reference($reply->authorization_code ?? null)
                : null,
            'Error_Code' => $outcome === 'approved'
                ? null
                : ($primary['code'] ?? null),
            'Error_Message' => $outcome === 'approved'
                ? null
                : ($primary['processorText'] ?? null),
            'Status_Code' => $primary['code'] ?? null,
            'HTTP_Status' => $status,
            'Payment_Processor_Payload_JSON' => json_encode($codes, JSON_THROW_ON_ERROR),
            'Outcome' => $outcome,
            'Reason' => $reason,
            'Next_Step' => $primary['baseAction'] ?? null,
            'Card_Status' => $primary['cardStatus'] ?? null,
            'Retire_Card' => $usable && ($primary['cardStatus'] ?? '') === 'retire',
            'Reverify_Card' => $usable && ($primary['cardStatus'] ?? '') === 'reverify',
            'Stop_Recurring' => $usable && in_array(
                'stop_recurring',
                array_column($advice, 'baseAction'),
                true
            ),
            'Advice' => $advice,
            'Signals' => $signals,
            'Sources' => $primary['sources'] ?? [],
            'Catalog_Version' => $version,
        ];
    }
}
