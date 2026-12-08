"""Strict Origin normalization: scheme, host, effective port and syntax."""

from __future__ import annotations

import pytest

from app.origin import (
    Origin,
    canonical_origin,
    normalize_origin,
    origin_matches,
    request_origin,
)


def test_default_ports_and_case_are_normalized() -> None:
    assert normalize_origin("http://Example.COM") == Origin("http", "example.com", 80)
    assert normalize_origin("http://example.com:80") == Origin(
        "http", "example.com", 80
    )
    assert normalize_origin("https://example.com:443") == Origin(
        "https", "example.com", 443
    )
    assert normalize_origin("https://example.com:8443") == Origin(
        "https", "example.com", 8443
    )


@pytest.mark.parametrize(
    "value",
    [
        "http://example.com/",
        "http://example.com/path",
        "http://example.com?query=1",
        "http://example.com#fragment",
        "http://user@example.com",
        "http://user:pass@example.com",
        "http://example.com:0",
        "http://example.com:65536",
        "http://example.com:notaport",
        "null",
        "",
        "http://a.example, http://b.example",
    ],
)
def test_malformed_origins_are_rejected(value: str) -> None:
    assert normalize_origin(value) is None


def test_ws_schemes_are_optional_but_normalized() -> None:
    assert normalize_origin("ws://example.com") == Origin("http", "example.com", 80)
    assert normalize_origin("wss://example.com") == Origin(
        "https", "example.com", 443
    )
    assert normalize_origin("ws://example.com", allow_ws=False) is None
    assert normalize_origin("wss://example.com", allow_ws=False) is None


def test_same_host_different_scheme_is_not_same_origin() -> None:
    assert not origin_matches(
        "https://example.com", scheme="http", host_header="example.com"
    )
    assert not origin_matches(
        "http://example.com", scheme="https", host_header="example.com"
    )


def test_default_port_equivalence_and_ws_mapping() -> None:
    assert origin_matches(
        "http://example.com:80", scheme="http", host_header="example.com"
    )
    assert origin_matches(
        "https://example.com:443", scheme="https", host_header="example.com"
    )
    assert origin_matches("http://example.com", scheme="ws", host_header="example.com")
    assert origin_matches(
        "https://example.com", scheme="wss", host_header="example.com"
    )
    assert not origin_matches(
        "http://example.com", scheme="wss", host_header="example.com"
    )


def test_request_host_header_is_parsed_strictly() -> None:
    assert request_origin("http", "example.com:80") == Origin(
        "http", "example.com", 80
    )
    assert request_origin("ws", "example.com") == Origin("http", "example.com", 80)
    assert request_origin("wss", "example.com") == Origin(
        "https", "example.com", 443
    )
    assert request_origin("http", "user@example.com") is None
    assert request_origin("http", "example.com/path") is None
    assert request_origin("http", "example.com?x=1") is None
    assert request_origin("ftp", "example.com") is None


def test_canonical_origin_omits_the_default_port() -> None:
    assert canonical_origin(Origin("http", "example.com", 80)) == "http://example.com"
    assert (
        canonical_origin(Origin("https", "example.com", 8443))
        == "https://example.com:8443"
    )
    assert canonical_origin(Origin("http", "::1", 80)) == "http://[::1]"
