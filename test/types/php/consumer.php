<?php
declare(strict_types=1) ;

use function Decline\decline ;
use function Decline\inspect ;
use function Decline\lookup ;

$payment = decline()->authorizeNet->status(['code' => '4']) ;
if (isset($payment['sources']))
{
    echo $payment['sources'][0]['checkedAt'], $payment['reason'], $payment['baseAction'] ;
    if (isset($payment['tested'], $payment['codeRange']))
    {
        echo $payment['tested']['date'], $payment['codeRange']['first'] ;
    }
    foreach ($payment['rules'] as $rule)
    {
        echo $rule['effectiveFrom'] ;
    }
}
elseif (isset($payment['reason']))
{
    echo $payment['code'] ;
}

$gateway = decline()->square->error(['errors' => [['code' => 'CARD_DECLINED'], ['code' => 'CVV_FAILURE']]]) ;
if (($gateway['error'] ?? null) === 'multiple_matches')
{
    echo $gateway['count'] ;
}

$report = inspect(['processor' => 'stripe', 'response' => ['error' => ['code' => 'card_declined']]]) ;
if (isset($report['signals']))
{
    foreach ($report['signals'] as $signal)
    {
        echo $signal['field'] ;
    }
}
$exact = lookup(['processor' => 'iso8583', 'api' => 'iso8583tool-spec87ascii', 'field' => '39', 'code' => '04']) ;

$xml = '<txn><ssl_result>0</ssl_result></txn>' ;
decline()->elavon->sale($xml) ;
inspect(['processor' => 'elavon', 'response' => $xml]) ;
\Decline\customerText(['processor' => 'elavon', 'operation' => 'sale', 'response' => $xml]) ;
$reportRequest = new stdClass() ;
$reportRequest->processor = 'elavon' ;
$reportRequest->response = $xml ;
inspect($reportRequest) ;

$checkoutRequest = new stdClass() ;
$checkoutRequest->processor = 'stripe' ;
$checkoutRequest->response = ['error' => ['type' => 'card_error', 'code' => 'card_declined', 'decline_code' => 'incorrect_cvc']] ;
\Decline\customerText($checkoutRequest) ;

$decision = \Decline\decide(['processor' => 'nacha', 'code' => 'R24']) ;
$fieldObject = \Decline\decide((object) ['processor' => 'nacha', 'code' => 'R24']) ;
if (isset($fieldObject['issue']))
{
    echo $fieldObject['issue'] ;
}
if (isset($decision['action']))
{
    echo $decision['action'], $decision['staffText'], $decision['sources'][0]['checkedAt'] ;
    foreach ($decision['wouldChangeWith'] as $hint)
    {
        echo $hint['field'], $hint['changes'][1] ;
    }
}
elseif (isset($decision['issue']))
{
    echo $decision['issue'] ;
}
elseif (isset($decision['reason']))
{
    echo $decision['reason'], $decision['dataVersion'] ;
}

$raw = \Decline\decide(['processor' => 'square', 'response' => ['errors' => [['code' => 'CARD_DECLINED']]]]) ;
if (!isset($raw['error']))
{
    foreach ($raw['report']['signals'] as $signal)
    {
        echo $signal['field'] ;
    }
    foreach ($raw['stops'] as $stop)
    {
        echo $stop['action'], $raw['report']['signals'][$stop['signalIndex']]['field'] ;
    }
    $primary = $raw['primaryDecision'] ;
    if ($primary !== null && !isset($primary['error']))
    {
        echo $primary['action'], $primary['staffText'], $primary['sources'][0]['checkedAt'] ;
    }
}
elseif ($raw['error'] === 'operation_required')
{
    echo implode(', ', $raw['operations']) ;
}

$xmlDecision = \Decline\decide($reportRequest) ;
if (isset($xmlDecision['report']))
{
    echo $xmlDecision['report']['operation'] ;
}

$objectDecision = \Decline\decide((object) ['processor' => 'elavon', 'response' => $xml]) ;
if (!isset($objectDecision['error']))
{
    echo $objectDecision['report']['operation'] ;
}
