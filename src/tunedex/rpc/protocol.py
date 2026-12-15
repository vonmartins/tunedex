"""JSON-RPC 2.0 messages, error codes and the mapping of tunedex errors to them."""

from tunedex.errors import error_code
from tunedex.model.unmapped import JSONValue
from tunedex.planning import ApplyFailedError

PROTOCOL_VERSION = "1.12.0"
"""The protocol version: a new minor version adds, a new major version changes or removes."""

# Standard JSON-RPC codes.
PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603
# tunedex codes.
OPERATION_FAILED = -32001
HANDSHAKE_REQUIRED = -32002
UNSUPPORTED_PROTOCOL = -32003
CANCELLED = -32800  # as in the Language Server Protocol


class RpcError(Exception):
    """A JSON-RPC error to send as the response to a request."""

    def __init__(self, code: int, message: str, data: JSONValue = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data

    def to_json(self) -> dict[str, JSONValue]:
        error: dict[str, JSONValue] = {"code": self.code, "message": self.message}
        if self.data is not None:
            error["data"] = self.data
        return error


def failure(code: str, message: str, **details: JSONValue) -> RpcError:
    """An operation that failed in a way the user can act on, with the CLI's error code."""
    return RpcError(OPERATION_FAILED, message, {"code": code, "message": message, **details})


def expected_failure(error: Exception) -> RpcError:
    """The response to an expected tunedex error, with the same data as the CLI's JSON error."""
    if isinstance(error, ApplyFailedError):
        return failure(
            "apply_failed",
            str(error),
            target=error.target,
            snapshot=error.snapshot,
            restored=error.restored,
        )
    return failure(error_code(error), str(error))


def response(request_id: JSONValue, result: JSONValue) -> dict[str, JSONValue]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def error_response(request_id: JSONValue, error: RpcError) -> dict[str, JSONValue]:
    return {"jsonrpc": "2.0", "id": request_id, "error": error.to_json()}


def notification(method: str, params: dict[str, JSONValue]) -> dict[str, JSONValue]:
    return {"jsonrpc": "2.0", "method": method, "params": params}
