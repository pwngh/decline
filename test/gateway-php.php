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
    if ( $result['Outcome'] !== $outcome || str_contains(json_encode($result), 'PRIVATE_MARKER') )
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
    if ( $result['Reason'] !== 'insufficient_funds' || $result['Stop_Recurring'] !== ($advice === '21') || str_contains(json_encode($result), 'PRIVATE_MARKER') )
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
