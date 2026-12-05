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
$exact = lookup(['processor' => 'iso8583', 'api' => '1987', 'field' => '39', 'code' => '04']) ;
