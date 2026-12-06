<?php
declare(strict_types=1) ;

use function Decline\decline ;

decline()->authorizeNet->status(['code' => 4]) ;
decline()->square->missingOperation([]) ;
$payment = decline()->authorizeNet->status(['code' => '4']) ;
echo $payment['sources'][0]['url'] ;
