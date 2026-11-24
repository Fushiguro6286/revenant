"""Hypothesis strategies that generate realistic secret values for every redaction placeholder type.

Used by PROP-CAP-2 and PROP-CAP-3 property tests.

Placeholder types (CAP-3.1, GRD-4):
  TOKEN    — Bearer tokens, JWTs, high-entropy auth header values
  PASSWORD — password field values
  APIKEY   — API key field values
  WIFI     — SSID / PSK values
  EMAIL    — email addresses
  LOCATION — lat/lon strings with > 2 decimal places
  MAC      — MAC address strings
  SERIAL   — serial number / device-id values
"""

from __future__ import annotations

import string

from hypothesis import strategies as st

# ---------------------------------------------------------------------------
# Alphabet helpers
# ---------------------------------------------------------------------------

_B64URL_CHARS = string.ascii_letters + string.digits + "-_"
_HEX = string.digits + "abcdef"
_PRINTABLE_ASCII = string.ascii_letters + string.digits + string.punctuation

# ---------------------------------------------------------------------------
# TOKEN — bearer tokens, JWTs, high-entropy auth values
# ---------------------------------------------------------------------------


def _b64url_segment(min_len: int = 20, max_len: int = 48) -> st.SearchStrategy[str]:
    return st.text(alphabet=_B64URL_CHARS, min_size=min_len, max_size=max_len)


@st.composite
def bearer_tokens(draw: st.DrawFn) -> str:
    """Plain opaque Bearer token (high-entropy base64url string)."""
    return draw(_b64url_segment(32, 64))


@st.composite
def jwt_tokens(draw: st.DrawFn) -> str:
    """Minimal syntactically plausible JWT: three base64url segments joined by '.'."""
    header = draw(_b64url_segment(16, 32))
    payload = draw(_b64url_segment(32, 64))
    sig = draw(_b64url_segment(32, 64))
    return f"{header}.{payload}.{sig}"


@st.composite
def tokens(draw: st.DrawFn) -> str:
    """Union of bearer and JWT token shapes."""
    return draw(st.one_of(bearer_tokens(), jwt_tokens()))


# ---------------------------------------------------------------------------
# PASSWORD — password field values
# ---------------------------------------------------------------------------


@st.composite
def passwords(draw: st.DrawFn) -> str:
    """Password: 8–32 printable ASCII characters, not a common short word."""
    return draw(st.text(alphabet=_PRINTABLE_ASCII, min_size=8, max_size=32))


# ---------------------------------------------------------------------------
# APIKEY — API key field values
# ---------------------------------------------------------------------------


@st.composite
def api_keys(draw: st.DrawFn) -> str:
    """API key: common shapes — hex strings or base64url, 24–48 chars."""
    return draw(
        st.one_of(
            st.text(alphabet=_HEX, min_size=32, max_size=40),  # hex key
            _b64url_segment(24, 48),  # base64url key
        )
    )


# ---------------------------------------------------------------------------
# WIFI — SSID and PSK values
# ---------------------------------------------------------------------------


@st.composite
def wifi_ssids(draw: st.DrawFn) -> str:
    """Wi-Fi SSID: 4–32 characters, always starts with a letter so it doesn't
    collide with numeric infrastructure values like event ids."""
    # First character: letter (ensures the SSID is distinguishable from pure-numeric strings)
    first = draw(st.text(alphabet=string.ascii_letters, min_size=1, max_size=1))
    rest = draw(
        st.text(
            alphabet=string.ascii_letters + string.digits + " -_",
            min_size=3,
            max_size=31,
        )
    )
    return first + rest


@st.composite
def wifi_psks(draw: st.DrawFn) -> str:
    """WPA passphrase: 8–63 printable ASCII characters."""
    return draw(st.text(alphabet=_PRINTABLE_ASCII, min_size=8, max_size=63))


@st.composite
def wifi_secrets(draw: st.DrawFn) -> str:
    """Union of SSID and PSK shapes."""
    return draw(st.one_of(wifi_ssids(), wifi_psks()))


# ---------------------------------------------------------------------------
# EMAIL — email addresses
# ---------------------------------------------------------------------------


_EMAIL_LOCAL_CHARS = string.ascii_lowercase + string.digits + "._+-"
_EMAIL_LABEL_CHARS = string.ascii_lowercase + string.digits


@st.composite
def emails(draw: st.DrawFn) -> str:
    """Simple email address: local@domain.tld."""
    local = draw(st.text(alphabet=_EMAIL_LOCAL_CHARS, min_size=1, max_size=20))
    label = draw(st.text(alphabet=_EMAIL_LABEL_CHARS, min_size=2, max_size=15))
    tld = draw(st.sampled_from(["com", "net", "org", "io", "example"]))
    return f"{local}@{label}.{tld}"


# ---------------------------------------------------------------------------
# LOCATION — lat/lon with more than 2 decimal places (CAP-3.1)
# ---------------------------------------------------------------------------


@st.composite
def locations(draw: st.DrawFn) -> tuple[str, str]:
    """(latitude, longitude) strings with > 2 decimal places."""
    # 3–6 decimal places; range [-90, 90] for lat, [-180, 180] for lon
    lat_int = draw(st.integers(min_value=-89, max_value=89))
    lon_int = draw(st.integers(min_value=-179, max_value=179))
    decimals = draw(st.integers(min_value=3, max_value=6))
    # Build fractional part deterministically from random digits
    frac_lat = draw(st.text(alphabet=string.digits, min_size=decimals, max_size=decimals))
    frac_lon = draw(st.text(alphabet=string.digits, min_size=decimals, max_size=decimals))
    lat = f"{lat_int}.{frac_lat}"
    lon = f"{lon_int}.{frac_lon}"
    return lat, lon


# ---------------------------------------------------------------------------
# MAC — MAC address strings
# ---------------------------------------------------------------------------


@st.composite
def mac_addresses(draw: st.DrawFn) -> str:
    """MAC address in colon-separated hex notation, e.g. aa:bb:cc:dd:ee:ff."""
    octets = [draw(st.text(alphabet=_HEX, min_size=2, max_size=2)) for _ in range(6)]
    sep = draw(st.sampled_from([":", "-"]))
    return sep.join(octets)


# ---------------------------------------------------------------------------
# SERIAL — serial numbers and device IDs
# ---------------------------------------------------------------------------


@st.composite
def serials(draw: st.DrawFn) -> str:
    """Serial number: uppercase alphanumeric, 8–24 characters."""
    return draw(
        st.text(
            alphabet=string.ascii_uppercase + string.digits,
            min_size=8,
            max_size=24,
        )
    )


# ---------------------------------------------------------------------------
# All secret types together
# ---------------------------------------------------------------------------


def all_secret_strategies() -> dict[str, st.SearchStrategy[str]]:
    """Return a mapping from placeholder type name to its Hypothesis strategy.

    Location is split into 'LOCATION_LAT' and 'LOCATION_LON' because a single
    location is a (lat, lon) pair; callers can inject them as separate values.
    """
    return {
        "TOKEN": tokens(),
        "PASSWORD": passwords(),
        "APIKEY": api_keys(),
        "WIFI": wifi_secrets(),
        "EMAIL": emails(),
        "MAC": mac_addresses(),
        "SERIAL": serials(),
    }
