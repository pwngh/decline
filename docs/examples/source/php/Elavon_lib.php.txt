<?php

/**
 * CodeIgniter library for the Elavon Converge XML API.
 * Install as application/libraries/Elavon_lib.php.
 *
 * Sends XML-form card transactions and interprets Converge replies
 * with the local pwngh/decline catalog. Requires PHP 8.2+.
 */

// Elavon Converge XML endpoints
//
// Demo         https://api.demo.convergepay.com/VirtualMerchantDemo/processxml.do
// Production   https://api.convergepay.com/VirtualMerchant/processxml.do
// Reference    https://developer.elavon.com/products/xml-api/v1/api-reference

// Demo testing
//
// Request fixture   Use the Credit Card Sale request sample with demo credentials.
// Payment fields    The Converge XML reference lists the fields for each transaction type.

declare(strict_types=1);

if (
    PHP_SAPI !== 'cli'
    && PHP_SAPI !== 'phpdbg'
    && realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__
) {
    defined('BASEPATH') or exit('No direct script access allowed');
}

final class Elavon_lib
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
        return ['Provider' => 'elavon'];
    }

    public function __serialize(): array
    {
        throw new LogicException('Gateway credentials cannot be serialized.');
    }

    public function ChargeCard(#[SensitiveParameter] mixed $fields): array
    {
        return $this->request('ccsale', $fields);
    }

    public function CaptureCharge(#[SensitiveParameter] mixed $fields): array
    {
        return $this->request('cccomplete', $fields);
    }

    public function Void(#[SensitiveParameter] mixed $fields): array
    {
        return $this->request('ccvoid', $fields);
    }

    public function Refund(#[SensitiveParameter] mixed $fields): array
    {
        return $this->request('ccreturn', $fields);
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

            $endpoint = $this->config['endpoint']
                ?? 'https://api.demo.convergepay.com/VirtualMerchantDemo/processxml.do';

            if (parse_url($endpoint, PHP_URL_SCHEME) !== 'https') {
                return $this->result([], null);
            }

            $method = 'POST';
            $headers = $this->config['headers'] ?? [];
            $fields['ssl_transaction_type'] = $operation;
            $fields = array_merge($fields, $this->config['credentials'] ?? []);
            $headers[] = 'Content-Type: application/x-www-form-urlencoded';
            $body = http_build_query(['xmldata' => '<txn>' . $this->xml($fields) . '</txn>']);

            [$status, $response] = $this->send($method, $endpoint, $headers, $body);

            if (!is_int($status) || !is_string($response) || strlen($response) > 1048576) {
                return $this->result([], null);
            }

            $report = \Decline\inspect([
                'processor' => 'elavon',
                'operation' => 'sale',
                'response' => $response,
            ]);
        } catch (Throwable) {
            return $this->result([], is_int($status) ? $status : null);
        }

        return $this->result($report, $status);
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

    private function xml(array $fields): string
    {
        $text = '';

        foreach ($fields as $name => $value) {
            if (!is_string($name) || !preg_match('/^[A-Za-z_][A-Za-z0-9_]*$/D', $name)) {
                throw new InvalidArgumentException('Invalid XML element.');
            }

            $content = is_array($value)
                ? $this->xml($value)
                : htmlspecialchars((string) $value, ENT_XML1 | ENT_QUOTES, 'UTF-8');
            $text .= "<$name>$content</$name>";
        }

        return $text;
    }

    private function result(array $report, ?int $status): array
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
            'Transaction_Ref_Id' => null,
            'Auth_Code' => null,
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
