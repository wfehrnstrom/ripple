from unittest.mock import MagicMock

import pytest
import requests

from tidal.api_client import ApiClient
from tidal.exceptions import AuthenticationRequiredException

from ripple.gateways import tidal_gateway
from ripple.gateways.tidal_gateway import TidalGateway
from ripple.models.track import Track


class ReachedNetwork(Exception):
    """Raised in place of a real HTTP call, so tests can tell a request got past the gateway."""


def _token_response(ok):
    response = MagicMock(spec=requests.Response)
    response.ok = ok
    if ok:
        response.json.return_value = {"access_token": "fake-token", "expires_in": 3600}
    else:
        response.status_code = 401
        response.text = '{"error": "invalid_client"}'
        response.raise_for_status.side_effect = requests.HTTPError("401 Unauthorized")
    return response


@pytest.fixture
def token_path(tmp_path, monkeypatch):
    """Point the token cache at an empty temp dir, so no cached token exists and the real one is never touched."""
    path = tmp_path / "token.json"
    monkeypatch.setattr(TidalGateway, "cached_token_path", path)
    return path


@pytest.fixture
def network(monkeypatch):
    """Stub out credentials and every network boundary the gateway can reach."""
    monkeypatch.setattr(
        TidalGateway, "client_credentials", lambda self, path=None: ("id", "secret")
    )
    post = MagicMock()
    monkeypatch.setattr(tidal_gateway.requests, "post", post)
    call_api = MagicMock(side_effect=ReachedNetwork)
    monkeypatch.setattr(ApiClient, "call_api", call_api)
    return post, call_api


# Every public TidalGateway entry point that talks to the TIDAL API, with and without backoff.
PUBLIC_LOOKUPS = [
    pytest.param(lambda g: g.lookup_ids(["1"], backoff=False), id="lookup_ids"),
    pytest.param(lambda g: g.lookup_ids(["1"], backoff=True), id="lookup_ids-backoff"),
    pytest.param(lambda g: g.lookup_id("1", backoff=False), id="lookup_id"),
    pytest.param(lambda g: g.lookup_id("1", backoff=True), id="lookup_id-backoff"),
    pytest.param(
        lambda g: g.lookup_track(Track("song", "artist"), backoff=False),
        id="lookup_track",
    ),
    pytest.param(
        lambda g: g.lookup_track(Track("song", "artist"), backoff=True),
        id="lookup_track-backoff",
    ),
]


@pytest.fixture
def unauthenticated_gateway(token_path, network):
    post, _ = network
    post.return_value = _token_response(ok=False)
    return TidalGateway()


@pytest.mark.parametrize("lookup", PUBLIC_LOOKUPS)
def test_successful_auth_lets_lookups_through(token_path, network, lookup):
    """Control case: with a valid token, lookups reach the network."""
    post, call_api = network
    post.return_value = _token_response(ok=True)

    gateway = TidalGateway()

    with pytest.raises(ReachedNetwork):
        lookup(gateway)
    call_api.assert_called_once()


def test_failed_auth_does_not_raise_on_construction(unauthenticated_gateway):
    assert unauthenticated_gateway is not None


def test_failed_auth_does_not_cache_token(unauthenticated_gateway, token_path):
    assert not token_path.exists()


@pytest.mark.parametrize("lookup", PUBLIC_LOOKUPS)
def test_failed_auth_fails_lookups(unauthenticated_gateway, network, lookup):
    """No lookup reaches the network, and none hides the failure (e.g. by returning no results)."""
    _, call_api = network

    with pytest.raises(AuthenticationRequiredException):
        lookup(unauthenticated_gateway)
    call_api.assert_not_called()

@pytest.mark.parametrize("lookup", PUBLIC_LOOKUPS)
def test_failed_auth_fails_every_subsequent_lookup(unauthenticated_gateway, network, lookup):
    """Failure is sticky: it doesn't recover or let a later lookup slip through."""
    _, call_api = network

    for _ in range(3):
        with pytest.raises(AuthenticationRequiredException):
            lookup(unauthenticated_gateway)
    call_api.assert_not_called()


@pytest.mark.parametrize("lookup", PUBLIC_LOOKUPS)
def test_failed_auth_from_connection_error_fails_lookups(token_path, network, lookup):
    """Not reaching the auth server at all counts as failing to authenticate."""
    post, call_api = network
    post.side_effect = requests.ConnectionError("auth.tidal.com unreachable")

    gateway = TidalGateway()

    with pytest.raises(AuthenticationRequiredException):
        lookup(gateway)
    call_api.assert_not_called()
