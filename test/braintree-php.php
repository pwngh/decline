<?php
declare(strict_types=1) ;

use Braintree\Result\Error ;
use Braintree\Result\Successful ;
use Braintree\Transaction ;
use function Decline\decline ;
use function Decline\inspect ;

require getcwd() . '/vendor/autoload.php' ;

function same(mixed $expected, mixed $actual, string $case): void
{
    if ($actual !== $expected)
    {
        throw new RuntimeException($case) ;
    }
}

function report(mixed $response, bool $explicit = true): array
{
    $input = ['processor' => 'braintree', 'response' => $response] ;
    return inspect($explicit ? $input + ['operation' => 'transaction'] : $input) ;
}

$trap = new class implements JsonSerializable
{
    public function jsonSerialize(): never
    {
        throw new LogicException('Serialized an incidental SDK attribute') ;
    }

    public function toArray(): never
    {
        throw new LogicException('Traversed an incidental SDK attribute') ;
    }
} ;

$cases = [
    'authorization' => ['status' => 'processor_declined', 'processorResponseType' => 'soft_declined',
                        'processorResponseCode' => '2001', 'merchantAdviceCode' => '03'],
    'recurring' => ['status' => 'processor_declined', 'processorResponseCode' => '2001', 'merchantAdviceCode' => '21'],
    'conflict' => ['status' => 'processor_declined', 'processorResponseType' => 'approved', 'processorResponseCode' => '2001'],
    'gateway' => ['status' => 'gateway_rejected', 'gatewayRejectionReason' => 'cvv', 'processorResponseCode' => '2001',
                  'avsPostalCodeResponseCode' => 'N', 'avsStreetAddressResponseCode' => 'M', 'cvvResponseCode' => 'N'],
    'settlement' => ['status' => 'settlement_declined', 'processorSettlementResponseCode' => '4001'],
    'refund' => ['type' => 'credit', 'status' => 'processor_declined', 'processorResponseCode' => '1005'],
    'sdk constants' => ['status' => Transaction::UNRECOGNIZED, 'gatewayRejectionReason' => Transaction::EXCESSIVE_RETRY],
    'ach return' => ['status' => 'settlement_declined', 'achReturnCode' => 'R01', 'achRejectReason' => 'private-marker'],
    'approved' => ['status' => 'authorized', 'processorResponseCode' => '1000', 'avsErrorResponseCode' => 'E'],
    'optional' => ['status' => 'authorized', 'avsErrorResponseCode' => null, 'cvvResponseCode' => '', 'merchantAdviceCode' => ''],
    'malformed' => ['status' => 'processor_declined', 'processorResponseCode' => 2001],
] ;

$helper = decline()->braintree ;
foreach ($cases as $name => $fields)
{
    $attributes = $fields + ['globalId' => 'private-marker', 'customerAttribute' => $trap] ;
    $transaction = Transaction::factory($attributes) ;
    same(false, isset($transaction->graphQLId), "$name initial SDK alias") ;
    $expected = report($fields) ;
    $result = $name === 'approved'
        ? new Successful($transaction)
        : new Error(['errors' => [], 'transaction' => $attributes]) ;
    foreach ([$transaction, $result] as $native)
    {
        same($expected, report($native), "$name native report") ;
        same($expected, report($native, false), "$name inferred operation") ;
        same($helper->transaction($fields), $helper->transaction($native), "$name default helper") ;
        foreach (['status', 'processorResponseCode', 'merchantAdviceCode'] as $field)
        {
            $selector = ['field' => $field] ;
            same($helper->transaction($fields, $selector), $helper->transaction($native, $selector), "$name $field") ;
        }
    }
    // This SDK creates its own alias on the first named property read.
    same(true, isset($transaction->graphQLId), "$name materialized SDK alias") ;
    same(false, str_contains(json_encode($expected, JSON_THROW_ON_ERROR), 'private-marker'), "$name incidental data") ;
}

$invalid = ['error' => 'invalid_input'] ;
same($invalid, report(new Error(['errors' => []])), 'validation errors without a transaction') ;
same($invalid, report(new Successful(new stdClass(), 'customer')), 'successful non-transaction result') ;

$unrelated = new class extends Transaction
{
    public function __construct()
    {
        parent::__construct() ;
    }

    public function __get($name): never
    {
        throw new LogicException('Read a magic property on an unrelated object') ;
    }

    public function __isset($name): never
    {
        throw new LogicException('Probed a magic property on an unrelated object') ;
    }
} ;
same(report(new stdClass()), report($unrelated), 'unrelated native object') ;
echo count($cases) . " Braintree SDK cases matched the decoded PHP results.\n" ;
