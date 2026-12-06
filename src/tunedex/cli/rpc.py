"""``tunedex rpc``: serve the library to an app over standard input and output."""

import typer

from tunedex.cli._flow import home_of


def rpc(ctx: typer.Context) -> None:
    """Serve the library to an app: JSON-RPC 2.0, one message per line on stdin and stdout.

    Meant to be started by apps, such as a desktop app, not typed by people. It runs
    until standard input closes. Every write is a plan the app has confirmed. See the
    developer guide for the protocol.
    """
    from tunedex.rpc import serve

    raise typer.Exit(serve(home_of(ctx).path))
