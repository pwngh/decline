"""HTTP expectations derived from offline fixtures without using the server code."""


def http_expected(value):
    if isinstance(value, list):
        return [http_expected(item) for item in value]
    if isinstance(value, dict):
        if value.keys() == {"reason", "code", "dataVersion"} and value["reason"] == "unknown":
            return {"reason": "unknown", "dataVersion": value["dataVersion"]}
        return {key: http_expected(item) for key, item in value.items()}
    return value
