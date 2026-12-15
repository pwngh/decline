<?php

/**
 * CodeIgniter library for NMI Transaction API requests.
 * Install as application/libraries/Nmi_lib.php.
 *
 * Sends form-encoded card and ACH transactions and interprets query-string
 * replies with the local pwngh/decline catalog. Requires PHP 8.2+.
 */

// NMI Transaction API endpoint
//
// Endpoint    https://secure.networkmerchants.com/api/transact.php
// Reference   https://docs.nmi.com/docs/processing

// Sandbox testing
//
// Credentials   Use a sandbox security key for simulated transactions.
// Visa          4111111111111111  Expiry 10/29
// AVS match     Address1 888  ZIP 77777
// CVV match     999
// Test values   https://docs.nmi.com/reference/testing-methods

declare(strict_types=1);

if (
    PHP_SAPI !== 'cli'
    && PHP_SAPI !== 'phpdbg'
    && realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__
) {
    defined('BASEPATH') or exit('No direct script access allowed');
}

final class Nmi_lib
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
        return ['Provider' => 'nmi'];
    }

    public function __serialize(): array
    {
        throw new LogicException('Gateway credentials cannot be serialized.');
    }

    public function ChargeCard(#[SensitiveParameter] mixed $fields): array
    {
        return $this->request('sale', $fields);
    }

    public function ChargeBank(#[SensitiveParameter] mixed $fields): array
    {
        return $this->request('ach', $fields);
    }

    public function CaptureCharge(#[SensitiveParameter] mixed $fields): array
    {
        return $this->request('capture', $fields);
    }

    public function Void(#[SensitiveParameter] mixed $fields): array
    {
        return $this->request('void', $fields);
    }

    public function Refund(#[SensitiveParameter] mixed $fields): array
    {
        return $this->request('refund', $fields);
    }

    private function request(string $operation, #[SensitiveParameter] mixed $fields): array
    {
        $status = null;
        $report = [];

        try {
            if (!is_array($fields)) {
                return $this->result([], null);
            }

            $key = $this->config['security_key'] ?? null;

            if (!is_string($key) || trim($key) === '') {
                $message = 'Configure an NMI security key before sending a request.';

                return array_replace($this->result([], null), [
                    'Outcome' => 'configuration_error',
                    'Result_Message' => $message,
                    'Error_Message' => $message,
                ]);
            }

            if (!function_exists('Decline\\inspect')) {
                require_once $this->config['autoload'] ?? getcwd() . '/vendor/autoload.php';
            }

            $endpoint = $this->config['endpoint']
                ?? 'https://secure.networkmerchants.com/api/transact.php';

            if (parse_url($endpoint, PHP_URL_SCHEME) !== 'https') {
                return $this->result([], null);
            }

            $method = 'POST';
            $headers = $this->config['headers'] ?? [];
            $fields['type'] = $operation === 'ach' ? 'sale' : $operation;
            $fields['payment'] = $operation === 'ach' ? 'check' : ($fields['payment'] ?? 'creditcard');
            $fields['security_key'] = $key;
            $headers[] = 'Content-Type: application/x-www-form-urlencoded';
            $body = http_build_query($fields);

            [$status, $response] = $this->send($method, $endpoint, $headers, $body);

            if (!is_int($status) || !is_string($response) || strlen($response) > 1048576) {
                return $this->result([], null);
            }

            $report = \Decline\inspect([
                'processor' => 'nmi',
                'operation' => 'payment',
                'response' => $response,
            ]);
            $references = $this->references($response);
        } catch (Throwable) {
            return $this->result([], is_int($status) ? $status : null);
        }

        return $this->result($report, $status, $references);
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

    private function references(#[SensitiveParameter] string $response): array
    {
        $references = [];

        foreach (explode('&', ltrim($response, '?')) as $pair) {
            [$key, $value] = array_pad(explode('=', $pair, 2), 2, '');
            $key = urldecode($key);

            if ($key !== 'transactionid' && $key !== 'authcode') {
                continue;
            }

            $value = urldecode($value);
            $valid = !array_key_exists($key, $references) && preg_match('/^[!-~]{1,128}$/D', $value) === 1;
            $references[$key] = $valid ? $value : null;
        }

        return $references;
    }

    private function result(array $report, ?int $status, array $references = []): array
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

            if ($outcome === 'approved' && $signal['field'] === 'response' && $row['reason'] !== 'approved') {
                $outcome = 'unresolved';
            }

            if (($row['errorKind'] ?? null) === 'network_advice') {
                $advice[] = $row;
            }
        }

        return [
            'Result' => $outcome === 'approved',
            'Result_Message' => $primary['processorText'] ?? $outcome,
            'Transaction_Ref_Id' => $references['transactionid'] ?? null,
            'Auth_Code' => $outcome === 'approved'
                ? ($references['authcode'] ?? null)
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
