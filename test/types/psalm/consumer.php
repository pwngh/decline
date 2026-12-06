<?php
declare(strict_types=1) ;

use function Decline\decide ;
use function Decline\decline ;
use function Decline\inspect ;
use function Decline\lookup ;

$input = ['processor' => 'jpmorgan', 'field' => 'responseCode', 'code' => 'DECLINED'] ;
$payment = lookup($input) ;
if (isset($payment['sources']))
{
    echo $payment['sources'][0]['url'], $payment['baseAction'] ;
}
$report = inspect(['processor' => 'jpmorgan', 'response' => ['responseStatus' => 'DENIED']]) ;
foreach ($report['signals'] ?? [] as $signal)
{
    echo $signal['field'] ;
}
$hold = decline()->authorizeNet->status(['code' => '4']) ;
if (isset($hold['sources']))
{
    echo $hold['cardStatus'] ;
}
$decision = decide($input) ;
if (isset($decision['action']))
{
    echo $decision['action'] ;
}
