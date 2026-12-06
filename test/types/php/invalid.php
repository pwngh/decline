<?php
declare(strict_types=1) ;

use function Decline\decline ;
use function Decline\lookup ;

decline()->authorizeNet->status(['code' => 4]) ;
decline()->stripe->error([], ['field' => 'transaction.responseReasonCode']) ;
decline()->stripe->getTransactionDetails([]) ;
lookup(['processor' => 'iso8583', 'field' => '39', 'code' => 4]) ;
$payment = decline()->authorizeNet->status(['code' => '4']) ;
if (isset($payment['sources']))
{
    $wrong = $payment['sources'][0]['sourceChecked'] ;
    $retry = $payment['baseAction'] === 'auto_retry' ;
}

$stripe = decline()->stripe->error(['error' => ['code' => 'card_declined']]) ;
$multiple = ($stripe['error'] ?? null) === 'multiple_matches' ;

$decoded = (object) ['ssl_result' => '0'] ;
decline()->elavon->sale($decoded) ;
\Decline\inspect(['processor' => 'elavon', 'response' => $decoded]) ;
\Decline\customerText(['processor' => 'elavon', 'operation' => 'sale', 'response' => $decoded]) ;

\Decline\decide(['processor' => 'nacha', 'code' => 4]) ;
$decision = \Decline\decide(['processor' => 'nacha', 'code' => 'R99']) ;
if (!isset($decision['action']) && isset($decision['reason']))
{
    $missingCode = $decision['code'] ;
}

\Decline\decide(['processor' => 'elavon', 'response' => $decoded]) ;
$raw = \Decline\decide(['processor' => 'square', 'response' => []]) ;
if (($raw['error'] ?? null) === 'invalid_input')
{
    $unexpectedIssue = $raw['issue'] ;
}
if (isset($raw['report']))
{
    $unexpectedAction = $raw['baseAction'] ;
}

/** @param \stdClass&object{processor: string, code: string} $input */
function readObjectIssue(\stdClass $input): void
{
    $decision = \Decline\decide($input) ;
    if (($decision['error'] ?? null) === 'invalid_input')
    {
        echo $decision['issue'] ;
    }
}

/** @param array{processor: string, code: string} $input */
function readArrayIssue(array $input): void
{
    $decision = \Decline\decide($input) ;
    if (($decision['error'] ?? null) === 'invalid_input')
    {
        echo $decision['issue'] ;
    }
}

$mixed = ['processor' => 'stripe', 'code' => 'card_declined', 'response' => ['error' => ['code' => 'card_declined']]] ;
readObjectIssue((object) $mixed) ;
readArrayIssue($mixed) ;
