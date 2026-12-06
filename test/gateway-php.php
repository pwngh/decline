<?php
declare(strict_types=1) ;

require_once __DIR__ . '/../clients/php/decline.php' ;
$examples = __DIR__ . '/../examples/php/' ;
$fixtures = json_decode(file_get_contents(__DIR__ . '/provider-responses.json'), true, flags: JSON_THROW_ON_ERROR) ;
foreach ( ['nmi' => 'Nmi', 'elavon' => 'Elavon', 'heartland' => 'Heartland', 'affiniPay' => 'Affinipay', 'usaEpay' => 'Usaepay'] as $provider => $name )
{
    $class = $name . '_lib' ;
    require_once $examples . $class . '.php' ;
    $fixture = array_values(array_filter($fixtures, fn ($f) => $f['provider'] === $provider && isset($f['lookup'])))[0] ;
    $body = is_string($fixture['body']) ? $fixture['body'] : json_encode($fixture['body'], JSON_THROW_ON_ERROR) ;
    $expected = \Decline\inspect(['processor' => strtolower($provider), 'operation' => $fixture['method'], 'response' => $body]) ;
    foreach ( [200, 422] as $status )
    {
        $calls = 0 ;
        $client = new $class(['security_key' => 'synthetic'], function () use (&$calls, $status, $body) {
            ++$calls ;
            return [$status, $body] ;
        }) ;
        $result = $client->ChargeCard(['amount' => '1.00']) ;
        if ( $calls !== 1 || $result['Signals'] !== $expected['signals'] || ($status === 422 && $result['Result']) )
        {
            throw new RuntimeException("Failed mock for $name ($status)") ;
        }
    }
}
require_once $examples . 'Authorize_net_lib.php' ;
require_once $examples . 'Braintree_lib.php' ;
$cards = ['Card_Number' => '4111111111111111', 'Expiration_Date' => '2030-12', 'Card_Code' => '123', 'Amount' => '1.00'] ;
foreach ( ['1' => 'approved', '2' => 'declined', '4' => 'held_for_review'] as $code => $outcome )
{
    $reply = ['messages' => ['resultCode' => 'Ok'], 'transactionResponse' => ['responseCode' => (string)$code, 'secret' => 'PRIVATE_MARKER']] ;
    $reply['transactionResponse']['messages'] = [['code' => '1', 'description' => 'PRIVATE_MARKER']] ;
    if ( (string) $code === '2' )
    {
        $reply['transactionResponse']['errors'] = [['errorCode' => '8', 'errorText' => 'PRIVATE_MARKER']] ;
    }
    $gateway = new Authorize_net_lib(['api_login_id' => 'demo', 'transaction_key' => 'demo'],
        fn () => ['status' => 200, 'body' => json_encode($reply)]) ;
    $result = $gateway->ChargeCard($cards) ;
    if ( $result['Advice'] !== null || $result['Stop_Recurring'] || $result['Outcome'] !== $outcome || str_contains(json_encode($result), 'PRIVATE_MARKER') )
    {
        throw new RuntimeException('Unexpected Authorize.net result: ' . $result['Outcome']) ;
    }
}
foreach ( ['03', '21'] as $advice )
{
    $xml = "<transaction><id>txn1</id><status>processor_declined</status><processor-response-code>2001</processor-response-code><merchant-advice-code>$advice</merchant-advice-code><merchant-advice-code-text>PRIVATE_MARKER</merchant-advice-code-text><processor-response-text>PRIVATE_MARKER</processor-response-text><additional-processor-response>PRIVATE_MARKER</additional-processor-response></transaction>" ;
    $gateway = new Braintree_lib(['Merchant_Id' => 'merchant123', 'Public_Key' => 'test', 'Private_Key' => 'test'],
        fn () => ['status' => 200, 'body' => $xml]) ;
    $result = $gateway->ChargeCard(['Amount' => '1.00', 'Payment_Method_Token' => 'test-token']) ;
    if ( $result['Advice']['Code'] !== $advice || $result['Reason'] !== 'insufficient_funds' || $result['Stop_Recurring'] !== ($advice === '21') || str_contains(json_encode($result), 'PRIVATE_MARKER') )
    {
        throw new RuntimeException('Unexpected Braintree advice: ' . json_encode([$result['Reason'], $result['Advice']])) ;
    }
}

$commands = [] ;
$gateway = new Usaepay_lib([], function ($method, $endpoint, $headers, $body) use (&$commands) {
    $commands[] = json_decode($body, true, flags: JSON_THROW_ON_ERROR)['command'] ;
    return [422, '{}'] ;
}) ;
$gateway->CaptureCharge(['refnum' => 'synthetic']) ;
if ( $commands !== ['cc:capture:error'] )
{
    throw new RuntimeException('Capture must fail on an expired authorization.') ;
}

foreach ( [
    new Authorize_net_lib(['api_login_id' => 'demo', 'transaction_key' => 'synthetic-secret']),
    new Braintree_lib(['Merchant_Id' => 'merchant123', 'Public_Key' => 'demo', 'Private_Key' => 'synthetic-secret']),
] as $client )
{
    try
    {
        serialize(['gateway' => $client]) ;
        throw new RuntimeException('Gateway was serializable.') ;
    }
    catch ( LogicException $error )
    {
        if ( $error->getMessage() !== 'Gateway credentials cannot be serialized.' )
        {
            throw $error ;
        }
    }
}

// This catalog has no Authorize.net network-advice row. Exercise the projection in isolation.
$client = new Authorize_net_lib() ;
$project = new ReflectionMethod($client, 'applyPaymentAdvice') ;
$signal = ['Field' => 'synthetic', 'Next_Step' => 'stop_recurring', 'Error_Kind' => 'network_advice',
           'Card_Status' => 'unknown', 'Sources' => [['Quote' => 'synthetic test fixture']]] ;
foreach ( [
    ['declined', false, 'stop_recurring', true, true],
    ['declined', false, 'check_status_first', true, false],
    ['held_for_review', false, 'stop_recurring', false, false],
    ['declined', true, 'stop_recurring', false, false],
] as [$outcome, $bank, $action, $hasAdvice, $stop] )
{
    $signal['Next_Step'] = $action ;
    $projection = ['Advice' => null, 'Stop_Recurring' => false] ;
    $project->invokeArgs($client, [&$projection, [$signal], $outcome, null, $bank]) ;
    if ( $projection['Advice'] !== ($hasAdvice ? $signal : null) || $projection['Stop_Recurring'] !== $stop )
    {
        throw new RuntimeException('Advice escaped the scope of the cited card failure.') ;
    }
}

foreach ( ['apple_pay_card' => true, 'us_bank_account' => false] as $instrument => $retire )
{
    $xml = "<transaction><status>processor_declined</status><payment-instrument-type>$instrument</payment-instrument-type><processor-response-code>2004</processor-response-code></transaction>" ;
    $client = new Braintree_lib(['Merchant_Id' => 'demo', 'Public_Key' => 'demo', 'Private_Key' => 'demo'],
        fn () => ['status' => 200, 'body' => $xml]) ;
    $result = $client->ChargeCard(['Amount' => '1.00', 'Payment_Method_Token' => 'fixture']) ;
    if ( $result['Retire_Card'] !== $retire || $result['Advice'] !== null )
    {
        throw new RuntimeException('Unexpected instrument lifecycle or absent advice.') ;
    }
}

// Warnings are failures, including a missing credential or an unexpected signal shape.
set_error_handler(static function ($severity, $message) { throw new ErrorException($message, 0, $severity) ; }) ;
try
{
    $calls = 0 ;
    $reply = 'response=1&response_code=100&transactionid=001234&authcode=A%2BB&responsetext=private-marker' ;
    $transport = function () use (&$calls, &$reply) {
        ++$calls ;
        return [200, $reply] ;
    } ;
    $invalid = (new Nmi_lib([], $transport))->ChargeCard([]) ;
    if ( $calls !== 0 || $invalid['Outcome'] !== 'configuration_error' )
    {
        throw new RuntimeException('Missing NMI credentials must fail before sending.') ;
    }
    $nmi = new Nmi_lib(['security_key' => 'fixture'], $transport) ;
    $approved = $nmi->ChargeCard([]) ;
    if ( !$approved['Result'] || $approved['Error_Message'] !== null || $approved['Error_Code'] !== null
        || $approved['Transaction_Ref_Id'] !== '001234' || $approved['Auth_Code'] !== 'A+B'
        || str_contains(json_encode($approved), 'private-marker') )
    {
        throw new RuntimeException('NMI approval did not preserve its identifiers and clean error fields.') ;
    }
    $reply = 'response=2&response_code=200&transactionid=first&transactionid=second&authcode=unused' ;
    $declined = $nmi->ChargeCard([]) ;
    if ( $declined['Result'] || $declined['Transaction_Ref_Id'] !== null || $declined['Auth_Code'] !== null
        || $declined['Error_Code'] !== '200' || !$declined['Error_Message'] )
    {
        throw new RuntimeException('Unexpected NMI decline or ambiguous reference.') ;
    }
    $reply = 'response=2&response_code=100&authcode=unused' ;
    $conflict = $nmi->ChargeCard([]) ;
    if ( $conflict['Result'] || $conflict['Auth_Code'] !== null )
    {
        throw new RuntimeException('A contradictory NMI response cannot establish approval.') ;
    }
}
finally
{
    restore_error_handler() ;
}

foreach ( [
    [Usaepay_lib::class, ['refnum' => '00042', 'authcode' => 'A07', 'result_code' => 'A'], ['result_code' => 'D']],
    [Affinipay_lib::class, ['id' => '00042', 'authorization_code' => 'A07', 'status' => 'AUTHORIZED'],
        ['status' => 'FAILED', 'failure_code' => 'card_declined']],
] as [$class, $approved, $declined] )
{
    foreach ( [200, 400, 402, 422, 503] as $status )
    {
        $client = new $class([], fn () => [$status, json_encode($declined, JSON_THROW_ON_ERROR)]) ;
        $result = $client->ChargeCard([]) ;
        if ( $result['Outcome'] !== ($status === 503 ? 'http_error' : 'declined') || $result['Result'] )
        {
            throw new RuntimeException("$class failed to distinguish HTTP failure from decline at $status") ;
        }
    }
    $transport = fn () => [200, json_encode($approved + ['extra' => 'PRIVATE_MARKER'], JSON_THROW_ON_ERROR)] ;
    $result = (new $class([], $transport))->ChargeCard([]) ;
    if ( [$result['Outcome'], $result['Transaction_Ref_Id'], $result['Auth_Code'], $result['Error_Code'], $result['Error_Message']]
        !== ['approved', '00042', 'A07', null, null] || str_contains(json_encode($result), 'PRIVATE_MARKER') )
    {
        throw new RuntimeException("$class returned incorrect approval references or copied unrelated data") ;
    }
}
