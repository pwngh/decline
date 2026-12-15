<?php

/**
 * CodeIgniter library for the USAePay REST v2 API.
 * Install as application/libraries/Usaepay_lib.php.
 *
 * Sends card transactions and interprets REST responses with the
 * local pwngh/decline catalog. Requires PHP 8.2+.
 */

// USAePay REST v2 endpoints
//
// Sandbox      https://sandbox.usaepay.com/api/v2/transactions
// Production   https://usaepay.com/api/v2/transactions
// Reference    https://help.usaepay.info/api/rest/

// Sandbox testing
//
// Credentials   Supply authorization headers for your sandbox account.
// Test cards    https://usaepay.zendesk.com/hc/en-gb/articles/49320815675793-Test-Cards

declare(strict_types=1);

if (
    PHP_SAPI !== 'cli'
    && PHP_SAPI !== 'phpdbg'
    && realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__
) {
    defined('BASEPATH') or exit('No direct script access allowed');
}

final class Usaepay_lib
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
        return ['Provider' => 'usaepay'];
    }

    public function __serialize(): array
    {
        throw new LogicException('Gateway credentials cannot be serialized.');
    }

    public function ChargeCard(#[SensitiveParameter] mixed $fields): array
    {
        return $this->request('cc:sale', $fields);
    }

    public function CaptureCharge(#[SensitiveParameter] mixed $fields): array
    {
        // Fail on an expired authorization instead of initiating a new authorization.
        return $this->request('cc:capture:error', $fields);
    }

    public function Void(#[SensitiveParameter] mixed $fields): array
    {
        return $this->request('void', $fields);
    }

    public function Refund(#[SensitiveParameter] mixed $fields): array
    {
        return $this->request('quickrefund', $fields);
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

            $endpoint = $this->config['endpoint'] ?? 'https://sandbox.usaepay.com/api/v2/transactions';

            if (parse_url($endpoint, PHP_URL_SCHEME) !== 'https') {
                return $this->result([], null);
            }

            $method = 'POST';
            $headers = $this->config['headers'] ?? [];
            $headers[] = 'Content-Type: application/json';
            $fields['command'] = $operation;
            $body = json_encode((object) $fields, JSON_THROW_ON_ERROR);

            [$status, $response] = $this->send($method, $endpoint, $headers, $body);

            if (!is_int($status) || !is_string($response) || strlen($response) > 1048576) {
                return $this->result([], null);
            }

            $reply = json_decode($response, false, flags: JSON_THROW_ON_ERROR | JSON_BIGINT_AS_STRING);
            $report = \Decline\inspect([
                'processor' => 'usaepay',
                'operation' => 'transaction',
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
            'Transaction_Ref_Id' => $this->reference($reply->refnum ?? null),
            'Auth_Code' => $outcome === 'approved'
                ? $this->reference($reply->authcode ?? null)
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
