<?php

/*
 * @filename:    application/libraries/Authorize_net_lib.php
 * @description: CodeIgniter library for the Authorize.net JSON API.
 *
 * Sends card and bank transactions and interprets gateway responses with
 * the locally installed pwngh/decline catalog. Requires PHP 8.2 or later.
 */

// ------------------------------------------------------------------------
// Authorize.net JSON endpoints
//
// Sandbox       https://apitest.authorize.net/xml/v1/request.api
// Production    https://api.authorize.net/xml/v1/request.api
// Reference     https://developer.authorize.net/api/reference/index.html
// ------------------------------------------------------------------------

// ------------------------------------------------------------------------
// Sandbox test cards                         Use a future expiration date.
//
// Visa              4111111111111111
// Mastercard        5424000000000015
// American Express  370000000000002
// ------------------------------------------------------------------------

// ------------------------------------------------------------------------
// Sandbox verification triggers
//
// AVS ZIP    Result                       Card code   CVV result
// 46201      A   Street matches           900         M   Match
// 46205      N   Neither field matches    901         N   Mismatch
// 46217      Z   ZIP matches              902         S   Code missing
// 46207      R   Service unavailable      903         U   Issuer unavailable
// 46209      U   Address unavailable      904         P   Unprocessed
//
// Full matrices    https://developer.authorize.net/hello_world/testing_guide.html
// ------------------------------------------------------------------------

declare(strict_types=1);

if ( PHP_SAPI !== 'cli' && PHP_SAPI !== 'phpdbg' )
{
    defined('BASEPATH') OR exit('No direct script access allowed');
}

class Authorize_net_lib
{
    /** @var WeakReference<object>|null */
    private ?WeakReference $ci = NULL;
    private ?SensitiveParameterValue $account_id = NULL;
    private ?SensitiveParameterValue $secret_key = NULL;
    private bool $sandbox = TRUE;
    private string $api_url = self::SANDBOX_URL;
    private ?Closure $transport = NULL;

    private float $timeout_seconds = 30.0;
    private float $connect_timeout_seconds = 10.0;
    private ?string $configuration_error = NULL;
    private ?string $credential_error = NULL;

    private const SANDBOX_URL    = 'https://apitest.authorize.net/xml/v1/request.api';
    private const PRODUCTION_URL = 'https://api.authorize.net/xml/v1/request.api';

    // --------------------------------------------------------------------
    // $config
    //     [Account_Id]              API login ID. Also accepts api_login_id.
    //     [Secret_Key]              Transaction key. Also accepts transaction_key.
    //     [Sandbox]                 Defaults to TRUE. Also accepts sandbox.
    //     [timeout_seconds]         Request timeout, in seconds.
    //     [connect_timeout_seconds] Connection timeout for cURL, in seconds.
    //     [transport]               Optional callable receiving the URL and JSON body.
    //
    // CodeIgniter constructs the object before a caller can receive a result.
    // An invalid configuration is reported by the next operation.
    // --------------------------------------------------------------------
    public function __construct(
        #[SensitiveParameter] mixed $config = array(),
        #[SensitiveParameter] mixed $transport = NULL
    )
    {
        if ( function_exists('get_instance') )
        {
            $instance = get_instance();

            if ( is_object($instance) )
            {
                $this->ci = WeakReference::create($instance);
            }
        }

        try
        {
            if ( !is_array($config) )
            {
                throw new InvalidArgumentException('Supply the library configuration as an array.');
            }

            $sandbox = self::configValue($config, 'sandbox', 'Sandbox', TRUE);
            $this->selectEnvironment($sandbox);

            $this->timeout_seconds = self::timeoutSeconds($config, 'timeout_seconds', 30.0);
            $this->connect_timeout_seconds = self::timeoutSeconds($config, 'connect_timeout_seconds', 10.0);

            if ( $transport === NULL )
            {
                $transport = $config['transport'] ?? NULL;
            }

            if ( $transport !== NULL )
            {
                if ( !is_callable($transport) )
                {
                    throw new InvalidArgumentException('The configured transport must be callable.');
                }

                $this->transport = Closure::fromCallable($transport);
            }

            $login = self::configValue($config, 'api_login_id', 'Account_Id');
            $key   = self::configValue($config, 'transaction_key', 'Secret_Key');

            if ( $login !== NULL || $key !== NULL )
            {
                $this->SetCredentials($login, $key);
            }
        }
        catch ( InvalidArgumentException $exception )
        {
            $this->configuration_error = $exception->getMessage();
        }
        catch ( Throwable )
        {
            $this->configuration_error = 'Could not initialize the configured payment transport.';
        }
    }


    // --------------------------------------------------------------------
    // SetCredentials
    //
    //     $api_login_id       Merchant API login ID.
    //     $transaction_key    Merchant transaction key.
    //
    // Accepts a configuration array or named Account_Id / Secret_Key values.
    // Returns Result and Result_Message. Invalid replacements clear both keys.
    // --------------------------------------------------------------------
    /** @return array{Result: bool, Result_Message: string} */
    public function SetCredentials(
        #[SensitiveParameter] mixed $api_login_id = NULL,
        #[SensitiveParameter] mixed $transaction_key = NULL,
        mixed $sandbox = NULL,
        #[SensitiveParameter] mixed ...$legacy
    ): array
    {
        $this->account_id = NULL;
        $this->secret_key = NULL;

        try
        {
            if ( $this->configuration_error !== NULL )
            {
                throw new InvalidArgumentException($this->configuration_error);
            }

            if ( is_array($api_login_id) )
            {
                if ( $transaction_key !== NULL || $sandbox !== NULL || $legacy !== array() )
                {
                    throw new InvalidArgumentException('Supply one credential array or individual credential arguments.');
                }

                $legacy       = $api_login_id;
                $api_login_id = NULL;
            }

            $supported = array('api_login_id', 'Account_Id', 'transaction_key', 'Secret_Key', 'sandbox', 'Sandbox');

            if ( array_diff(array_keys($legacy), $supported) )
            {
                throw new InvalidArgumentException('Unknown credential setting.');
            }

            $arguments = array(
                'api_login_id'     => $api_login_id,
                'transaction_key'   => $transaction_key,
                'sandbox'           => $sandbox,
            );

            foreach ( $arguments as $name => $value )
            {
                if ( $value !== NULL )
                {
                    $legacy[$name] = $value;
                }
            }

            $login = self::configValue($legacy, 'api_login_id', 'Account_Id');
            $key   = self::configValue($legacy, 'transaction_key', 'Secret_Key');

            if ( !is_string($login) || trim($login) === '' || !is_string($key) || trim($key) === '' )
            {
                throw new InvalidArgumentException('Supply a non-empty API login ID and transaction key.');
            }

            $sandbox = self::configValue($legacy, 'sandbox', 'Sandbox', $this->sandbox);
            $this->selectEnvironment($sandbox);

            $this->account_id       = new SensitiveParameterValue($login);
            $this->secret_key       = new SensitiveParameterValue($key);
            $this->credential_error = NULL;

            return array(
                'Result'         => TRUE,
                'Result_Message' => 'Merchant credentials updated.',
            );
        }
        catch ( InvalidArgumentException $exception )
        {
            $this->credential_error = $exception->getMessage();

            return array(
                'Result'         => FALSE,
                'Result_Message' => $this->credential_error,
            );
        }
    }


    // --------------------------------------------------------------------
    // ChargeCard
    // Authorize a card, or authorize and capture the payment.
    //
    // $args_array
    //     [Amount]               Required. Decimal in major currency units.
    //     [Card_Number]          Required. Also accepts CC_Number.
    //     [Expiration_Date]      YYYY-MM, or use CC_Exp_Month and CC_Exp_Year.
    //     [Card_Code]            Optional. Also accepts CC_Cvv.
    //     [Auth_Only]            Optional. TRUE requests authorization only.
    //     [Bill_To]              Optional billing array. AVS_Address and AVS_Zip are also accepted.
    //     [Currency_Code]        Optional three-letter currency code.
    //     [Ref_Id]               Optional merchant correlation ID.
    //
    // $results_array
    //     Result indicates approval. Outcome distinguishes holds, declines, and errors.
    // --------------------------------------------------------------------
    /** @return array<string, mixed> */
    public function ChargeCard(#[SensitiveParameter] mixed $args_array = NULL): array
    {
        return $this->execute(__FUNCTION__, $args_array);
    }


    // --------------------------------------------------------------------
    // ChargeBank
    // Submit an ACH debit.
    //
    // $args_array
    //     [Amount]               Required. Decimal in major currency units.
    //     [Account_Type]         checking, savings, or businessChecking.
    //     [Routing_Number]       Nine digits. Preserve leading zeroes.
    //     [Account_Number]       Bank account number as a string.
    //     [Name_On_Account]      Account holder name.
    //     [ECheck_Type]          WEB, PPD, CCD, TEL, ARC, or BOC.
    //     [Check_Number]         Required for ARC and BOC.
    //     [Bank_Name]            Optional bank name.
    //     [Bill_To]              Optional billing address.
    //     [Ref_Id]               Optional merchant correlation ID.
    //
    // $results_array
    //     Result indicates approval. Outcome distinguishes holds, declines, and errors.
    // --------------------------------------------------------------------
    /** @return array<string, mixed> */
    public function ChargeBank(#[SensitiveParameter] mixed $args_array = NULL): array
    {
        return $this->execute(__FUNCTION__, $args_array);
    }


    // --------------------------------------------------------------------
    // CaptureCharge
    // Capture an existing card authorization.
    //
    // $args_array
    //     [Transaction_Ref_Id]   Required. Original gateway transaction ID.
    //     [Amount]               Optional. Omit for a full capture.
    //     [Ref_Id]               Optional merchant correlation ID.
    //
    // $results_array
    //     Result indicates approval. Outcome distinguishes holds, declines, and errors.
    // --------------------------------------------------------------------
    /** @return array<string, mixed> */
    public function CaptureCharge(#[SensitiveParameter] mixed $args_array = NULL): array
    {
        return $this->execute(__FUNCTION__, $args_array);
    }


    // --------------------------------------------------------------------
    // Void
    // Void an eligible unsettled transaction.
    //
    // $args_array
    //     [Transaction_Ref_Id]   Required. Original gateway transaction ID.
    //     [Ref_Id]               Optional merchant correlation ID.
    //
    // $results_array
    //     Result indicates approval. Outcome distinguishes holds, declines, and errors.
    // --------------------------------------------------------------------
    /** @return array<string, mixed> */
    public function Void(#[SensitiveParameter] mixed $args_array = NULL): array
    {
        return $this->execute(__FUNCTION__, $args_array);
    }


    // --------------------------------------------------------------------
    // Refund
    // Issue a linked refund to the original payment method.
    //
    // $args_array
    //     [Transaction_Ref_Id]   Required. Original gateway transaction ID.
    //     [Amount]               Required. Amount to refund in major currency units.
    //     [Last_Four]            Original card last four. For ACH use the bank fields from ChargeBank and PPD or CCD.
    //     [Ref_Id]               Optional merchant correlation ID.
    //
    // $results_array
    //     Result indicates approval. Outcome distinguishes holds, declines, and errors.
    // --------------------------------------------------------------------
    /** @return array<string, mixed> */
    public function Refund(#[SensitiveParameter] mixed $args_array = NULL): array
    {
        return $this->execute(__FUNCTION__, $args_array);
    }


    // --------------------------------------------------------------------
    // GetTransactionById
    // Retrieve the current gateway transaction record.
    //
    // $args_array
    //     [Transaction_Ref_Id]   Required. Original gateway transaction ID.
    //     [Ref_Id]               Optional merchant correlation ID.
    //
    // $results_array
    //     Result indicates lookup success. Status_Code is the stored transaction status.
    // --------------------------------------------------------------------
    /** @return array<string, mixed> */
    public function GetTransactionById(#[SensitiveParameter] mixed $args_array = NULL): array
    {
        return $this->execute(__FUNCTION__, $args_array);
    }

    /** Diagnostic output excludes the application instance, transport, and credential values. */
    public function __debugInfo(): array
    {
        return array(
            'Sandbox'         => $this->sandbox,
            'API_URL'         => $this->api_url,
            'Credentials_Set' => $this->account_id !== NULL && $this->secret_key !== NULL,
        );
    }

    // --------------------------------------------------------------------
    // Private Helpers
    // --------------------------------------------------------------------

    /** @param array<array-key, mixed> $settings */
    private static function configValue(
        #[SensitiveParameter] array $settings,
        string $gateway_name,
        string $legacy_name,
        mixed $default = NULL
    ): mixed
    {
        $has_gateway_name = array_key_exists($gateway_name, $settings);
        $has_legacy_name  = array_key_exists($legacy_name, $settings);

        if ( $has_gateway_name && $has_legacy_name && $settings[$gateway_name] !== $settings[$legacy_name] )
        {
            throw new InvalidArgumentException("Conflicting values for $gateway_name and $legacy_name.");
        }

        if ( $has_gateway_name )
        {
            return $settings[$gateway_name];
        }

        if ( $has_legacy_name )
        {
            return $settings[$legacy_name];
        }

        return $default;
    }

    private function selectEnvironment(mixed $sandbox): void
    {
        if ( is_string($sandbox) )
        {
            $sandbox = strtolower(trim($sandbox));
        }

        $this->sandbox = match ( $sandbox )
        {
            TRUE, 1, '1', 'true', 'yes', 'on'   => TRUE,
            FALSE, 0, '0', 'false', 'no', 'off' => FALSE,
            default => throw new InvalidArgumentException('Sandbox must be a boolean or a recognized true/false value.'),
        };

        $this->api_url = self::SANDBOX_URL;

        if ( !$this->sandbox )
        {
            $this->api_url = self::PRODUCTION_URL;
        }
    }

    /** @param array<array-key, mixed> $config */
    private static function timeoutSeconds(#[SensitiveParameter] array $config, string $key, float $default): float
    {
        $value = $config[$key] ?? $default;

        if ( !is_numeric($value) )
        {
            throw new InvalidArgumentException("$key must be a positive number of seconds.");
        }

        $seconds = (float) $value;

        if ( !is_finite($seconds) || $seconds <= 0 || $seconds * 1000 >= PHP_INT_MAX )
        {
            throw new InvalidArgumentException("$key must be a finite, positive HTTP timeout.");
        }

        return $seconds;
    }

    private function loadCatalog(): bool
    {
        if ( function_exists('Decline\\inspect') )
        {
            return TRUE;
        }

        $candidates = array();
        $ci = $this->ci?->get();

        if ( isset($ci->config) && is_object($ci->config) && is_callable(array($ci->config, 'item')) )
        {
            $configured = $ci->config->item('composer_autoload');

            if ( is_string($configured) )
            {
                $candidates[] = $configured;
            }
        }

        foreach ( array('APPPATH', 'FCPATH') as $constant_name )
        {
            if ( defined($constant_name) && is_string(constant($constant_name)) )
            {
                $candidates[] = rtrim(constant($constant_name), '/\\') . '/vendor/autoload.php';
            }
        }

        $directory = __DIR__;

        for ( $level = 0; $level <= 5; $level++ )
        {
            $candidates[] = $directory . '/vendor/autoload.php';
            $parent = dirname($directory);

            if ( $parent === $directory )
            {
                break;
            }

            $directory = $parent;
        }

        foreach ( array_unique($candidates) as $candidate )
        {
            $file = realpath($candidate);

            if ( $file !== FALSE && is_file($file) && is_readable($file) )
            {
                require_once $file;

                if ( function_exists('Decline\\inspect') )
                {
                    return TRUE;
                }
            }
        }

        return FALSE;
    }

    /** @return array<string, mixed> */
    private function execute(string $operation, #[SensitiveParameter] mixed $args_array): array
    {
        $configuration_error = $this->configuration_error ?? $this->credential_error;

        if ( $configuration_error !== NULL )
        {
            return $this->failureResult('merchant_error', $configuration_error);
        }

        if ( $this->account_id === NULL || $this->secret_key === NULL )
        {
            return $this->failureResult('merchant_error', 'Set merchant credentials before submitting a request.');
        }

        if ( !is_array($args_array) )
        {
            return $this->failureResult('invalid_request', 'Supply transaction arguments as an array.');
        }

        try
        {
            list($root, $fields, $ref_id, $bank_payment) = $this->buildRequest($operation, $args_array);

            $payload = array(
                'merchantAuthentication' => array(
                    'name'           => $this->account_id->getValue(),
                    'transactionKey' => $this->secret_key->getValue(),
                ),
            );

            if ( $ref_id !== NULL )
            {
                $payload['refId'] = $ref_id;
            }

            // Keep authentication and refId ahead of the operation fields for the JSON-to-XML gateway.
            $payload += $fields;
            $json = json_encode(array($root => $payload), JSON_THROW_ON_ERROR);
        }
        catch ( InvalidArgumentException $exception )
        {
            return $this->failureResult('invalid_request', $exception->getMessage());
        }
        catch ( JsonException )
        {
            return $this->failureResult('invalid_request', 'Request values must contain valid UTF-8.');
        }

        // Resolve the catalog before the one permitted submission.
        try
        {
            if ( !$this->loadCatalog() )
            {
                return $this->failureResult('merchant_error', 'Install pwngh/decline and load its Composer autoloader.');
            }
        }
        catch ( Throwable )
        {
            return $this->failureResult('merchant_error', 'The pwngh/decline Composer installation could not be loaded.');
        }

        try
        {
            $response = $this->post($json);
        }
        catch ( UnexpectedValueException )
        {
            return $this->failureResult('protocol_error', 'The transport must return an HTTP status and a response body.');
        }
        catch ( Throwable )
        {
            // A transport exception may include the submitted payment data. Return a fixed message.
            return $this->failureResult(
                'transport_error',
                'Could not complete the gateway exchange. Reconcile the transaction before resubmitting.'
            );
        }

        $http_status = $response['status'];
        $body        = $response['body'];

        if ( str_starts_with($body, "\xEF\xBB\xBF") )
        {
            $body = substr($body, 3);
        }

        $decoded = NULL;
        $lookup = $root === 'getTransactionDetailsRequest';

        try
        {
            $decoded = json_decode($body, TRUE, 512, JSON_THROW_ON_ERROR | JSON_BIGINT_AS_STRING);

            if ( !is_array($decoded) || array_is_list($decoded) )
            {
                throw new UnexpectedValueException('Expected a JSON response object from Authorize.net.');
            }

            return $this->interpretResponse($decoded, $body, $lookup, $bank_payment, $http_status);
        }
        catch ( JsonException )
        {
            $message = 'Authorize.net returned malformed JSON.';
        }
        catch ( UnexpectedValueException $exception )
        {
            $message = $exception->getMessage();
        }
        catch ( Throwable )
        {
            // The request has already been sent if a local catalog read fails here.
            $message = 'Could not interpret the gateway response. Reconcile the original transaction.';
        }

        $failure = 'protocol_error';

        if ( $http_status < 200 || $http_status >= 300 )
        {
            $failure = 'http_error';
            $message = "Authorize.net returned HTTP $http_status.";
        }

        $results_array = $this->failureResult($failure, $message, $http_status);

        // Keep recognizable gateway JSON available for reconciliation, even if a nested field is malformed.
        if ( is_array($decoded) )
        {
            try
            {
                $envelope = $this->unwrapResponse($decoded, $lookup);
                $result_code = $envelope['messages']['resultCode'] ?? NULL;

                if ( is_string($result_code) && $result_code !== '' )
                {
                    $results_array['Status_Code'] = $result_code;
                    $results_array['Payment_Processor_Payload_JSON'] = NULL;
                }
            }
            catch ( UnexpectedValueException )
            {
                // An ambiguous wrapper cannot identify an Authorize.net response.
            }
        }

        return $results_array;
    }

    // --------------------------------------------------------------------
    // HTTP transport
    // --------------------------------------------------------------------

    /** @return array{status: int, body: string} */
    private function post(#[SensitiveParameter] string $json): array
    {
        if ( $this->transport !== NULL )
        {
            try
            {
                $response = ($this->transport)($this->api_url, $json);
            }
            catch ( Throwable )
            {
                throw new RuntimeException('The injected transport failed.');
            }

            if ( !is_array($response) || !is_string($response['body'] ?? NULL) || !is_int($response['status'] ?? NULL) )
            {
                throw new UnexpectedValueException();
            }

            if ( $response['status'] < 100 || $response['status'] > 599 )
            {
                throw new UnexpectedValueException();
            }

            return $response;
        }

        // Pick a transport before submitting. A network failure must never replay the write.
        if ( function_exists('curl_init') )
        {
            return $this->postWithCurl($json);
        }

        return $this->postWithStream($json);
    }

    /** @return array{status: int, body: string} */
    private function postWithCurl(#[SensitiveParameter] string $json): array
    {
        $handle = curl_init($this->api_url);

        if ( $handle === FALSE )
        {
            throw new RuntimeException('Could not initialize cURL.');
        }

        $connect_timeout = min($this->connect_timeout_seconds, $this->timeout_seconds);
        $options = array(
            CURLOPT_POST              => TRUE,
            CURLOPT_POSTFIELDS        => $json,
            CURLOPT_HTTPHEADER        => array('Content-Type: application/json', 'Accept: application/json'),
            CURLOPT_RETURNTRANSFER    => TRUE,
            CURLOPT_FOLLOWLOCATION    => FALSE,
            CURLOPT_SSL_VERIFYPEER    => TRUE,
            CURLOPT_SSL_VERIFYHOST    => 2,
            CURLOPT_SSLVERSION        => CURL_SSLVERSION_TLSv1_2,
            CURLOPT_NOSIGNAL          => TRUE,
            CURLOPT_CONNECTTIMEOUT_MS => (int) ceil($connect_timeout * 1000),
            CURLOPT_TIMEOUT_MS        => (int) ceil($this->timeout_seconds * 1000),
        );

        if ( !curl_setopt_array($handle, $options) )
        {
            throw new RuntimeException('Could not configure cURL.');
        }

        $body = curl_exec($handle);
        $status = curl_getinfo($handle, CURLINFO_RESPONSE_CODE);

        if ( !is_string($body) || $status < 100 || $status > 599 )
        {
            throw new RuntimeException('The HTTPS exchange failed.');
        }

        return array(
            'status' => $status,
            'body'   => $body,
        );
    }

    /** @return array{status: int, body: string} */
    private function postWithStream(#[SensitiveParameter] string $json): array
    {
        $context = stream_context_create(array(
            'http' => array(
                'method'          => 'POST',
                'header'          => "Content-Type: application/json\r\nAccept: application/json\r\nConnection: close\r\n",
                'content'         => $json,
                'timeout'         => $this->timeout_seconds,
                'ignore_errors'   => TRUE,
                'follow_location' => 0,
            ),
            'ssl' => array(
                'verify_peer'      => TRUE,
                'verify_peer_name' => TRUE,
                'crypto_method'    => STREAM_CRYPTO_METHOD_TLSv1_2_CLIENT | STREAM_CRYPTO_METHOD_TLSv1_3_CLIENT,
            ),
        ));

        $stream = @fopen($this->api_url, 'rb', FALSE, $context);

        if ( $stream === FALSE )
        {
            throw new RuntimeException('Could not open the HTTPS connection.');
        }

        try
        {
            $body = @stream_get_contents($stream);
            $metadata = stream_get_meta_data($stream);
        }
        finally
        {
            fclose($stream);
        }

        if ( $body === FALSE || $metadata['timed_out'] )
        {
            throw new RuntimeException('The HTTPS response was incomplete.');
        }

        $status = NULL;

        foreach ( $metadata['wrapper_data'] ?? array() as $header )
        {
            if ( preg_match('~^HTTP/\S+ ([1-5][0-9]{2})\b~', $header, $match) === 1 )
            {
                $status = (int) $match[1];
            }
        }

        if ( $status === NULL )
        {
            throw new RuntimeException('The gateway returned no HTTP status.');
        }

        return array(
            'status' => $status,
            'body'   => $body,
        );
    }

    /**
     * Build the ordered gateway fields, keeping credentials separate until submission.
     *
     * @param array<array-key, mixed> $args_array
     * @return array{string, array<string, mixed>, ?string, bool}
     */
    private function buildRequest(string $operation, #[SensitiveParameter] array $args_array): array
    {
        $fields = self::inputFields($args_array);
        $ref_id = self::takeString($fields, 'refid');
        self::validateText('refId', $ref_id, 20);

        $root = 'createTransactionRequest';
        $transaction = array();
        $bank_payment = FALSE;

        switch ( $operation )
        {
            case 'ChargeCard':
                $transaction['transactionType'] = self::cardTransactionType($fields);
                $transaction += self::takeAmount($fields);
                $transaction['payment'] = self::takeCard($fields);
                $bill_to = self::takeBillingAddress($fields);

                if ( $bill_to !== NULL )
                {
                    $transaction['billTo'] = $bill_to;
                }

                break;

            case 'ChargeBank':
                if ( array_key_exists('transactiontype', $fields) )
                {
                    $type = self::requiredString($fields, 'transactiontype');

                    if ( $type !== 'authCaptureTransaction' )
                    {
                        throw new InvalidArgumentException('ChargeBank requires authCaptureTransaction.');
                    }
                }

                $bank_payment = TRUE;
                $transaction['transactionType'] = 'authCaptureTransaction';
                $transaction += self::takeAmount($fields);
                $transaction['payment'] = self::takeBankAccount($fields);
                $bill_to = self::takeBillingAddress($fields);

                if ( $bill_to !== NULL )
                {
                    $transaction['billTo'] = $bill_to;
                }

                break;

            case 'CaptureCharge':
                $transaction['transactionType'] = 'priorAuthCaptureTransaction';

                if ( array_key_exists('amount', $fields) )
                {
                    $transaction += self::takeAmount($fields);
                }

                $transaction['refTransId'] = self::takeTransactionId($fields);
                break;

            case 'Void':
                $transaction['transactionType'] = 'voidTransaction';
                $transaction['refTransId'] = self::takeTransactionId($fields);
                break;

            case 'Refund':
                $transaction['transactionType'] = 'refundTransaction';
                $transaction += self::takeAmount($fields);

                if ( array_key_exists('accountnumber', $fields) )
                {
                    $bank_payment = TRUE;
                    $transaction['payment'] = self::takeBankAccount($fields, TRUE);
                }
                else
                {
                    $transaction['payment'] = self::takeRefundCard($fields);
                }

                $transaction['refTransId'] = self::takeTransactionId($fields);
                break;

            case 'GetTransactionById':
                $root = 'getTransactionDetailsRequest';
                $transaction['transId'] = self::takeTransactionId($fields);
                break;

            default:
                throw new LogicException('Unsupported transaction operation.');
        }

        if ( $fields !== array() )
        {
            $unexpected = array_key_first($fields);
            throw new InvalidArgumentException("Unexpected argument for $operation: $unexpected.");
        }

        $request = $transaction;

        if ( $root === 'createTransactionRequest' )
        {
            $request = array('transactionRequest' => $transaction);
        }

        return array($root, $request, $ref_id, $bank_payment);
    }

    /** @param array<string, mixed> $fields */
    private static function cardTransactionType(#[SensitiveParameter] array &$fields): string
    {
        $mode_keys = array('authonly', 'capture', 'transactiontype');
        $selected = array_intersect($mode_keys, array_keys($fields));

        if ( count($selected) > 1 )
        {
            throw new InvalidArgumentException('Choose one of Capture, Auth_Only, or Transaction_Type.');
        }

        if ( array_key_exists('transactiontype', $fields) )
        {
            $type = self::requiredString($fields, 'transactiontype');

            if ( !in_array($type, array('authCaptureTransaction', 'authOnlyTransaction'), TRUE) )
            {
                throw new InvalidArgumentException('ChargeCard requires authCaptureTransaction or authOnlyTransaction.');
            }

            return $type;
        }

        foreach ( array('authonly', 'capture') as $key )
        {
            if ( array_key_exists($key, $fields) )
            {
                $flag = $fields[$key];
                unset($fields[$key]);

                if ( !is_bool($flag) )
                {
                    throw new InvalidArgumentException('Auth_Only and Capture must be booleans.');
                }

                if ( ($key === 'authonly' && $flag) || ($key === 'capture' && !$flag) )
                {
                    return 'authOnlyTransaction';
                }
            }
        }

        return 'authCaptureTransaction';
    }

    /**
     * @param array<string, mixed> $fields
     * @return array{amount: string, currencyCode?: string}
     */
    private static function takeAmount(#[SensitiveParameter] array &$fields): array
    {
        $amount = $fields['amount'] ?? NULL;
        unset($fields['amount']);

        if ( is_float($amount) && is_finite($amount) )
        {
            $decimal = sprintf('%.2F', $amount);

            if ( (float) $decimal !== $amount )
            {
                throw new InvalidArgumentException('Use a monetary amount with at most two decimal places.');
            }

            $amount = $decimal;
        }

        if ( !is_string($amount) && !is_int($amount) )
        {
            throw new InvalidArgumentException('Supply Amount in major currency units, for example "12.50".');
        }

        if ( !preg_match('/\A(0|[1-9][0-9]{0,12})(?:\.([0-9]{1,2}))?\z/', (string) $amount, $parts) )
        {
            throw new InvalidArgumentException('Use a decimal amount with at most 13 whole digits and 2 fractional digits.');
        }

        $fraction = str_pad($parts[2] ?? '', 2, '0');
        $decimal = $parts[1] . '.' . $fraction;

        if ( $decimal === '0.00' )
        {
            throw new InvalidArgumentException('The amount must be positive.');
        }

        $amount_fields = array('amount' => $decimal);
        $currency = self::takeString($fields, 'currencycode');

        if ( $currency !== NULL )
        {
            if ( !preg_match('/\A[A-Z]{3}\z/', $currency) )
            {
                throw new InvalidArgumentException('Use a three-letter uppercase currency code.');
            }

            $amount_fields['currencyCode'] = $currency;
        }

        return $amount_fields;
    }

    /** @param array<string, mixed> $fields */
    private static function takeTransactionId(#[SensitiveParameter] array &$fields): string
    {
        $id = $fields['transactionrefid'] ?? NULL;
        unset($fields['transactionrefid']);

        if ( !is_string($id) && !is_int($id) )
        {
            throw new InvalidArgumentException('Transaction_Ref_Id must be the original gateway transaction ID.');
        }

        if ( !preg_match('/\A[0-9]+\z/', (string) $id) )
        {
            throw new InvalidArgumentException('The original transaction ID must be a numeric string.');
        }

        return (string) $id;
    }

    /**
     * @param array<string, mixed> $fields
     * @return array{creditCard: array<string, string>}
     */
    private static function takeCard(#[SensitiveParameter] array &$fields): array
    {
        $card_number = self::requiredString($fields, 'cardnumber');
        $card_code = self::takeString($fields, 'cardcode');

        if ( !preg_match('/\A[0-9]{13,16}\z/', $card_number) )
        {
            throw new InvalidArgumentException('The card number must contain 13 to 16 digits.');
        }

        $card = array(
            'cardNumber'     => $card_number,
            'expirationDate' => self::takeExpirationDate($fields),
        );

        if ( $card_code !== NULL )
        {
            if ( !preg_match('/\A[0-9]{3,4}\z/', $card_code) )
            {
                throw new InvalidArgumentException('The card code must contain 3 or 4 digits.');
            }

            $card['cardCode'] = $card_code;
        }

        return array('creditCard' => $card);
    }

    /** @param array<string, mixed> $fields */
    private static function takeExpirationDate(#[SensitiveParameter] array &$fields): string
    {
        if ( array_key_exists('ccexpmonth', $fields) || array_key_exists('ccexpyear', $fields) )
        {
            if ( array_key_exists('expirationdate', $fields) )
            {
                throw new InvalidArgumentException('Choose Expiration_Date or CC_Exp_Month and CC_Exp_Year.');
            }

            $month = $fields['ccexpmonth'] ?? NULL;
            $year = $fields['ccexpyear'] ?? NULL;
            unset($fields['ccexpmonth'], $fields['ccexpyear']);

            if ( (!is_string($month) && !is_int($month)) || !preg_match('/\A(?:0?[1-9]|1[0-2])\z/', (string) $month) )
            {
                throw new InvalidArgumentException('CC_Exp_Month must be a month between 1 and 12.');
            }

            if ( (!is_string($year) && !is_int($year)) || !preg_match('/\A(?:[0-9]{2}|[0-9]{4})\z/', (string) $year) )
            {
                throw new InvalidArgumentException('CC_Exp_Year must contain two or four digits.');
            }

            $year = (string) $year;

            if ( strlen($year) === 2 )
            {
                $year = '20' . $year;
            }

            return $year . '-' . str_pad((string) $month, 2, '0', STR_PAD_LEFT);
        }

        $expiration_date = self::requiredString($fields, 'expirationdate');

        if ( !preg_match('/\A[0-9]{4}-(?:0[1-9]|1[0-2])\z/', $expiration_date) )
        {
            throw new InvalidArgumentException('Use YYYY-MM for the card expiration date.');
        }

        return $expiration_date;
    }

    /**
     * @param array<string, mixed> $fields
     * @return array{creditCard: array{cardNumber: string, expirationDate: string}}
     */
    private static function takeRefundCard(#[SensitiveParameter] array &$fields): array
    {
        $key = 'lastfour';

        if ( array_key_exists('cardnumber', $fields) )
        {
            $key = 'cardnumber';
        }

        $last_four = self::requiredString($fields, $key);

        if ( !preg_match('/\A[0-9]{4}\z/', $last_four) )
        {
            throw new InvalidArgumentException('A linked card refund requires the last 4 digits of the original card.');
        }

        return array(
            'creditCard' => array(
                'cardNumber'     => $last_four,
                'expirationDate' => 'XXXX',
            ),
        );
    }

    /**
     * @param array<string, mixed> $fields
     * @return array{bankAccount: array<string, string>}
     */
    private static function takeBankAccount(#[SensitiveParameter] array &$fields, bool $refund = FALSE): array
    {
        $account_type = self::requiredString($fields, 'accounttype');
        $routing_number = self::requiredString($fields, 'routingnumber');
        $account_number = self::requiredString($fields, 'accountnumber');
        $name_on_account = self::requiredString($fields, 'nameonaccount');
        $echeck_type = self::requiredString($fields, 'echecktype');
        $bank_name = self::takeString($fields, 'bankname');
        $check_number = self::takeString($fields, 'checknumber');

        if ( !in_array($account_type, array('checking', 'savings', 'businessChecking'), TRUE) )
        {
            throw new InvalidArgumentException('Account_Type must be checking, savings, or businessChecking.');
        }

        if ( !in_array($echeck_type, array('WEB', 'PPD', 'CCD', 'TEL', 'ARC', 'BOC'), TRUE) )
        {
            throw new InvalidArgumentException('Supply a valid eCheck entry type, such as WEB, PPD, or CCD.');
        }

        if ( !preg_match('/\A[0-9]{9}\z/', $routing_number) )
        {
            throw new InvalidArgumentException('The routing number must contain 9 digits.');
        }

        if ( !preg_match('/\A[0-9]{1,17}\z/', $account_number) )
        {
            throw new InvalidArgumentException('The bank account number must contain 1 to 17 digits.');
        }

        self::validateText('nameOnAccount', $name_on_account, 22);
        self::validateText('bankName', $bank_name, 50);

        $paper_check = in_array($echeck_type, array('ARC', 'BOC'), TRUE);
        $compatible = match ( $echeck_type )
        {
            'ARC', 'BOC' => $account_type === 'checking',
            'CCD'        => $account_type === 'businessChecking',
            default      => $account_type !== 'businessChecking',
        };

        if ( !$compatible )
        {
            throw new InvalidArgumentException('The bank account type is incompatible with the eCheck type.');
        }

        if ( $paper_check !== ($check_number !== NULL) )
        {
            throw new InvalidArgumentException('Supply a check number only for ARC and BOC, which require one.');
        }

        if ( $check_number !== NULL && !preg_match('/\A[0-9]{1,15}\z/', $check_number) )
        {
            throw new InvalidArgumentException('The check number must contain 1 to 15 digits.');
        }

        if ( $refund && !in_array($echeck_type, array('PPD', 'CCD'), TRUE) )
        {
            throw new InvalidArgumentException('A bank credit requires a PPD or CCD eCheck type.');
        }

        $bank_account = array(
            'accountType'   => $account_type,
            'routingNumber' => $routing_number,
            'accountNumber' => $account_number,
            'nameOnAccount' => $name_on_account,
            'echeckType'    => $echeck_type,
        );

        if ( $bank_name !== NULL )
        {
            $bank_account['bankName'] = $bank_name;
        }

        if ( $check_number !== NULL )
        {
            $bank_account['checkNumber'] = $check_number;
        }

        return array('bankAccount' => $bank_account);
    }

    /**
     * @param array<string, mixed> $fields
     * @return array<string, string>|null
     */
    private static function takeBillingAddress(#[SensitiveParameter] array &$fields): ?array
    {
        $billing_fields = $fields['billto'] ?? NULL;
        unset($fields['billto']);

        $has_avs = array_key_exists('avsaddress', $fields) || array_key_exists('avszip', $fields);

        if ( $billing_fields === NULL && !$has_avs )
        {
            return NULL;
        }

        if ( $billing_fields !== NULL && !is_array($billing_fields) )
        {
            throw new InvalidArgumentException('Bill_To must be an address array.');
        }

        $address = self::inputFields($billing_fields ?? array());
        $avs_fields = array('avsaddress' => 'address', 'avszip' => 'zip');

        foreach ( $avs_fields as $legacy_key => $key )
        {
            if ( array_key_exists($legacy_key, $fields) )
            {
                $value = self::requiredString($fields, $legacy_key);

                if ( isset($address[$key]) && $address[$key] !== $value )
                {
                    throw new InvalidArgumentException("The AVS and Bill_To values for $key must agree.");
                }

                $address[$key] = $value;
            }
        }

        $street = self::requiredString($address, 'address');
        $zip = self::requiredString($address, 'zip');

        // Preserve the gateway's required XML element order in the JSON object.
        $bill_to = array(
            'firstName' => self::takeString($address, 'firstname'),
            'lastName'  => self::takeString($address, 'lastname'),
            'address'   => $street,
            'city'      => self::takeString($address, 'city'),
            'state'     => self::takeString($address, 'state'),
            'zip'       => $zip,
            'country'   => self::takeString($address, 'country'),
        );

        if ( $address !== array() )
        {
            $unexpected = array_key_first($address);
            throw new InvalidArgumentException("Unexpected Bill_To field: $unexpected.");
        }

        $limits = array(
            'firstName' => 50,
            'lastName'  => 50,
            'address'   => 60,
            'city'      => 40,
            'state'     => 40,
            'zip'       => 20,
            'country'   => 60,
        );

        $validated_address = array();

        foreach ( $bill_to as $key => $value )
        {
            if ( $value === NULL )
            {
                continue;
            }

            self::validateText($key, $value, $limits[$key]);
            $validated_address[$key] = $value;
        }

        return $validated_address;
    }

    /** Field limits count Unicode characters after JSON-to-XML conversion. */
    private static function validateText(string $key, #[SensitiveParameter] ?string $value, int $max_length): void
    {
        if ( $value === NULL )
        {
            return;
        }

        $pattern = "/\A[^\x00-\x08\x0b\x0c\x0e-\x1f\x{fffe}\x{ffff}]{1,$max_length}\z/u";

        if ( trim($value) === '' || !preg_match($pattern, $value) )
        {
            throw new InvalidArgumentException("$key must contain 1 to $max_length valid text characters.");
        }
    }

    /**
     * Accept CodeIgniter-style and gateway-style spellings of the same key.
     *
     * @param array<array-key, mixed> $args_array
     * @return array<string, mixed>
     */
    private static function inputFields(#[SensitiveParameter] array $args_array): array
    {
        $fields = array();

        foreach ( $args_array as $key => $value )
        {
            if ( !is_string($key) || !preg_match('/\A[A-Za-z][A-Za-z0-9_]*\z/', $key) )
            {
                throw new InvalidArgumentException('Use named payment arguments.');
            }

            $key = strtolower(str_replace('_', '', $key));
            $key = match ( $key )
            {
                'transactionid', 'transid', 'reftransid', 'chargeid' => 'transactionrefid',
                'currency'                                           => 'currencycode',
                'ccnumber'                                           => 'cardnumber',
                'bankroutingnumber'                                  => 'routingnumber',
                'bankaccountnumber'                                  => 'accountnumber',
                'bankaccounttype'                                    => 'accounttype',
                'bankaccountsurname'                                 => 'nameonaccount',
                'cvv', 'cccvv'                                       => 'cardcode',
                'last4'                                              => 'lastfour',
                default                                              => $key,
            };

            if ( array_key_exists($key, $fields) )
            {
                throw new InvalidArgumentException("Duplicate payment argument: $key.");
            }

            $fields[$key] = $value;
        }

        return $fields;
    }

    /** @param array<string, mixed> $fields */
    private static function takeString(#[SensitiveParameter] array &$fields, string $key): ?string
    {
        $value = $fields[$key] ?? NULL;
        unset($fields[$key]);

        if ( $value !== NULL && !is_string($value) )
        {
            throw new InvalidArgumentException("$key must be a string.");
        }

        return $value;
    }

    /** @param array<string, mixed> $fields */
    private static function requiredString(#[SensitiveParameter] array &$fields, string $key): string
    {
        $value = self::takeString($fields, $key);

        if ( $value === NULL )
        {
            throw new InvalidArgumentException("Missing payment argument: $key.");
        }

        return $value;
    }

    // ------------------------------------------------------------------------
    // pwngh/decline response interpretation
    // ------------------------------------------------------------------------

    private const RESPONSE_CODE    = 'transactionResponse.responseCode';
    private const ERROR_CODE       = 'transactionResponse.errors[].errorCode';
    private const MESSAGE_CODE     = 'messages.message[].code';
    private const RESULT_CODE      = 'messages.resultCode';
    private const REPORTED_STATUS  = 'transaction.transactionStatus';
    private const REPORTED_REASON  = 'transaction.responseReasonCode';

    /**
     * @param array<string, mixed> $decoded
     * @return array<string, mixed>
     */
    private function interpretResponse(
        #[SensitiveParameter] array $decoded,
        #[SensitiveParameter] string $body,
        bool $details,
        bool $bank_payment,
        int $http_status,
    ): array
    {
        $envelope = $this->unwrapResponse($decoded, $details);
        $messages = $envelope['messages'] ?? NULL;

        if (
            !is_array($messages)
            || !is_string($messages['resultCode'] ?? NULL)
            || $messages['resultCode'] === ''
        )
        {
            throw new UnexpectedValueException('Authorize.net response is missing messages.resultCode.');
        }

        $this->normalizeMessageList($messages, 'message');
        $wire_result = $messages['resultCode'];

        // Inspect the API envelope even when a details lookup has no transaction.
        $payment = array('messages' => $messages);
        $transaction = array();

        if ( !$details && isset($envelope['transactionResponse']) )
        {
            $transaction = $envelope['transactionResponse'];

            if (
                !is_array($transaction)
                || ($transaction !== array() && array_is_list($transaction))
            )
            {
                throw new UnexpectedValueException('Malformed transactionResponse.');
            }

            $this->normalizeMessageList($transaction, 'errors');
            $this->normalizeMessageList($transaction, 'messages');
            $bank_payment = $bank_payment || ($transaction['accountType'] ?? NULL) === 'eCheck';

            // Empty verification fields indicate checks the gateway did not perform.
            foreach ( array('avsResultCode', 'cvvResultCode', 'cavvResultCode') as $field )
            {
                if ( ($transaction[$field] ?? NULL) === '' )
                {
                    unset($transaction[$field]);
                }
            }

            $payment['transactionResponse'] = $transaction;
        }

        $signals = $this->inspectSignals('transaction', $payment);
        [$outcome, $primary] = $this->paymentDecision($wire_result, $signals);
        $transaction_status = NULL;
        $status_code = $this->gatewayString($transaction['responseCode'] ?? NULL);

        // A completed lookup uses the separate catalog binding for transaction reports.
        if ( $details && $wire_result === 'Ok' && $outcome === 'unknown' )
        {
            $transaction = $envelope['transaction'] ?? NULL;

            if ( !is_array($transaction) || array_is_list($transaction) )
            {
                throw new UnexpectedValueException('Successful lookup is missing a transaction record.');
            }

            $transaction_status = $this->gatewayString($transaction['transactionStatus'] ?? NULL);
            $status_code = $transaction_status;
            $bank_payment = $bank_payment || isset($transaction['payment']['bankAccount']);

            // Reporting reason codes may arrive as integers. The catalog uses strings.
            $report = $transaction;

            if ( is_int($report['responseReasonCode'] ?? NULL) )
            {
                $report['responseReasonCode'] = (string) $report['responseReasonCode'];
            }

            $report_signals = $this->inspectSignals(
                'getTransactionDetails',
                array('transaction' => $report),
            );

            $signals = array_merge($signals, $report_signals);
            $primary = $this->firstSignal($report_signals, self::REPORTED_STATUS);

            if ( $transaction_status !== NULL )
            {
                $outcome = 'details';
            }
        }

        [$error_code, $error_message] = $this->gatewayError(
            $outcome,
            $primary,
            $payment['transactionResponse']['errors'] ?? array(),
            $messages['message'] ?? array(),
        );

        $message = $this->gatewayDescription($outcome, $primary, $transaction, $error_message);

        if ( $http_status < 200 || $http_status >= 300 )
        {
            $results_array = $this->failureResult(
                'http_error',
                "Authorize.net returned HTTP {$http_status}.",
                $http_status,
            );

            if ( $error_message !== NULL )
            {
                $results_array['Error_Message'] = $error_message;
            }
        }
        else
        {
            $results_array = $this->resultArray($outcome, $message, $http_status);

            if ( $this->isFailureOutcome($outcome) )
            {
                $results_array['Error_Message'] = $error_message ?? $message;
            }

            $results_array['Reason']      = $primary['Reason'] ?? 'unknown';
            $results_array['Next_Step']   = $primary['Next_Step'] ?? NULL;
            $results_array['Card_Status'] = $primary['Card_Status'] ?? NULL;
            $results_array['Error_Kind']  = $primary['Error_Kind'] ?? NULL;
            $results_array['Audience']    = $primary['Audience'] ?? NULL;
            $results_array['Sources']     = $primary['Sources'] ?? array();

            $this->applyPaymentAdvice($results_array, $signals, $outcome, $transaction_status, $bank_payment);
        }

        // Keep gateway evidence on non-2xx responses. The failed exchange suppresses payment advice.
        $results_array['Transaction_Ref_Id']            = $this->gatewayString($transaction['transId'] ?? NULL);
        $results_array['Ref_Id']                        = $this->gatewayString($envelope['refId'] ?? NULL);
        $results_array['Auth_Code']                     = $this->gatewayString($transaction['authCode'] ?? NULL);
        $results_array['Status_Code']                   = $status_code ?? $wire_result;
        $results_array['Error_Code']                    = $error_code;
        $diagnostic = array();
        foreach ( $signals as $signal )
        {
            if ( !empty($signal['Sources']) )
            {
                $diagnostic[] = array('field' => $signal['Field'], 'code' => $signal['Code']);
            }
        }
        $results_array['Payment_Processor_Payload_JSON'] = json_encode($diagnostic, JSON_THROW_ON_ERROR);
        $results_array['Signals']                       = $signals;
        $results_array['Catalog_Version']               = $primary['Catalog_Version'] ?? NULL;

        foreach ( $signals as $signal )
        {
            $results_array['Catalog_Version'] ??= $signal['Catalog_Version'];
        }

        return $results_array;
    }

    /**
     * @param array<string, mixed> $envelope
     * @return array<string, mixed>
     */
    private function unwrapResponse(#[SensitiveParameter] array $envelope, bool $details): array
    {
        $wrapper = 'createTransactionResponse';

        if ( $details )
        {
            $wrapper = 'getTransactionDetailsResponse';
        }

        foreach ( array($wrapper, 'ErrorResponse') as $name )
        {
            if ( !array_key_exists($name, $envelope) )
            {
                continue;
            }

            if ( count($envelope) !== 1 || !is_array($envelope[$name]) )
            {
                throw new UnexpectedValueException('Malformed Authorize.net response wrapper.');
            }

            return $envelope[$name];
        }

        return $envelope;
    }

    /** @param array<string, mixed> $record */
    private function normalizeMessageList(#[SensitiveParameter] array &$record, string $field): void
    {
        if ( !array_key_exists($field, $record) )
        {
            return;
        }

        $entries = $record[$field];

        if ( !is_array($entries) )
        {
            throw new UnexpectedValueException('Malformed gateway message or error list.');
        }

        if ( !array_is_list($entries) )
        {
            $entries = array($entries);
        }

        $code_key = 'code';

        if ( $field === 'errors' )
        {
            $code_key = 'errorCode';
        }

        foreach ( $entries as $entry )
        {
            if ( !is_array($entry) || !array_key_exists($code_key, $entry) )
            {
                throw new UnexpectedValueException('Gateway message or error is missing its code.');
            }
        }

        $record[$field] = $entries;
    }

    /**
     * @param array<string, mixed> $response
     * @return list<array<string, mixed>>
     */
    private function inspectSignals(string $operation, #[SensitiveParameter] array $response): array
    {
        $inspection = \Decline\inspect(array(
            'processor' => 'authorize.net',
            'operation' => $operation,
            'response'  => $response,
        ));

        if ( isset($inspection['error']) )
        {
            throw new UnexpectedValueException('The decline catalog could not inspect the gateway response.');
        }

        $signals = array();

        foreach ( $inspection['signals'] as $row )
        {
            $field = $row['field'];
            $index = $row['index'] ?? NULL;
            $data  = $row['result'];

            // Preserve an unknown or contradictory wire code even when the catalog omits it.
            $code = $data['code'] ?? $this->originalCode($response, $field, $index);

            $signals[] = array(
                'Field'           => $field,
                'Index'           => $index,
                'Code'            => $code,
                'Reason'          => $data['reason'] ?? 'unknown',
                'Next_Step'       => $data['baseAction'] ?? NULL,
                'Card_Status'     => $data['cardStatus'] ?? NULL,
                'Error_Kind'      => $data['errorKind'] ?? NULL,
                'Audience'        => $data['audience'] ?? NULL,
                'Sources'         => $this->sourceFields($data['sources'] ?? array()),
                'Catalog_Version' => $data['dataVersion'] ?? NULL,
                'Lookup_Error'    => $data['error'] ?? NULL,
                'Processor_Text'  => $data['processorText'] ?? NULL,
            );
        }

        return $signals;
    }

    /**
     * Format citation keys recursively, preserving list order and every metadata value.
     *
     * @param array<array-key, mixed> $fields
     * @return array<array-key, mixed>
     */
    private function sourceFields(array $fields): array
    {
        $sources = array();

        foreach ( $fields as $key => $value )
        {
            if ( is_string($key) )
            {
                $words = preg_replace('/(?<=[a-z0-9])(?=[A-Z])/', ' ', $key);
                $words = str_replace(array('_', '-'), ' ', (string) $words);
                $key = str_replace(' ', '_', ucwords(strtolower($words)));
            }

            if ( is_array($value) || $value instanceof stdClass )
            {
                $value = $this->sourceFields((array) $value);
            }

            $sources[$key] = $value;
        }

        return $sources;
    }

    /** @param array<string, mixed> $response */
    private function originalCode(#[SensitiveParameter] array $response, string $field, ?int $index): ?string
    {
        $value = $response;

        foreach ( explode('.', $field) as $part )
        {
            $value = $value[rtrim($part, '[]')] ?? NULL;

            if ( str_ends_with($part, '[]') )
            {
                $value = $value[$index] ?? NULL;
            }
        }

        return $this->gatewayString($value);
    }

    /**
     * @param list<array<string, mixed>> $signals
     * @return array{string, ?array<string, mixed>}
     */
    private function paymentDecision(string $wire_result, array $signals): array
    {
        $status = $this->firstSignal($signals, self::RESPONSE_CODE);
        $error  = $this->firstSignal($signals, self::ERROR_CODE);
        $reason = $status['Reason'] ?? NULL;

        $api_error = NULL;
        $merchant_error = NULL;

        foreach ( $signals as $signal )
        {
            if ( $signal['Field'] === self::MESSAGE_CODE && str_starts_with($signal['Code'] ?? '', 'E') )
            {
                $api_error ??= $signal;
            }

            if ( $signal['Error_Kind'] === 'merchant_config' || $signal['Next_Step'] === 'fix_merchant_setup' )
            {
                $merchant_error ??= $signal;
            }
        }

        // E00027 may accompany a review hold. The transaction status carries the decision.
        if ( $reason === 'held_for_review' )
        {
            return array('held_for_review', $status);
        }

        if ( $merchant_error !== NULL )
        {
            return array('merchant_error', $merchant_error);
        }

        if ( $reason === 'payment_declined' )
        {
            return array('declined', $error ?? $status);
        }

        if ( $wire_result === 'Error' || $reason === 'gateway_error' || $api_error !== NULL )
        {
            $cause = $error ?? $api_error;

            if ( $cause === NULL && !empty($status['Sources']) )
            {
                $cause = $status;
            }

            $cause ??= $this->firstSignal($signals, self::RESULT_CODE);

            return array('gateway_error', $cause);
        }

        if ( $wire_result === 'Ok' && $error === NULL )
        {
            if ( $reason === 'approved' || $reason === 'authorization_required' )
            {
                return array($reason, $status);
            }
        }

        return array('unknown', $error ?? $status);
    }

    /**
     * @param list<array<string, mixed>> $signals
     * @return array<string, mixed>|null
     */
    private function firstSignal(array $signals, string $field): ?array
    {
        foreach ( $signals as $signal )
        {
            if ( $signal['Field'] === $field )
            {
                return $signal;
            }
        }

        return NULL;
    }

    /**
     * @param array<string, mixed> $results_array
     * @param list<array<string, mixed>> $signals
     */
    private function applyPaymentAdvice(
        array &$results_array,
        array $signals,
        string $outcome,
        ?string $transaction_status,
        bool $bank_payment,
    ): void
    {
        $reported_decline = $outcome === 'details' && $transaction_status === 'declined';
        $card_failure = !$bank_payment && ($reported_decline || $outcome === 'declined' || $outcome === 'gateway_error');

        foreach ( $signals as $signal )
        {
            if ( $card_failure && $signal['Next_Step'] === 'reverify_card' )
            {
                $results_array['Reverify_Card'] = TRUE;
            }

            if ( $card_failure && $signal['Card_Status'] === 'retire' )
            {
                $results_array['Retire_Card'] = TRUE;
            }

            if (
                $reported_decline
                && $signal['Field'] === self::REPORTED_REASON
                && $signal['Reason'] === 'reentry_requested'
            )
            {
                $results_array['Can_Retry_After_Reconciliation'] = TRUE;
            }
        }
    }

    private function isFailureOutcome(string $outcome): bool
    {
        return !in_array($outcome, array('approved', 'details', 'held_for_review', 'authorization_required'), TRUE);
    }

    /**
     * @param array<string, mixed>|null $primary
     * @param list<array<string, mixed>> $errors
     * @param list<array<string, mixed>> $messages
     * @return array{?string, ?string}
     */
    private function gatewayError(string $outcome, ?array $primary, array $errors, array $messages): array
    {
        if ( !$this->isFailureOutcome($outcome) )
        {
            return array(NULL, NULL);
        }

        $field = $primary['Field'] ?? NULL;
        $index = $primary['Index'] ?? 0;
        $entry = NULL;

        // Pair the message text with the same indexed field that supplied the decision.
        if ( $field === self::ERROR_CODE )
        {
            $entry = $errors[$index] ?? NULL;
        }
        elseif ( $field === self::MESSAGE_CODE )
        {
            $entry = $messages[$index] ?? NULL;
        }

        $entry ??= $errors[0] ?? NULL;

        if ( $entry === NULL )
        {
            foreach ( $messages as $message )
            {
                if ( str_starts_with($this->gatewayString($message['code'] ?? NULL) ?? '', 'E') )
                {
                    $entry = $message;
                    break;
                }
            }
        }

        $wire_code = $entry['errorCode'] ?? NULL;
        $wire_code ??= $entry['code'] ?? NULL;
        $code = $this->gatewayString($wire_code);

        $wire_text = $entry['errorText'] ?? NULL;
        $wire_text ??= $entry['text'] ?? NULL;
        $text = $this->gatewayString($wire_text);

        if (
            $text === NULL
            && $code !== NULL
            && $code === ($primary['Code'] ?? NULL)
            && in_array($field, array(self::ERROR_CODE, self::MESSAGE_CODE), TRUE)
        )
        {
            $text = $primary['Processor_Text'];
        }

        return array($code, $text);
    }

    /**
     * @param array<string, mixed>|null $primary
     * @param array<string, mixed> $transaction
     */
    private function gatewayDescription(
        string $outcome,
        ?array $primary,
        #[SensitiveParameter] array $transaction,
        ?string $error_message,
    ): string
    {
        if ( $outcome === 'approved' )
        {
            $approval = $this->gatewayString($transaction['messages'][0]['description'] ?? NULL);

            if ( $approval !== NULL )
            {
                return $approval;
            }
        }

        $description = $error_message;
        $description ??= $primary['Processor_Text'] ?? NULL;

        if ( $outcome === 'details' )
        {
            $description ??= $this->gatewayString($transaction['transactionStatus'] ?? NULL);
        }

        if ( $description !== NULL )
        {
            return $description;
        }

        return match ( $outcome )
        {
            'declined'       => 'The gateway declined the transaction.',
            'merchant_error' => 'The gateway reported a merchant configuration error.',
            'gateway_error'  => 'The gateway reported an error.',
            default          => 'The gateway returned no recognized transaction decision.',
        };
    }

    private function gatewayString(mixed $value): ?string
    {
        if ( is_int($value) || (is_string($value) && $value !== '') )
        {
            return (string) $value;
        }

        return NULL;
    }

    /** @return array<string, mixed> */
    private function failureResult(string $outcome, string $message, ?int $http_status = NULL): array
    {
        $results_array = $this->resultArray($outcome, $message, $http_status);
        $results_array['Result'] = FALSE;
        $results_array['Error_Message'] = $message;

        return $results_array;
    }

    /** @return array<string, mixed> */
    private function resultArray(string $outcome, string $message, ?int $http_status): array
    {
        return array(
            'Result'                         => $outcome === 'approved' || $outcome === 'details',
            'Result_Message'                 => $message,
            'Transaction_Ref_Id'             => NULL,
            'Ref_Id'                         => NULL,
            'Auth_Code'                      => NULL,
            'Error_Code'                     => NULL,
            'Error_Message'                  => NULL,
            'Status_Code'                    => NULL,
            'HTTP_Status'                    => $http_status,
            'Payment_Processor_Payload_JSON' => NULL,
            'Outcome'                        => $outcome,
            'Reason'                         => NULL,
            'Next_Step'                      => NULL,
            'Card_Status'                    => NULL,
            'Retire_Card'                    => FALSE,
            'Reverify_Card'                  => FALSE,
            'Can_Retry_After_Reconciliation' => FALSE,
            'Stop_Recurring'                   => FALSE,
            'Advice'                           => array(),
            'Error_Kind'                     => NULL,
            'Audience'                       => NULL,
            'Sources'                        => array(),
            'Signals'                        => array(),
            'Catalog_Version'                => NULL,
        );
    }
}

/* End of file Authorize_net_lib.php */
/* Location: ./application/libraries/Authorize_net_lib.php */
