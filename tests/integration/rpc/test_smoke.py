from support.rpc import Client


def test_status_of_a_new_home(client: Client) -> None:
    status = client.call("library.status")

    assert status["format"] == "tunedex-status"
    assert status["tracks"] == 0
