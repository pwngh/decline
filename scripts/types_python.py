"""Render the annotations for the installed Python client."""
import json
import re
from textwrap import wrap

from decision_types import RESULT


def type_name(key):
    return key[:1].upper() + key[1:]


def snake_case(name):
    return re.sub(r"([a-z])([A-Z])", r"\1_\2", name).lower()


def literal(values):
    body = ", ".join(json.dumps(value) for value in values)
    if len(body) < 70:
        return f"Literal[{body}]"
    lines = wrap(body, width=90, break_long_words=False, break_on_hyphens=False)
    return "Literal[\n" + "\n".join("    " + line for line in lines) + ",\n]"


def catalog_types(schema, decisions):
    """Emit referenced and nested schema types before their users."""
    definitions = []

    entry_fields = {}

    def annotation(name, node, *, final_type=False):
        if "catalogField" in node:
            return entry_fields[node["catalogField"]]
        if "const" in node:
            return literal([node["const"]])
        if "tuple" in node:
            values = list(dict.fromkeys(annotation(name, item) for item in node["tuple"]))
            element = "NoReturn"
            if values:
                element = values[0] if len(values) == 1 else "Union[" + ", ".join(values) + "]"
            return f"List[{element}]"

        if "$ref" in node:
            key = node["$ref"].split("/")[-1]
            target = schema["$defs"][key]
            return "str" if target.get("type") == "string" else type_name(key)
        if "enum" in node:
            name = node.get("title", name)
            definitions.append(f"{name} = {literal(node['enum'])}")
            return name
        kind = node["type"]
        if kind == "integer":
            return "int"
        if kind == "null":
            return "None"
        if kind == "string":
            return "str"
        if kind == "array":
            return f"List[{annotation(name + 'Item', node['items'])}]"
        if kind != "object":
            raise ValueError(f"Unsupported type {kind!r} on {name}")

        fields = {key: annotation(type_name(key), value) for key, value in node["properties"].items()}
        if name == "CatalogEntry":
            entry_fields.update(fields)
        required = set(node.get("required", []))
        optional = [f"    {k}: {v}" for k, v in fields.items() if k not in required]
        if name == "DecisionInput":
            # The presence of response selects a different overload at runtime.
            optional.append("    response: NoReturn")
        base = "TypedDict"
        if optional:
            base = f"_{name}Options"
            definitions.append("\n".join([f"class {base}(TypedDict, total=False):", *optional]))
        body = [f"    {k}: {v}" for k, v in fields.items() if k in required]
        lines = ["@final"] if final_type else []
        lines.extend([f"class {name}({base}):", *(body or ["    pass"])])
        definitions.append("\n".join(lines))
        return name

    for name, definition in schema["$defs"].items():
        annotation(type_name(name), definition)
    annotation("CatalogEntry", schema)
    for name, value in decisions.items():
        annotation(name, value, final_type=True)
    definitions.append("DecisionResult = Union[" + ", ".join(RESULT) + "]")
    return "\n\n\n".join(definitions)


RESULTS = '''@final
class Matched(CatalogEntry):
    dataVersion: str


@final
class Unknown(TypedDict):
    reason: Literal["unknown"]
    code: str
    dataVersion: str


@final
class CatalogIntegrityFailed(TypedDict):
    error: Literal["catalog_integrity_failed"]


class InvalidInput(TypedDict):
    error: Literal["invalid_input"]


class _Indices(TypedDict, total=False):
    indices: List[int]


@final
class MultipleMatches(_Indices):
    error: Literal["multiple_matches"]
    field: str
    count: int


LookupResult = Union[Matched, Unknown, InvalidInput, CatalogIntegrityFailed]
ProviderResult = Union[LookupResult, MultipleMatches]


class _ItemIndex(TypedDict, total=False):
    index: int


class Signal(_ItemIndex):
    field: str
    result: LookupResult


@final
class Inspection(TypedDict):
    processor: str
    api: str
    operation: str
    primary: Optional[Matched]
    signals: List[Signal]


@final
class OperationRequired(TypedDict):
    error: Literal["operation_required"]
    operations: List[str]


InspectionResult = Union[Inspection, OperationRequired, InvalidInput, CatalogIntegrityFailed]


class DetectedInspection(TypedDict):
    processor: str
    api: str
    operation: str
    primary: Optional[Matched]
    signals: List[Signal]
    detectedOperation: str


class DetectedInvalid(TypedDict):
    error: Literal["invalid_input"]
    detectedOperation: str


class UnrecognizedOperation(TypedDict):
    error: Literal["unrecognized_operation"]


class AmbiguousOperation(TypedDict):
    error: Literal["ambiguous_operation"]
    candidates: List[str]


DetectionResult = Union[DetectedInspection, DetectedInvalid, UnrecognizedOperation, AmbiguousOperation, InvalidInput, CatalogIntegrityFailed]


@final
class ResponseDecision(TypedDict):
    report: Inspection
    primaryDecision: Optional[Union[Decision, DecisionUnavailable]]
    stops: List[DecisionStop]


ResponseDecisionResult = Union[ResponseDecision, OperationRequired, InvalidInput, CatalogIntegrityFailed]


class CodeInput(TypedDict):
    code: str


class _Api(TypedDict, total=False):
    api: str


class LookupInput(CodeInput, _Api):
    processor: str
    field: str


class _Patterns(TypedDict, total=False):
    codePatterns: Dict[str, str]


class ProcessorProfile(_Patterns):
    processor: str
    api: str
    fields: Dict[str, int]'''


def inspection_input(operations):
    methods = {}
    for name, binding in operations.items():
        if name != "authorizeNet.status":
            provider, method = name.split(".")
            wire = "Text" if binding.get("format") == "elavon" else ""
            methods.setdefault((provider, binding["processor"], wire), []).append(method)

    processors = list(dict.fromkeys(processor for _, processor, _ in methods))
    blocks = [f"ProcessorName = {literal(processors)}"]
    inputs = []
    for wire in dict.fromkeys(wire for _, _, wire in methods):
        accepted = [processor for _, processor, kind in methods if kind == wire]
        body = "str" if wire == "Text" else "object"
        scope = "ProcessorName" if wire == "Text" else literal(accepted)
        request = f"_Automatic{wire}Request"
        blocks.append(f"class _{wire}Response(TypedDict):\n    response: {body}")
        blocks.append(f"class {request}(_{wire}Response):\n    processor: {scope}")
        inputs.append(request)
    for (provider, processor, wire), names in methods.items():
        request = f"_{type_name(provider)}{wire}Request"
        inputs.append(request)
        blocks.append(f"class {request}(_{wire}Response):\n"
                      f"    processor: {literal([processor])}\n    operation: {literal(names)}")
    blocks.append("InspectInput = Union[\n"
                  + "\n".join("    " + line for line in wrap(", ".join(inputs), width=90))
                  + ",\n]")
    return "\n\n\n".join(blocks)


PLAID_INPUT = """# The SDK's self-returning methods also distinguish unrelated models and exceptions.
# The member requirements stay useful when the optional SDK cannot be resolved.
class _PlaidModel(Protocol):
    @property
    def error_code(self) -> str: ...
    @property
    def error_type(self) -> str: ...
    @classmethod
    def model_construct(cls) -> _SdkPlaidError: ...


class _PlaidException(Protocol):
    @property
    def body(self) -> _PlaidModel: ...
    @property
    def status_code(self) -> Optional[int]: ...
    def with_traceback(self, tb: Optional[TracebackType], /) -> _SdkApiError: ...


_PlaidInput = Union[_Body, _PlaidModel, _PlaidException]
"""


def decide_overloads(receiver=""):
    return [
        "@overload",
        f"def decide({receiver}input: None = ..., *, expected_catalog_sha256: str = ...) -> Union[DecisionInvalid, CatalogIntegrityFailed]: ...",
        "@overload",
        f"def decide({receiver}input: DecisionInput, *, expected_catalog_sha256: str = ...) -> Union[DecisionResult, CatalogIntegrityFailed]: ...",
        "@overload",
        f"def decide({receiver}input: InspectInput, *, expected_catalog_sha256: str = ...) -> ResponseDecisionResult: ...",
    ]


def provider_stubs(operations):
    aliases = []
    providers = {}
    for name, binding in operations.items():
        provider, method = name.split(".")
        methods = providers.setdefault(provider, [])
        if name == "authorizeNet.status":
            methods.append("def status(self, body: CodeInput) -> LookupResult: ...")
            continue

        fields = [*binding["primary"], *binding.get("extra", [])]
        alias = f"_{type_name(provider)}{type_name(method)}Field"
        aliases.append(f"{alias} = {literal(fields)}")
        repeated = name == "paypal.order" or any("[]" in field for field in fields)
        result = "ProviderResult" if repeated else "LookupResult"
        body = "str" if binding.get("format") == "elavon" else "_Body"
        if name == "plaid.authError":
            body = "_PlaidInput"
        methods.append(f"def {snake_case(method)}(self, body: {body}, *, "
                       f"field: {alias} = ..., index: int = ...) -> {result}: ...")

    blocks = [*aliases]
    for name, methods in providers.items():
        blocks.append("\n".join([f"class _{type_name(name)}:", *("    " + method for method in methods)]))
    namespace = ["class _Decline:"]
    namespace.extend(f"    {snake_case(name)}: _{type_name(name)}" for name in providers)
    namespace.extend([
        *("    " + line for line in decide_overloads("self, ")),
        "    def inspect(self, request: Optional[InspectInput] = ..., *, expected_catalog_sha256: str = ...) -> InspectionResult: ...",
        "    def inspect_many(self, items: object, *, expected_catalog_sha256: str = ...) -> Union[List[InspectionResult], InvalidInput, CatalogIntegrityFailed]: ...",
        "    def detect_and_inspect(self, input: object, *, expected_catalog_sha256: str = ...) -> DetectionResult: ...",
        "    def customer_text(self, input: Optional[InspectInput] = ...) -> Optional[str]: ...",
    ])
    blocks.append("\n".join(namespace))
    return "\n\n".join(blocks)


def render(schema, operations, decisions):
    header = "# Generated by scripts/build_types.py.\n"
    types = (header + "from typing import Dict, List, Literal, NoReturn, Optional, TypedDict, Union, final\n\n\n"
             + catalog_types(schema, decisions) + "\n\n\n" + RESULTS + "\n\n\n" + inspection_input(operations) + "\n")
    stub = (header + "from types import TracebackType\n"
            "from typing import List, Literal, Mapping, Optional, Protocol, Union, overload\n"
            "from plaid.core.api_error import ApiError as _SdkApiError  # type: ignore[import-not-found,unused-ignore]\n"
            "from plaid.types.plaid_error import PlaidError as _SdkPlaidError  # type: ignore[import-not-found,unused-ignore]\n"
            "from ._types import (\n"
            "    CatalogIntegrityFailed, CodeInput, DecisionInput, DecisionInvalid, DecisionResult, DetectionResult, InspectionResult, InspectInput, InvalidInput, LookupInput,\n"
            "    LookupResult, ProcessorProfile, ProviderResult, ResponseDecisionResult,\n"
            ")\n\n"
            "_Body = Union[str, Mapping[str, object]]\n\n"
            + PLAID_INPUT + "\n"
            + "\n".join(decide_overloads()) + "\n"
            "def lookup(input: Optional[LookupInput] = ..., *, expected_catalog_sha256: str = ...) -> LookupResult: ...\n"
            "def inspect(input: Optional[InspectInput] = ..., *, expected_catalog_sha256: str = ...) -> InspectionResult: ...\n"
            "def inspect_many(items: object, *, expected_catalog_sha256: str = ...) -> Union[List[InspectionResult], InvalidInput, CatalogIntegrityFailed]: ...\n"
            "def detect_and_inspect(input: object, *, expected_catalog_sha256: str = ...) -> DetectionResult: ...\n"
            "def customer_text(input: Optional[InspectInput] = ...) -> Optional[str]: ...\n"
            "def processors(*, expected_catalog_sha256: str = ...) -> Union[List[ProcessorProfile], CatalogIntegrityFailed]: ...\n\n"
            + provider_stubs(operations) + "\n\ndecline: _Decline\n")
    directory = "clients/python/decline/"
    return {directory + "_types.py": types, directory + "__init__.pyi": stub, directory + "py.typed": ""}
