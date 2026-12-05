from decline import decline, inspect

decline.authorize_net.status({"code": 4})  # type: ignore[typeddict-item]
decline.authorize_net.transaction({}, field="transaction.status")  # type: ignore[arg-type]
decline.square.error({}, index="0")  # type: ignore[arg-type]
payment = decline.authorize_net.status({"code": "4"})
print(payment["baseAction"])  # type: ignore[typeddict-item]
inspect({"processor": "stripe", "operation": "getTransactionDetails", "response": {}})  # type: ignore[arg-type]
inspect({"processor": "authorize.net", "operation": "get_transaction_details", "response": {}})  # type: ignore[arg-type]

decoded = {"txn": {"ssl_result": "0"}}
decline.elavon.sale(decoded)  # type: ignore[arg-type]
inspect({"processor": "elavon", "response": decoded})  # type: ignore[arg-type]
decline.customer_text({"processor": "elavon", "operation": "sale", "response": decoded})  # type: ignore[arg-type]
