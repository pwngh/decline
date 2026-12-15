<?php

/**
 * CodeIgniter 3 library for Braintree payment transactions.
 * Install as application/libraries/Braintree_lib.php.
 *
 * Sends merchant REST XML requests and interprets transaction signals with
 * the local pwngh/decline catalog. Requires PHP 8.2+ with DOM.
 */

// Braintree merchant REST API
//
// Sandbox       https://api.sandbox.braintreegateway.com/merchants/{merchant_id}
// Production    https://api.braintreegateway.com/merchants/{merchant_id}
// Credentials   HTTP Basic authentication with the public key and private key.
// API version   6

// Sandbox testing
//
// Visa test card      4111111111111111       Use in a sandbox tokenization flow.
// Payment nonces      fake-valid-nonce       fake-valid-visa-nonce
// ACH                 Supply a verified, vaulted US bank account token.
// Test values         https://developer.paypal.com/braintree/docs/reference/general/testing/php

declare(strict_types=1);

if (
    PHP_SAPI !== 'cli'
    && PHP_SAPI !== 'phpdbg'
    && realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__
) {
    defined('BASEPATH') or exit('No direct script access allowed');
}

class Braintree_lib
{
    /** @var WeakReference<object>|null */
    private ?WeakReference $ci = null;
    private ?SensitiveParameterValue $credentials = null;
    private bool $sandbox = true;
    private string $api_url = self::SANDBOX_URL;
    private ?Closure $transport = null;

    private float $timeout_seconds = 30.0;
    private float $connect_timeout_seconds = 10.0;
    private ?string $configuration_error = null;
    private ?string $credential_error = null;

    private const SANDBOX_URL = 'https://api.sandbox.braintreegateway.com';
    private const PRODUCTION_URL = 'https://api.braintreegateway.com';

    private const REFUSAL_OUTCOMES = [
        'processor_declined' => 'declined',
        'gateway_rejected' => 'gateway_rejected',
        'settlement_declined' => 'settlement_declined',
        'failed' => 'gateway_error',
        'authorization_expired' => 'authorization_expired',
    ];

    /**
     * The next operation reports any configuration errors.
     *
     * Configuration keys
     *     Merchant_Id            Also accepts merchant_id.
     *     Public_Key             Also accepts public_key.
     *     Private_Key            Also accepts private_key.
     *     Sandbox                Defaults to true. Also accepts sandbox.
     *     timeout_seconds        Request timeout in seconds.
     *     connect_timeout_secondscURL connection timeout in seconds.
     *     transport              Callable receiving method, URL, headers, body.
     */
    public function __construct(
        #[SensitiveParameter] mixed $config = [],
        #[SensitiveParameter] mixed $transport = null
    ) {
        try {
            if (function_exists('get_instance')) {
                $instance = get_instance();

                if (is_object($instance)) {
                    $this->ci = WeakReference::create($instance);
                }
            }

            if (!is_array($config)) {
                throw new InvalidArgumentException('Supply the library configuration as an array.');
            }

            $this->selectEnvironment(self::configValue($config, 'sandbox', 'Sandbox', true));
            $this->timeout_seconds = self::timeoutSeconds($config, 'timeout_seconds', 30.0);
            $this->connect_timeout_seconds = self::timeoutSeconds($config, 'connect_timeout_seconds', 10.0);

            if ($transport === null) {
                $transport = $config['transport'] ?? null;
            }

            if ($transport !== null) {
                if (!is_callable($transport)) {
                    throw new InvalidArgumentException('The configured transport must be callable.');
                }

                $this->transport = Closure::fromCallable($transport);
            }

            $merchant_id = self::configValue($config, 'merchant_id', 'Merchant_Id');
            $public_key = self::configValue($config, 'public_key', 'Public_Key');
            $private_key = self::configValue($config, 'private_key', 'Private_Key');

            if ($merchant_id !== null || $public_key !== null || $private_key !== null) {
                $this->SetCredentials([
                    'merchant_id' => $merchant_id,
                    'public_key' => $public_key,
                    'private_key' => $private_key,
                ]);
            }
        } catch (InvalidArgumentException $exception) {
            $this->configuration_error = $exception->getMessage();
        } catch (Throwable) {
            $this->configuration_error = 'Could not initialize the Braintree library.';
        }
    }

    /**
     * Pass the merchant ID, public key and private key in order or as a configuration array.
     * A failed replacement clears all keys.
     *
     * @return array{Result: bool, Result_Message: string}
     */
    public function SetCredentials(
        #[SensitiveParameter] mixed $merchant_id = null,
        #[SensitiveParameter] mixed $public_key = null,
        #[SensitiveParameter] mixed $private_key = null,
        #[SensitiveParameter] mixed ...$settings
    ): array {
        $this->credentials = null;

        try {
            if ($this->configuration_error !== null) {
                throw new InvalidArgumentException($this->configuration_error);
            }

            if (is_array($merchant_id)) {
                if ($public_key !== null || $private_key !== null || $settings !== []) {
                    throw new InvalidArgumentException(
                        'Supply one credential array or individual credential arguments.'
                    );
                }

                $settings = $merchant_id;
            } else {
                $arguments = [
                    'merchant_id' => $merchant_id,
                    'public_key' => $public_key,
                    'private_key' => $private_key,
                ];

                foreach ($arguments as $name => $value) {
                    if ($value !== null) {
                        $settings[$name] = $value;
                    }
                }
            }

            $names = ['merchant_id', 'Merchant_Id', 'public_key', 'Public_Key', 'private_key', 'Private_Key'];

            if (array_diff(array_keys($settings), $names)) {
                throw new InvalidArgumentException('Unknown credential setting.');
            }

            $merchant_id = self::configValue($settings, 'merchant_id', 'Merchant_Id');
            $public_key = self::configValue($settings, 'public_key', 'Public_Key');
            $private_key = self::configValue($settings, 'private_key', 'Private_Key');

            if (!is_string($merchant_id) || !preg_match('/\A[A-Za-z0-9_-]+\z/', $merchant_id)) {
                throw new InvalidArgumentException('Supply a valid Braintree merchant ID.');
            }

            if (
                !is_string($public_key)
                || !is_string($private_key)
                || trim($public_key) === ''
                || trim($private_key) === ''
            ) {
                throw new InvalidArgumentException('Supply both the Braintree public and private keys.');
            }

            if (str_contains($public_key, ':') || preg_match('/[\x00-\x20\x7f]/', $public_key . $private_key)) {
                throw new InvalidArgumentException('Invalid Braintree API key format.');
            }

            $this->credentials = new SensitiveParameterValue([
                'merchant_id' => $merchant_id,
                'authorization' => 'Basic ' . base64_encode($public_key . ':' . $private_key),
            ]);
            $this->credential_error = null;

            return [
                'Result' => true,
                'Result_Message' => 'Merchant credentials updated.',
            ];
        } catch (InvalidArgumentException $exception) {
            $this->credential_error = $exception->getMessage();

            return [
                'Result' => false,
                'Result_Message' => $this->credential_error,
            ];
        }
    }

    /**
     * Create a card sale or an authorization.
     *
     * Input fields
     *     Amount                 Required. Decimal in major currency units.
     *     Payment_Method_Nonce   Single-use token from a client-side tokenization flow.
     *     Payment_Method_Token   Alternative to a nonce for a vaulted card.
     *     Auth_Only              Optional. Set to true to defer submission for settlement.
     *     Submit_For_Settlement  Alternative boolean. Defaults to true for a sale.
     *     Merchant_Account_Id    Optional processing account, which determines currency.
     *     Order_Id               Optional merchant order reference.
     *     Device_Data            Optional client-collected fraud detection data.
     *
     * Outcome and Status_Code describe the operation. Advice carries network instructions.
     *
     * @return array<string, mixed>
     */
    public function ChargeCard(#[SensitiveParameter] mixed $args_array = null): array
    {
        return $this->execute(__FUNCTION__, $args_array);
    }

    /**
     * Submit a US bank account debit for settlement.
     *
     * Input fields
     *     Amount                 Required. Decimal in major currency units.
     *     Payment_Method_Token   Required. Verified US bank account token from the vault.
     *     Merchant_Account_Id    Optional ACH-enabled merchant account.
     *     Order_Id               Optional merchant order reference.
     *     Device_Data            Optional client-collected fraud detection data.
     *
     * Outcome and Status_Code describe the operation. Advice carries network instructions.
     *
     * @return array<string, mixed>
     */
    public function ChargeBank(#[SensitiveParameter] mixed $args_array = null): array
    {
        return $this->execute(__FUNCTION__, $args_array);
    }

    /**
     * Submit an existing authorization for settlement.
     *
     * Input fields
     *     Transaction_Ref_Id     Required. The authorization transaction ID.
     *     Amount                 Optional. Omit to submit the full authorized amount.
     *
     * Outcome and Status_Code describe the operation. Advice carries network instructions.
     *
     * @return array<string, mixed>
     */
    public function CaptureCharge(#[SensitiveParameter] mixed $args_array = null): array
    {
        return $this->execute(__FUNCTION__, $args_array);
    }

    /**
     * Void an eligible unsettled transaction.
     *
     * Input fields
     *     Transaction_Ref_Id     Required. The original Braintree transaction ID.
     *
     * Outcome and Status_Code describe the operation. Advice carries network instructions.
     *
     * @return array<string, mixed>
     */
    public function Void(#[SensitiveParameter] mixed $args_array = null): array
    {
        return $this->execute(__FUNCTION__, $args_array);
    }

    /**
     * Refund an eligible settled transaction.
     *
     * Input fields
     *     Transaction_Ref_Id     Required. The sale transaction ID.
     *     Amount                 Optional. Omit to request the gateway default refund amount.
     *
     * Outcome and Status_Code describe the operation. Advice carries network instructions.
     *
     * @return array<string, mixed>
     */
    public function Refund(#[SensitiveParameter] mixed $args_array = null): array
    {
        return $this->execute(__FUNCTION__, $args_array);
    }

    /**
     * Retrieve the current transaction record.
     *
     * Input fields
     *     Transaction_Ref_Id     Required. The Braintree transaction ID.
     *
     * Result indicates lookup success. Status_Code describes the payment.
     *
     * @return array<string, mixed>
     */
    public function GetTransactionById(#[SensitiveParameter] mixed $args_array = null): array
    {
        return $this->execute(__FUNCTION__, $args_array);
    }

    /** @return array{Sandbox: bool, API_URL: string, Credentials_Set: bool} */
    public function __debugInfo(): array
    {
        return [
            'Sandbox' => $this->sandbox,
            'API_URL' => $this->api_url,
            'Credentials_Set' => $this->credentials !== null,
        ];
    }

    public function __serialize(): array
    {
        throw new LogicException('Gateway credentials cannot be serialized.');
    }

    /** @param array<array-key, mixed> $settings */
    private static function configValue(
        #[SensitiveParameter] array $settings,
        string $gateway_name,
        string $legacy_name,
        mixed $default = null
    ): mixed {
        $has_gateway_name = array_key_exists($gateway_name, $settings);
        $has_legacy_name = array_key_exists($legacy_name, $settings);

        if ($has_gateway_name && $has_legacy_name && $settings[$gateway_name] !== $settings[$legacy_name]) {
            throw new InvalidArgumentException("Conflicting values for $gateway_name and $legacy_name.");
        }

        if ($has_gateway_name) {
            return $settings[$gateway_name];
        }

        if ($has_legacy_name) {
            return $settings[$legacy_name];
        }

        return $default;
    }

    private function selectEnvironment(mixed $sandbox): void
    {
        if (is_string($sandbox)) {
            $sandbox = strtolower(trim($sandbox));
        }

        $this->sandbox = match ($sandbox) {
            true, 1, '1', 'true', 'yes', 'on' => true,
            false, 0, '0', 'false', 'no', 'off' => false,
            default => throw new InvalidArgumentException(
                'Sandbox must be a boolean or a recognized true/false value.'
            ),
        };

        $this->api_url = self::SANDBOX_URL;

        if (!$this->sandbox) {
            $this->api_url = self::PRODUCTION_URL;
        }
    }

    /** @param array<array-key, mixed> $config */
    private static function timeoutSeconds(#[SensitiveParameter] array $config, string $key, float $default): float
    {
        $value = $config[$key] ?? $default;

        if (!is_numeric($value)) {
            throw new InvalidArgumentException("$key must be a positive number of seconds.");
        }

        $seconds = (float) $value;

        if (!is_finite($seconds) || $seconds <= 0 || $seconds * 1000 >= PHP_INT_MAX) {
            throw new InvalidArgumentException("$key must be a finite, positive HTTP timeout.");
        }

        return $seconds;
    }

    private function loadCatalog(): bool
    {
        if (function_exists('Decline\\inspect')) {
            return true;
        }

        $candidates = [];
        $ci = $this->ci?->get();

        if (isset($ci->config) && is_object($ci->config) && is_callable([$ci->config, 'item'])) {
            $configured = $ci->config->item('composer_autoload');

            if (is_string($configured)) {
                $candidates[] = $configured;
            }
        }

        foreach (['APPPATH', 'FCPATH'] as $constant_name) {
            if (defined($constant_name) && is_string(constant($constant_name))) {
                $candidates[] = rtrim(constant($constant_name), '/\\') . '/vendor/autoload.php';
            }
        }

        $directory = __DIR__;

        for ($level = 0; $level <= 5; $level++) {
            $candidates[] = $directory . '/vendor/autoload.php';
            $parent = dirname($directory);

            if ($parent === $directory) {
                break;
            }

            $directory = $parent;
        }

        foreach (array_unique($candidates) as $candidate) {
            $file = realpath($candidate);

            if ($file !== false && is_file($file) && is_readable($file)) {
                require_once $file;

                if (function_exists('Decline\\inspect')) {
                    return true;
                }
            }
        }

        return false;
    }

    /** @return array<string, mixed> */
    private function execute(string $operation, #[SensitiveParameter] mixed $args_array): array
    {
        $configuration_error = $this->configuration_error ?? $this->credential_error;

        if ($configuration_error !== null) {
            return $this->failureResult('merchant_error', $configuration_error);
        }

        if ($this->credentials === null) {
            return $this->failureResult('merchant_error', 'Set merchant credentials before submitting a request.');
        }

        if (!is_array($args_array)) {
            return $this->failureResult('invalid_request', 'Supply transaction arguments as an array.');
        }

        if (!class_exists(DOMDocument::class, false)) {
            return $this->failureResult('merchant_error', 'Enable the PHP DOM extension to use Braintree REST XML.');
        }

        try {
            list($method, $path, $body, $submit_for_settlement) = $this->buildRequest($operation, $args_array);
        } catch (InvalidArgumentException $exception) {
            return $this->failureResult('invalid_request', $exception->getMessage());
        } catch (Throwable) {
            return $this->failureResult('invalid_request', 'Could not encode the Braintree payment request.');
        }

        // Resolve the catalog before sending a payment. Never replay an uncertain write.
        try {
            if (!$this->loadCatalog()) {
                return $this->failureResult(
                    'merchant_error',
                    'Install pwngh/decline and load its Composer autoloader.'
                );
            }
        } catch (Throwable) {
            return $this->failureResult(
                'merchant_error',
                'The pwngh/decline Composer installation could not be loaded.'
            );
        }

        $credentials = $this->credentials->getValue();
        $url = $this->api_url . '/merchants/' . rawurlencode($credentials['merchant_id']) . $path;

        $headers = [
            'Accept' => 'application/xml',
            'Content-Type' => 'application/xml',
            'X-ApiVersion' => '6',
            'User-Agent' => 'Braintree_lib/1 (CodeIgniter 3)',
            'Authorization' => $credentials['authorization'],
        ];

        try {
            $http = $this->send($method, $url, $headers, $body);
        } catch (UnexpectedValueException) {
            return $this->failureResult(
                'protocol_error',
                'The transport must return an HTTP status and a response body.'
            );
        } catch (Throwable) {
            // I/O diagnostics can contain request headers and payment details.
            return $this->failureResult(
                'transport_error',
                'Could not complete the gateway exchange. Reconcile the original transaction before resubmitting.'
            );
        }

        $status = $http['status'];

        try {
            $envelope = $this->decodeResponse($http['body']);
        } catch (Throwable) {
            if ($status >= 200 && $status < 300) {
                return $this->failureResult('protocol_error', 'Braintree returned an unusable XML response.', $status);
            }

            // Authentication failures and infrastructure responses may have an empty or HTML body.
            $envelope = [];
        }

        try {
            return $this->interpretResponse($envelope, $operation, $status, $submit_for_settlement);
        } catch (Throwable) {
            return $this->failureResult(
                'protocol_error',
                'Could not interpret the Braintree response. Reconcile the original transaction.',
                $status
            );
        }
    }

    /**
     * @param 'GET'|'POST'|'PUT' $method
     * @param array<string, string> $headers
     * @return array{status: int, body: string}
     */
    private function send(
        string $method,
        #[SensitiveParameter] string $url,
        #[SensitiveParameter] array $headers,
        #[SensitiveParameter] string $body
    ): array {
        if ($this->transport !== null) {
            try {
                $response = ($this->transport)($method, $url, $headers, $body);
            } catch (Throwable) {
                throw new RuntimeException('The injected HTTP transport failed.');
            }

            if (!is_array($response) || !is_int($response['status'] ?? null) || !is_string($response['body'] ?? null)) {
                throw new UnexpectedValueException();
            }

            if ($response['status'] < 100 || $response['status'] > 599) {
                throw new UnexpectedValueException();
            }

            return $response;
        }

        $header_lines = [];

        foreach ($headers as $name => $value) {
            $header_lines[] = $name . ': ' . $value;
        }

        if (function_exists('curl_init') && defined('CURL_SSLVERSION_TLSv1_3')) {
            return $this->sendWithCurl($method, $url, $header_lines, $body);
        }

        return $this->sendWithStream($method, $url, $header_lines, $body);
    }

    /**
     * @param 'GET'|'POST'|'PUT' $method
     * @param list<string> $headers
     * @return array{status: int, body: string}
     */
    private function sendWithCurl(
        string $method,
        #[SensitiveParameter] string $url,
        #[SensitiveParameter] array $headers,
        #[SensitiveParameter] string $body
    ): array {
        $handle = curl_init($url);

        if ($handle === false) {
            throw new RuntimeException('Could not initialize cURL.');
        }

        $connect_timeout = min($this->connect_timeout_seconds, $this->timeout_seconds);

        $options = [
            CURLOPT_CUSTOMREQUEST => $method,
            CURLOPT_HTTPHEADER => $headers,
            CURLOPT_RETURNTRANSFER => true,
            CURLOPT_FOLLOWLOCATION => false,
            CURLOPT_SSL_VERIFYPEER => true,
            CURLOPT_SSL_VERIFYHOST => 2,
            CURLOPT_SSLVERSION => CURL_SSLVERSION_TLSv1_3,
            CURLOPT_NOSIGNAL => true,
            CURLOPT_CONNECTTIMEOUT_MS => (int) ceil($connect_timeout * 1000),
            CURLOPT_TIMEOUT_MS => (int) ceil($this->timeout_seconds * 1000),
        ];

        if ($method !== 'GET') {
            $options[CURLOPT_POSTFIELDS] = $body;
        }

        if (!curl_setopt_array($handle, $options)) {
            throw new RuntimeException('Could not configure cURL.');
        }

        $response = curl_exec($handle);
        $status = curl_getinfo($handle, CURLINFO_RESPONSE_CODE);

        if (!is_string($response) || $status < 100 || $status > 599) {
            throw new RuntimeException('The HTTPS exchange failed.');
        }

        return [
            'status' => $status,
            'body' => $response,
        ];
    }

    /**
     * @param 'GET'|'POST'|'PUT' $method
     * @param list<string> $headers
     * @return array{status: int, body: string}
     */
    private function sendWithStream(
        string $method,
        #[SensitiveParameter] string $url,
        #[SensitiveParameter] array $headers,
        #[SensitiveParameter] string $body
    ): array {
        $headers[] = 'Connection: close';

        $http = [
            'method' => $method,
            'header' => implode("\r\n", $headers),
            'timeout' => $this->timeout_seconds,
            'ignore_errors' => true,
            'follow_location' => 0,
        ];

        if ($method !== 'GET') {
            $http['content'] = $body;
        }

        $context = stream_context_create([
            'http' => $http,
            'ssl' => [
                'verify_peer' => true,
                'verify_peer_name' => true,
                'crypto_method' => STREAM_CRYPTO_METHOD_TLSv1_3_CLIENT,
            ],
        ]);

        $stream = @fopen($url, 'rb', false, $context);

        if ($stream === false) {
            throw new RuntimeException('Could not open the HTTPS connection.');
        }

        try {
            $response = @stream_get_contents($stream);
            $metadata = stream_get_meta_data($stream);
        } finally {
            fclose($stream);
        }

        if ($response === false || $metadata['timed_out']) {
            throw new RuntimeException('The HTTPS response was incomplete.');
        }

        $status = null;

        foreach ($metadata['wrapper_data'] ?? [] as $header) {
            if (preg_match('~^HTTP/\S+ ([1-5][0-9]{2})\b~', $header, $match) === 1) {
                $status = (int) $match[1];
            }
        }

        if ($status === null) {
            throw new RuntimeException('Braintree returned no HTTP status.');
        }

        return [
            'status' => $status,
            'body' => $response,
        ];
    }

    /**
     * Build an SDK-compatible merchant API request. The HTTP layer supplies
     * the environment, merchant path and Basic authentication.
     *
     * @param array<array-key, mixed> $args
     * @return array{'POST'|'GET'|'PUT', string, string, ?bool} HTTP method, merchant-relative
     *     path, XML, and requested card settlement mode (null for other operations).
     */
    private function buildRequest(string $operation, #[\SensitiveParameter] array $args): array
    {
        $allowed = match ($operation) {
            'ChargeCard' => [
                'amount', 'paymentmethodnonce', 'paymentmethodtoken', 'authonly',
                'submitforsettlement', 'orderid', 'merchantaccountid', 'devicedata',
            ],
            'ChargeBank' => ['amount', 'paymentmethodtoken', 'orderid', 'merchantaccountid', 'devicedata'],
            'CaptureCharge', 'Refund' => ['transactionrefid', 'amount'],
            'Void', 'GetTransactionById' => ['transactionrefid'],
            default => throw new LogicException('Unsupported transaction operation.')
        };

        $fields = [];

        foreach ($args as $name => $value) {
            if (!is_string($name)) {
                throw new InvalidArgumentException('Each transaction argument must have a name.');
            }

            $key = strtolower(str_replace('_', '', $name));

            if (!in_array($key, $allowed, true) || array_key_exists($key, $fields)) {
                throw new InvalidArgumentException("Unsupported or repeated argument for $operation.");
            }

            $fields[$key] = $value;
        }

        if ($operation === 'ChargeCard' || $operation === 'ChargeBank') {
            return $this->saleRequest($operation, $fields);
        }

        $transaction_id = $fields['transactionrefid'] ?? null;

        if (!is_string($transaction_id) && !is_int($transaction_id)) {
            throw new InvalidArgumentException('Supply the original Transaction_Ref_Id.');
        }

        if (!preg_match('/\A[A-Za-z0-9_-]+\z/', (string) $transaction_id)) {
            throw new InvalidArgumentException('Transaction_Ref_Id must be a valid Braintree transaction ID.');
        }

        $path = '/transactions/' . rawurlencode((string) $transaction_id);

        if ($operation === 'GetTransactionById') {
            return ['GET', $path, '', null];
        }

        if ($operation === 'Void') {
            return ['PUT', $path . '/void', '', null];
        }

        // The SDK marks an omitted amount nil to request full capture or refund.
        $amount = null;

        if (array_key_exists('amount', $fields)) {
            $amount = $this->wireAmount($fields['amount']);
        }

        $body = $this->transactionXml(['amount' => $amount]);

        if ($operation === 'Refund') {
            return ['POST', $path . '/refund', $body, null];
        }

        return ['PUT', $path . '/submit_for_settlement', $body, null];
    }

    /**
     * @param array<string, mixed> $fields
     * @return array{'POST', string, string, ?bool}
     */
    private function saleRequest(string $operation, #[\SensitiveParameter] array $fields): array
    {
        $sale = [
            'type' => 'sale',
            'amount' => $this->wireAmount($fields['amount'] ?? null, $operation === 'ChargeBank'),
        ];

        $has_nonce = array_key_exists('paymentmethodnonce', $fields);
        $has_token = array_key_exists('paymentmethodtoken', $fields);

        if ($operation === 'ChargeBank' && !$has_token) {
            throw new InvalidArgumentException('Supply a verified US bank account Payment_Method_Token.');
        }

        if ($has_nonce === $has_token) {
            throw new InvalidArgumentException('Supply one Payment_Method_Nonce or Payment_Method_Token.');
        }

        $text_fields = [
            'paymentmethodnonce' => 'payment-method-nonce',
            'paymentmethodtoken' => 'payment-method-token',
            'orderid' => 'order-id',
            'merchantaccountid' => 'merchant-account-id',
            'devicedata' => 'device-data',
        ];

        foreach ($text_fields as $name => $tag) {
            if (array_key_exists($name, $fields)) {
                $value = $fields[$name];

                if (!is_string($value) || trim($value) === '') {
                    throw new InvalidArgumentException("Supply a non-empty string for $tag.");
                }

                // Reject characters that XML 1.0 cannot transmit faithfully.
                if (!preg_match('/\A[\x09\x0A\x0D\x20-\x{D7FF}\x{E000}-\x{FFFD}\x{10000}-\x{10FFFF}]*\z/u', $value)) {
                    throw new InvalidArgumentException("Supply valid XML text for $tag.");
                }

                $sale[$tag] = $value;
            }
        }

        $has_auth_flag = array_key_exists('authonly', $fields);
        $has_settlement_flag = array_key_exists('submitforsettlement', $fields);
        $submit_for_settlement = true;

        if ($has_auth_flag && $has_settlement_flag) {
            throw new InvalidArgumentException('Choose one of Auth_Only and Submit_For_Settlement.');
        }

        if ($has_auth_flag || $has_settlement_flag) {
            $flag = $has_auth_flag ? $fields['authonly'] : $fields['submitforsettlement'];

            if (!is_bool($flag)) {
                throw new InvalidArgumentException('Auth_Only and Submit_For_Settlement must be booleans.');
            }

            $submit_for_settlement = $has_auth_flag ? !$flag : $flag;
        }

        $sale['options'] = ['submit-for-settlement' => $submit_for_settlement];

        $expected_settlement = $operation === 'ChargeCard' ? $submit_for_settlement : null;

        return ['POST', '/transactions', $this->transactionXml($sale), $expected_settlement];
    }

    private function wireAmount(#[\SensitiveParameter] mixed $amount, bool $us_bank = false): string
    {
        if (is_float($amount) && is_finite($amount)) {
            $decimal = sprintf('%.2F', $amount);

            if ((float) $decimal !== $amount) {
                throw new InvalidArgumentException('Amount may have at most two decimal places.');
            }

            $amount = $decimal;
        }

        if (!is_int($amount) && !is_string($amount)) {
            throw new InvalidArgumentException('Supply Amount in major currency units, for example "12.50".');
        }

        if (!preg_match('/\A(0|[1-9][0-9]*)(?:\.([0-9]{1,2}))?\z/', (string) $amount, $parts)) {
            throw new InvalidArgumentException('Supply a positive decimal Amount with at most two decimal places.');
        }

        $decimal = $parts[1] . '.' . str_pad($parts[2] ?? '', 2, '0');

        if ($decimal === '0.00') {
            throw new InvalidArgumentException('Amount must be positive.');
        }

        // Preserve explicit whole units for zero-decimal merchant accounts.
        // US bank debits are always denominated in dollars and cents.
        if (!isset($parts[2]) && !$us_bank) {
            return $parts[1];
        }

        return $decimal;
    }

    /** @param array<string, string|bool|null|array<string, bool>> $fields */
    private function transactionXml(#[\SensitiveParameter] array $fields): string
    {
        $document = new DOMDocument('1.0', 'UTF-8');
        $transaction = $document->createElement('transaction');
        $document->appendChild($transaction);
        $this->appendXmlFields($document, $transaction, $fields);

        $xml = $document->saveXML();

        if ($xml === false) {
            throw new RuntimeException('Could not encode the Braintree transaction.');
        }

        return $xml;
    }

    /** @param array<string, string|bool|null|array<string, bool>> $fields */
    private function appendXmlFields(
        #[\SensitiveParameter] DOMDocument $document,
        #[\SensitiveParameter] DOMElement $parent,
        #[\SensitiveParameter] array $fields
    ): void {
        foreach ($fields as $tag => $value) {
            $node = $document->createElement($tag);
            $parent->appendChild($node);

            if (is_array($value)) {
                $this->appendXmlFields($document, $node, $value);
            } elseif ($value === null) {
                $node->setAttribute('nil', 'true');
            } else {
                if (is_bool($value)) {
                    $node->setAttribute('type', 'boolean');
                    $value = $value ? 'true' : 'false';
                }

                $node->appendChild($document->createTextNode($value));
            }
        }
    }

    /**
     * Decode merchant XML into the field names used by the SDK and catalog.
     * Keep codes and IDs as strings, including leading zeros and large IDs.
     *
     * @return array<string, array<array-key, mixed>>
     */
    private function decodeResponse(#[\SensitiveParameter] string $body): array
    {
        if (trim($body) === '' || str_contains($body, "\0") || stripos($body, '<!DOCTYPE') !== false) {
            throw new UnexpectedValueException('Invalid Braintree response XML.');
        }

        $document = new DOMDocument();
        $options = LIBXML_NONET | LIBXML_NOERROR | LIBXML_NOWARNING;

        if (!$document->loadXML($body, $options) || $document->doctype !== null) {
            throw new UnexpectedValueException('Invalid Braintree response XML.');
        }

        $root = $document->documentElement;

        if ($root === null) {
            throw new UnexpectedValueException('Missing root element in Braintree response XML.');
        }

        $name = $this->wireFieldName($root->nodeName);

        if ($name !== 'transaction' && $name !== 'apiErrorResponse') {
            throw new UnexpectedValueException('Unexpected Braintree response element.');
        }

        $value = $this->decodeXmlNode($root);

        if (!is_array($value) || array_is_list($value)) {
            throw new UnexpectedValueException('Expected a Braintree transaction or error record.');
        }

        return [$name => $value];
    }

    private function wireFieldName(string $tag): string
    {
        $key = preg_replace_callback(
            '/[-_](\w)/',
            static fn (array $parts): string => strtoupper($parts[1]),
            $tag
        );

        if ($key === null) {
            throw new UnexpectedValueException('Invalid field name in Braintree response XML.');
        }

        return $key;
    }

    private function decodeXmlNode(#[\SensitiveParameter] DOMElement $node, bool $custom_fields = false): mixed
    {
        if ($node->getAttribute('nil') === 'true') {
            return null;
        }

        $type = $node->getAttribute('type');
        $values = [];

        foreach ($node->childNodes as $child) {
            if (!$child instanceof DOMElement) {
                continue;
            }

            if ($custom_fields) {
                $key = str_replace('-', '_', $child->nodeName);
            } else {
                $key = $this->wireFieldName($child->nodeName);
            }

            $value = $this->decodeXmlNode($child, $custom_fields || $key === 'customFields');

            if ($type === 'array') {
                if ($value !== null) {
                    $values[] = $value;
                }
            } elseif ($type === 'collection') {
                if ($value !== null) {
                    $values[$key][] = $value;
                }
            } else {
                if (array_key_exists($key, $values)) {
                    throw new UnexpectedValueException('Duplicate field in Braintree response XML.');
                }

                $values[$key] = $value;
            }
        }

        if ($values !== [] || $type === 'array' || $type === 'collection') {
            return $values;
        }

        $text = $node->textContent;

        if ($type === 'boolean') {
            return match ($text) {
                'true', '1' => true,
                'false', '0' => false,
                default => throw new UnexpectedValueException('Invalid boolean in Braintree response XML.')
            };
        }

        if ($text === '') {
            return null;
        }

        return $text;
    }

    // Braintree response interpretation and pwngh/decline catalog evidence

    /**
     * @param array<string, mixed> $envelope Decoded Braintree REST XML.
     * @return array<string, mixed>
     */
    private function interpretResponse(
        #[SensitiveParameter] array $envelope,
        string $operation,
        int $http_status,
        ?bool $submit_for_settlement = null
    ): array {
        $api_error = $envelope['apiErrorResponse'] ?? null;
        $is_error = array_key_exists('apiErrorResponse', $envelope);

        if ($is_error && !is_array($api_error)) {
            $api_error = [];
        }

        $record = $envelope['transaction'] ?? null;

        if ($is_error) {
            $record = $api_error['transaction'] ?? null;
        }

        $transaction = is_array($record) ? $record : [];
        $validation = $this->validationEntries($api_error['errors'] ?? []);
        $status = $this->responseString($transaction['status'] ?? null);
        $id = $this->responseString($transaction['id'] ?? null);
        $signals = $this->transactionSignals($transaction);
        $primary = $this->decisionSignal($status, $signals);
        $advice = $signals['merchantAdviceCode'] ?? null;

        // The REST SDK parses structured errors on HTTP 400 and 422.
        $ok_http = $http_status >= 200 && $http_status < 300;
        $refusal = $status !== null && isset(self::REFUSAL_OUTCOMES[$status]);
        $valid_error = $is_error && ($ok_http || in_array($http_status, [400, 422], true));
        $http_error = !$ok_http && !$valid_error;

        if ($http_error) {
            $results_array = $this->httpFailure($http_status);
        } elseif ($valid_error && !$refusal) {
            $message = $validation[0]['Message'] ?? 'Braintree rejected the request.';
            $results_array = $this->failureResult(
                'invalid_request',
                $message,
                $http_status
            );
            $results_array['Error_Code'] = $validation[0]['Code'] ?? null;
        } elseif ($status === null) {
            $results_array = $this->failureResult(
                'protocol_error',
                'Braintree returned no transaction status.',
                $http_status
            );
        } else {
            $outcome = $this->transactionOutcome(
                $operation,
                $transaction,
                $signals,
                $valid_error,
                $submit_for_settlement
            );

            if ($outcome === 'unknown') {
                $primary = null;
            } elseif (in_array($outcome, ['partial_approval', 'conditional_approval'], true)) {
                $primary = $signals['processorResponseCode'];
            }

            $accepted = in_array($outcome, ['approved', 'refunded', 'voided', 'details'], true);

            if ($outcome === 'pending' && $operation === 'ChargeBank' && $status !== 'authorizing') {
                $accepted = true;
            }

            if (($accepted || $outcome === 'pending') && $id === null) {
                $outcome = 'protocol_error';
                $accepted = false;
                $primary = null;
            }

            $message = $this->transactionMessage($outcome, $primary);
            $results_array = $this->failureResult($outcome, $message, $http_status);
            $results_array['Result'] = $accepted;
            $results_array['Error_Message'] = null;

            if (!$accepted && $outcome !== 'pending') {
                $results_array['Error_Message'] = $message;

                if ($refusal) {
                    $results_array['Error_Code'] = $primary['Code'] ?? $status;
                }
            }

            if ($primary !== null) {
                foreach (['Reason', 'Next_Step', 'Card_Status', 'Error_Kind', 'Audience', 'Sources'] as $key) {
                    $results_array[$key] = $primary[$key];
                }
            }

            if ($advice !== null) {
                $results_array['Advice'] = $advice;
            }

            // Only an explicit recurring stop applies to an entire billing arrangement.
            $results_array['Stop_Recurring'] = ($advice['Next_Step'] ?? null) === 'stop_recurring'
                || ($primary['Next_Step'] ?? null) === 'stop_recurring';

            $instrument = $this->responseString($transaction['paymentInstrumentType'] ?? null);
            $is_card = $operation !== 'ChargeBank'
                && ($instrument === null || $this->isCardInstrument($instrument));

            if ($is_card && $refusal && $primary !== null) {
                $results_array['Retire_Card'] = $primary['Card_Status'] === 'retire';
                $results_array['Reverify_Card'] = $primary['Card_Status'] === 'reverify'
                    || $primary['Next_Step'] === 'reverify_card';

                if ($status === 'gateway_rejected') {
                    $rejection = $signals['gatewayRejectionReason']['Code'] ?? null;
                    $results_array['Reverify_Card'] = in_array($rejection, ['avs', 'cvv', 'avs_and_cvv'], true);
                }
            }
        }

        $results_array['Transaction_Ref_Id'] = $id;
        $results_array['Auth_Code'] = $this->responseString($transaction['processorAuthorizationCode'] ?? null);
        $results_array['Status_Code'] = $status;
        $results_array['Ref_Id'] = $this->responseString($transaction['orderId'] ?? null);
        $results_array['Signals'] = array_values($signals);

        foreach ($signals as $signal) {
            if ($signal['Catalog_Version'] !== null) {
                $results_array['Catalog_Version'] = $signal['Catalog_Version'];
                break;
            }
        }

        if ($transaction !== [] || $is_error) {
            $results_array['Payment_Processor_Payload_JSON'] = $this->diagnosticPayload($signals);
        }

        return $results_array;
    }

    /**
     * The package binds one SDK transaction, using camelCase property names.
     * Empty optional XML elements indicate a missing check. Keep actual codes as strings.
     *
     * @param array<string, mixed> $transaction
     * @return array<string, array<string, mixed>> Signals indexed by gateway field.
     */
    private function transactionSignals(#[SensitiveParameter] array $transaction): array
    {
        foreach ($transaction as $field => $value) {
            if ($value === null || $value === '') {
                unset($transaction[$field]);
            }
        }

        if ($transaction === []) {
            return [];
        }

        $inspection = \Decline\inspect([
            'processor' => 'braintree',
            'operation' => 'transaction',
            'response' => [
                'transaction' => $transaction,
            ],
        ]);

        if (isset($inspection['error'])) {
            throw new UnexpectedValueException('The decline catalog could not inspect this Braintree transaction.');
        }

        $signals = [];

        foreach ($inspection['signals'] as $row) {
            $field = $row['field'];
            $entry = $row['result'];
            $range = null;

            if (isset($entry['codeRange'])) {
                $range = $this->catalogFields($entry['codeRange']);
            }

            $signals[$field] = [
                'Field' => $field,
                'Index' => $row['index'] ?? null,
                'Code' => $entry['code'] ?? $this->responseString($transaction[$field] ?? null),
                'Reason' => $entry['reason'] ?? 'unknown',
                'Next_Step' => $entry['baseAction'] ?? null,
                'Card_Status' => $entry['cardStatus'] ?? null,
                'Error_Kind' => $entry['errorKind'] ?? null,
                'Audience' => $entry['audience'] ?? null,
                'Processor_Text' => $entry['processorText'] ?? null,
                'Processor_Decline_Type' => $entry['processorDeclineType'] ?? null,
                'Code_Range' => $range,
                'Rules' => $this->catalogFields($entry['rules'] ?? []),
                'Sources' => $this->catalogFields($entry['sources'] ?? []),
                'Catalog_Version' => $entry['dataVersion'] ?? null,
                'Lookup_Error' => $entry['error'] ?? null,
            ];
        }

        return $signals;
    }

    /**
     * @param array<string, array<string, mixed>> $signals
     * @return array<string, mixed>|null
     */
    private function decisionSignal(?string $status, array $signals): ?array
    {
        $field = match ($status) {
            'processor_declined' => 'processorResponseCode',
            'gateway_rejected' => 'gatewayRejectionReason',
            'settlement_declined' => 'processorSettlementResponseCode',
            default => 'status',
        };

        $candidate = $signals[$field] ?? null;

        if ($status === 'processor_declined' && isset($candidate['Code'])) {
            // A successful 1xxx authorization cannot explain a declined status.
            if (preg_match('/\A1[0-9]{3}\z/D', $candidate['Code']) === 1) {
                $candidate = null;
            }
        }

        if ($status === 'settlement_declined' && ($candidate['Reason'] ?? null) === 'processing_complete') {
            $candidate = null;
        }

        if ($candidate !== null) {
            return $candidate;
        }

        if ($status === 'processor_declined' && isset($signals['processorResponseType'])) {
            $type = $signals['processorResponseType'];

            if (in_array($type['Code'], ['hard_declined', 'soft_declined'], true)) {
                return $type;
            }
        }

        return $signals['status'] ?? null;
    }

    /**
     * @param array<string, mixed> $transaction
     * @param array<string, array<string, mixed>> $signals
     */
    private function transactionOutcome(
        string $operation,
        #[SensitiveParameter] array $transaction,
        array $signals,
        bool $is_error,
        ?bool $submit_for_settlement
    ): string {
        $status = $this->responseString($transaction['status'] ?? null);
        $type = $this->responseString($transaction['type'] ?? null);

        if ($operation === 'GetTransactionById' && !$is_error) {
            return 'details';
        }

        if ($status !== null && isset(self::REFUSAL_OUTCOMES[$status])) {
            return self::REFUSAL_OUTCOMES[$status];
        }

        if ($operation === 'Void') {
            return $status === 'voided' ? 'voided' : 'unknown';
        }

        $instrument = $this->responseString($transaction['paymentInstrumentType'] ?? null);

        if ($instrument !== null) {
            if ($operation === 'ChargeBank' && $instrument !== 'us_bank_account') {
                return 'unknown';
            }

            if ($operation === 'ChargeCard' && !$this->isCardInstrument($instrument)) {
                return 'unknown';
            }
        }

        $in_settlement = in_array($status, [
            'submitted_for_settlement',
            'settlement_pending',
            'settling',
            'settled',
        ], true);
        $processor = $signals['processorResponseCode'] ?? [];
        $processor_type = $signals['processorResponseType']['Code'] ?? null;
        $settlement = $signals['processorSettlementResponseCode']['Reason'] ?? null;

        if (isset($signals['gatewayRejectionReason']) || ($status === 'settled' && $settlement === 'payment_pending')) {
            return 'unknown';
        }

        if ($settlement !== null && !in_array($settlement, ['processing_complete', 'payment_pending'], true)) {
            return 'unknown';
        }

        $type_is_declined = in_array($processor_type, ['soft_declined', 'hard_declined'], true);

        if (isset($processor['Processor_Decline_Type']) || $type_is_declined) {
            return 'unknown';
        }

        $processor_reason = $processor['Reason'] ?? null;

        if (in_array($processor_reason, ['partial_approval', 'conditional_approval'], true)) {
            return $processor_reason;
        }

        if ($operation === 'Refund') {
            return $in_settlement && $type === 'credit' ? 'refunded' : 'unknown';
        }

        if ($type !== null && $type !== 'sale') {
            return 'unknown';
        }

        if ($operation === 'CaptureCharge') {
            return $in_settlement ? 'approved' : 'unknown';
        }

        if ($status === 'authorizing') {
            return 'pending';
        }

        if ($operation === 'ChargeBank') {
            if ($status === 'settled') {
                return 'approved';
            }

            return $in_settlement ? 'pending' : 'unknown';
        }

        if ($status === 'authorized' && $submit_for_settlement !== true) {
            return 'approved';
        }

        if ($in_settlement && $submit_for_settlement !== false) {
            return 'approved';
        }

        return 'unknown';
    }

    // Card instruments named by the Braintree SDK, including card-backed wallets.
    private function isCardInstrument(string $instrument): bool
    {
        return in_array($instrument, [
            'credit_card',
            'apple_pay_card',
            'android_pay_card',
            'samsung_pay_card',
            'visa_checkout_card',
            'meta_checkout_card',
        ], true);
    }

    /** @param array<string, mixed>|null $primary */
    private function transactionMessage(string $outcome, ?array $primary): string
    {
        $message = match ($outcome) {
            'approved' => 'Braintree accepted the transaction operation.',
            'pending' => 'Payment processing is pending. Reconcile the original transaction.',
            'voided' => 'Braintree voided the transaction.',
            'refunded' => 'Braintree accepted the refund.',
            'details' => 'Braintree returned the transaction details.',
            'partial_approval' =>
                'The processor granted only a partial approval. Reconcile the amount before fulfillment.',
            'conditional_approval' =>
                'The processor requires additional checks. Review the response before fulfillment.',
            'protocol_error' => 'Braintree returned no transaction ID for the operation.',
            'unknown' => 'Reconcile the transaction. The gateway did not confirm the requested operation.',
            default => null,
        };

        if ($message !== null) {
            return $message;
        }

        return $primary['Processor_Text'] ?? 'The gateway did not complete the transaction.';
    }

    /** @return array<string, mixed> */
    private function httpFailure(int $http_status): array
    {
        $outcome = match ($http_status) {
            401, 403 => 'merchant_error',
            404 => 'not_found',
            default => 'http_error',
        };

        $message = match ($http_status) {
            401 => 'Braintree rejected the merchant credentials.',
            403 => 'Braintree denied this operation for the configured merchant credentials.',
            404 => 'Braintree could not find this resource for the configured merchant.',
            default => "Braintree returned HTTP $http_status. Reconcile the original transaction.",
        };

        $result = $this->failureResult($outcome, $message, $http_status);
        $result['Error_Code'] = (string) $http_status;

        return $result;
    }

    /**
     * @param array<array-key, mixed> $fields
     * @return array<array-key, mixed>
     */
    private function catalogFields(array $fields): array
    {
        $formatted = [];

        foreach ($fields as $key => $value) {
            if (is_string($key)) {
                $words = preg_replace('/(?<=[a-z0-9])(?=[A-Z])/', ' ', str_replace('_', ' ', $key));
                $key = str_replace(' ', '_', ucwords((string) $words));
            }

            $formatted[$key] = is_array($value) ? $this->catalogFields($value) : $value;
        }

        return $formatted;
    }

    private function responseString(#[SensitiveParameter] mixed $value): ?string
    {
        if (is_int($value) || (is_string($value) && $value !== '')) {
            return (string) $value;
        }

        return null;
    }

    /** @return list<array{Code: string, Message: ?string, Attribute: ?string}> */
    private function validationEntries(#[SensitiveParameter] mixed $node): array
    {
        if (!is_array($node)) {
            return [];
        }

        $code = $this->responseString($node['code'] ?? null);

        if ($code !== null && preg_match('/\A[0-9]{5,6}\z/D', $code) === 1) {
            // Free-form validation messages and echoed parameters can contain payment details.
            $attribute = $this->responseString($node['attribute'] ?? null);
            $safe_attributes = [
                'amount', 'orderId', 'merchantAccountId', 'type', 'options',
                'paymentMethodNonce', 'paymentMethodToken', 'creditCard', 'usBankAccount',
                'customerId', 'transactionId', 'number', 'cvv', 'expirationDate',
            ];

            if (!in_array($attribute, $safe_attributes, true)) {
                $attribute = null;
            }

            return [[
                'Code' => $code,
                'Message' => "Braintree rejected the request (validation code $code).",
                'Attribute' => $attribute,
            ]];
        }

        $entries = [];

        foreach ($node as $child) {
            if (is_array($child)) {
                array_push($entries, ...$this->validationEntries($child));
            }
        }

        return $entries;
    }

    /** @param array<string, array<string, mixed>> $signals */
    private function diagnosticPayload(array $signals): string
    {
        $codes = [];

        foreach ($signals as $field => $signal) {
            if ($signal['Sources'] !== []) {
                $codes[$field] = $signal['Code'];
            }
        }

        return json_encode((object) $codes, JSON_THROW_ON_ERROR | JSON_UNESCAPED_SLASHES);
    }

    /** @return array<string, mixed> */
    private function failureResult(string $outcome, string $message, ?int $http_status = null): array
    {
        return [
            'Result' => false,
            'Result_Message' => $message,
            'Transaction_Ref_Id' => null,
            'Ref_Id' => null,
            'Auth_Code' => null,
            'Error_Code' => null,
            'Error_Message' => $message,
            'Status_Code' => null,
            'HTTP_Status' => $http_status,
            'Payment_Processor_Payload_JSON' => null,
            'Outcome' => $outcome,
            'Reason' => null,
            'Next_Step' => null,
            'Card_Status' => null,
            'Retire_Card' => false,
            'Reverify_Card' => false,
            'Stop_Recurring' => false,
            'Advice' => null,
            'Error_Kind' => null,
            'Audience' => null,
            'Sources' => [],
            'Signals' => [],
            'Catalog_Version' => null,
            'Can_Retry_After_Reconciliation' => false,
        ];
    }
}

/* End of file Braintree_lib.php */
/* Location: ./application/libraries/Braintree_lib.php */
