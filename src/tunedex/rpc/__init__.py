"""``tunedex rpc``: JSON-RPC 2.0 over standard input and output, for apps.

One JSON message per line. See the developer guide for the protocol.
"""

from tunedex.rpc.protocol import PROTOCOL_VERSION
from tunedex.rpc.server import Server, serve

__all__ = ["PROTOCOL_VERSION", "Server", "serve"]
