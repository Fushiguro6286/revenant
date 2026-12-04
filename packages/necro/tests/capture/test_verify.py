"""Tests for necro.capture.verify (CAP-3.4).

The verifier scans files for unredacted secret patterns, prints
``<file>:<line>: unredacted <TYPE> detected`` for each violation, and exits
non-zero when violations are found.
"""

from __future__ import annotations

import json
import string
import tempfile
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st
from necro.capture.verify import collect_paths, scan_file, verify

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _write(path: Path, lines: list[str]) -> None:
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _tmp_file(suffix: str = ".jsonl") -> Path:
    """Return a fresh temporary file path (not yet written)."""
    import tempfile as _tf

    fd, name = _tf.mkstemp(suffix=suffix)
    import os

    os.close(fd)
    return Path(name)


# ---------------------------------------------------------------------------
# Unit: scan_file
# ---------------------------------------------------------------------------


class TestScanFile:
    def test_clean_file_has_no_violations(self) -> None:
        """A file with only placeholder strings and benign text produces no violations."""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".jsonl", delete=False, encoding="utf-8"
        ) as f:
            f.write('{"status": "ok", "device": "<SERIAL_1>", "token": "<TOKEN_1>"}\n')
            path = Path(f.name)

        try:
            assert scan_file(path) == []
        finally:
            path.unlink(missing_ok=True)

    def test_bearer_token_in_header_is_flagged(self) -> None:
        """A line containing a raw high-entropy bearer token is flagged as TOKEN."""
        # Long enough and high-entropy: mixed upper/lower/digit characters.

        raw_token = (string.ascii_uppercase + string.ascii_lowercase + string.digits)[:32]

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            f.write(json.dumps({"Authorization": f"Bearer {raw_token}"}) + "\n")
            path = Path(f.name)

        try:
            violations = scan_file(path)
            types = [t for _, t, _ in violations]
            assert "TOKEN" in types, f"expected TOKEN violation, got: {violations}"
        finally:
            path.unlink(missing_ok=True)

    def test_email_address_is_flagged(self) -> None:
        """A line containing a bare email address is flagged as EMAIL."""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            f.write(json.dumps({"user": "alice@example.com"}) + "\n")
            path = Path(f.name)

        try:
            violations = scan_file(path)
            types = [t for _, t, _ in violations]
            assert "EMAIL" in types, f"expected EMAIL violation, got: {violations}"
        finally:
            path.unlink(missing_ok=True)

    def test_mac_address_is_flagged(self) -> None:
        """A line containing a bare MAC address is flagged as MAC."""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            f.write(json.dumps({"mac": "aa:bb:cc:dd:ee:ff"}) + "\n")
            path = Path(f.name)

        try:
            violations = scan_file(path)
            types = [t for _, t, _ in violations]
            assert "MAC" in types, f"expected MAC violation, got: {violations}"
        finally:
            path.unlink(missing_ok=True)

    def test_location_is_flagged(self) -> None:
        """A line containing a precise lat/lon is flagged as LOCATION."""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            f.write(json.dumps({"lat": "37.12345", "lon": "-122.98765"}) + "\n")
            path = Path(f.name)

        try:
            violations = scan_file(path)
            types = [t for _, t, _ in violations]
            assert "LOCATION" in types, f"expected LOCATION violation, got: {violations}"
        finally:
            path.unlink(missing_ok=True)

    def test_placeholder_strings_do_not_trigger_false_positive(self) -> None:
        """Placeholder tokens like <TOKEN_1>, <EMAIL_2> must not be flagged."""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            f.write(
                json.dumps(
                    {
                        "auth": "<TOKEN_1>",
                        "user": "<EMAIL_1>",
                        "mac": "<MAC_1>",
                        "serial": "<SERIAL_3>",
                        "loc": "<LOCATION_1>",
                    }
                )
                + "\n"
            )
            path = Path(f.name)

        try:
            violations = scan_file(path)
            assert violations == [], f"placeholder strings must not be flagged: {violations}"
        finally:
            path.unlink(missing_ok=True)

    def test_violation_reports_correct_line_number(self) -> None:
        """The reported line number must match the physical line of the secret."""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".jsonl", delete=False, encoding="utf-8"
        ) as f:
            # line 1: clean
            # line 2: clean
            # line 3: contains an email
            f.write('{"status": "ok"}\n')
            f.write('{"device": "<SERIAL_1>"}\n')
            f.write('{"user": "bob@example.org"}\n')
            path = Path(f.name)

        try:
            violations = scan_file(path)
            assert len(violations) >= 1
            line_numbers = [lineno for lineno, _, _ in violations]
            assert 3 in line_numbers, f"expected violation on line 3, got {line_numbers}"
        finally:
            path.unlink(missing_ok=True)

    def test_violation_on_first_line_reports_line_1(self) -> None:
        """A secret on the very first line must be reported as line 1."""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            f.write('{"user": "carol@example.net"}\n')
            path = Path(f.name)

        try:
            violations = scan_file(path)
            assert any(lineno == 1 for lineno, _, _ in violations), (
                f"expected line 1 violation, got: {violations}"
            )
        finally:
            path.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# Unit: collect_paths
# ---------------------------------------------------------------------------


class TestCollectPaths:
    def test_directory_collects_matching_files(self, tmp_path: Path) -> None:
        """collect_paths expands a directory into matching *.json / *.jsonl files."""
        (tmp_path / "a.json").write_text("{}", encoding="utf-8")
        (tmp_path / "b.jsonl").write_text("{}", encoding="utf-8")
        (tmp_path / "c.rvc.jsonl").write_text("{}", encoding="utf-8")
        (tmp_path / "ignore.txt").write_text("x", encoding="utf-8")

        found = collect_paths([tmp_path])
        names = {p.name for p in found}
        assert "a.json" in names
        assert "b.jsonl" in names
        assert "c.rvc.jsonl" in names
        assert "ignore.txt" not in names

    def test_file_path_included_as_is(self, tmp_path: Path) -> None:
        """A plain file path is included regardless of extension."""
        f = tmp_path / "data.txt"
        f.write_text("hello", encoding="utf-8")
        assert f in collect_paths([f])


# ---------------------------------------------------------------------------
# Integration: verify()
# ---------------------------------------------------------------------------


class TestVerify:
    def test_clean_capture_returns_zero_violations(self, tmp_path: Path) -> None:
        """verify() returns 0 for files that contain only placeholders."""
        f = tmp_path / "clean.rvc.jsonl"
        f.write_text(
            json.dumps({"auth": "<TOKEN_1>", "serial": "<SERIAL_1>"}) + "\n",
            encoding="utf-8",
        )
        assert verify([tmp_path], print_output=False) == 0

    def test_bearer_token_in_file_returns_nonzero(self, tmp_path: Path) -> None:
        """verify() returns > 0 when a raw bearer token is present."""

        raw_token = (string.ascii_uppercase + string.ascii_lowercase + string.digits)[:32]
        f = tmp_path / "dirty.json"
        f.write_text(
            json.dumps({"Authorization": f"Bearer {raw_token}"}) + "\n",
            encoding="utf-8",
        )
        assert verify([tmp_path], print_output=False) > 0

    def test_email_in_file_returns_nonzero(self, tmp_path: Path) -> None:
        """verify() returns > 0 when a raw email address is present."""
        f = tmp_path / "dirty.jsonl"
        f.write_text(
            json.dumps({"user": "dave@example.com"}) + "\n",
            encoding="utf-8",
        )
        assert verify([tmp_path], print_output=False) > 0

    def test_violation_message_contains_file_and_line(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """verify() prints '<file>:<line>: unredacted <TYPE> detected' for each violation."""
        f = tmp_path / "flagged.json"
        f.write_text(
            '{"user": "eve@example.org"}\n',
            encoding="utf-8",
        )
        verify([tmp_path], print_output=True)
        out = capsys.readouterr().out
        assert str(f) in out
        assert ":1:" in out
        assert "EMAIL" in out

    def test_placeholder_in_file_produces_no_violations(self, tmp_path: Path) -> None:
        """verify() produces 0 violations for a file containing only placeholder strings."""
        f = tmp_path / "placeholders.json"
        f.write_text(
            json.dumps(
                {
                    "token": "<TOKEN_1>",
                    "email": "<EMAIL_1>",
                    "mac": "<MAC_2>",
                    "serial": "<SERIAL_1>",
                }
            )
            + "\n",
            encoding="utf-8",
        )
        assert verify([f], print_output=False) == 0

    def test_summary_line_counts_files_scanned(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """verify() prints a summary with the number of files scanned."""
        (tmp_path / "a.json").write_text("{}", encoding="utf-8")
        (tmp_path / "b.json").write_text("{}", encoding="utf-8")
        verify([tmp_path], print_output=True)
        out = capsys.readouterr().out
        assert "2 file(s)" in out or "Scanned 2" in out

    def test_exit_code_zero_on_clean_directory(self, tmp_path: Path) -> None:
        """verify() returns 0 for a directory with no violations."""
        (tmp_path / "ok.json").write_text('{"x": 1}\n', encoding="utf-8")
        assert verify([tmp_path], print_output=False) == 0

    def test_exit_code_nonzero_on_violation(self, tmp_path: Path) -> None:
        """verify() returns a positive integer when at least one violation is found."""
        (tmp_path / "bad.json").write_text('{"email": "frank@example.net"}\n', encoding="utf-8")
        result = verify([tmp_path], print_output=False)
        assert result > 0


# ---------------------------------------------------------------------------
# CAP-3.4: false-positive guards, key-based secrets, CLI exit codes
# ---------------------------------------------------------------------------


class TestFalsePositives:
    def test_timestamps_versions_and_sha256_are_not_flagged(self, tmp_path: Path) -> None:
        """Timestamps, semver and *_sha256 header hashes are not secrets."""
        f = tmp_path / "ok.rvc.jsonl"
        f.write_text(
            json.dumps(
                {
                    "started_at": "2026-11-24T10:00:00.120Z",
                    "fw": "1.4.2",
                    "redaction_map_sha256": "3b7e0c1f9a2d4e5b8c6a1f0e9d8c7b6a"
                    "5f4e3d2c1b0a9f8e7d6c5b4a3f2e1d0c",
                    "peer": "api.ghostcorp.example:80",
                    "brightness": 0.91372,
                }
            )
            + "\n",
            encoding="utf-8",
        )
        assert scan_file(f) == []

    def test_example_tld_email_is_not_flagged(self, tmp_path: Path) -> None:
        """Addresses on the reserved .example TLD are not real secrets."""
        f = tmp_path / "ok.json"
        f.write_text('{"contact": "support@ghostcorp.example"}\n', encoding="utf-8")
        assert scan_file(f) == []


class TestKeyedSecrets:
    @pytest.mark.parametrize("key", ["password", "token", "api_key", "ssid", "psk", "serial"])
    def test_raw_value_under_secret_key_is_flagged(self, tmp_path: Path, key: str) -> None:
        """A non-placeholder string under a secret-bearing key is flagged."""
        f = tmp_path / "bad.json"
        f.write_text(json.dumps({key: "hunter2"}) + "\n", encoding="utf-8")
        assert any(t == "SECRET" for _, t, _ in scan_file(f))

    def test_placeholder_under_secret_key_is_clean(self, tmp_path: Path) -> None:
        """Placeholders under secret-bearing keys pass."""
        f = tmp_path / "ok.json"
        f.write_text('{"password": "<PASSWORD_1>", "ssid": "<SSID_2>"}\n', encoding="utf-8")
        assert scan_file(f) == []


class TestFollowUpGaps:
    """Gaps found by planting secrets (CAP-3.4, GRD-4)."""

    def test_compact_json_coordinates_are_flagged(self, tmp_path: Path) -> None:
        """Coordinates directly after ':' (compact JSON) are flagged as LOCATION."""
        f = tmp_path / "bad.json"
        f.write_text('{"lat":51.5072}\n', encoding="utf-8")
        assert any(t == "LOCATION" for _, t, _ in scan_file(f))

    def test_timestamps_on_location_lines_are_not_flagged(self, tmp_path: Path) -> None:
        """Clock times with fractional seconds are not coordinates."""
        f = tmp_path / "ok.json"
        f.write_text(
            '{"location_seen":"12:30:45.123","geo_at":"2026-01-02T12:30:45.123Z",'
            '"coord_ts":"30:45.123"}\n',
            encoding="utf-8",
        )
        assert scan_file(f) == []

    def test_header_keys_require_placeholder_values(self, tmp_path: Path) -> None:
        """Header keys (any case) must hold placeholders; 'Bearer <TOKEN_n>' is allowed."""
        keys = ["authorization", "Cookie", "SET-COOKIE", "X-Auth", "x-api-key"]
        missed = []
        for key in keys:
            f = tmp_path / "bad.json"
            f.write_text(json.dumps({key: "hunter2"}) + "\n", encoding="utf-8")
            if not any(t == "SECRET" for _, t, _ in scan_file(f)):
                missed.append(key)
        assert missed == []
        ok = tmp_path / "ok.json"
        ok.write_text(
            '{"Authorization": "Bearer <TOKEN_1>", "cookie": "<TOKEN_2>", '
            '"x-api-key": "<APIKEY_1>"}\n',
            encoding="utf-8",
        )
        assert scan_file(ok) == []

    def test_bearer_with_non_placeholder_value_is_flagged(self, tmp_path: Path) -> None:
        """Any 'Bearer <value>' that is not a placeholder is flagged, even a short-segment JWT."""
        f = tmp_path / "bad.json"
        f.write_text('{"note": "Bearer eyJhbGci.eyJzdWIi.c2ln"}\n', encoding="utf-8")
        assert any(t == "TOKEN" for _, t, _ in scan_file(f))
        ok = tmp_path / "ok.json"
        ok.write_text('{"note": "Bearer <TOKEN_3>"}\n', encoding="utf-8")
        assert scan_file(ok) == []


class TestCli:
    def test_main_exit_codes(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        """main() returns 0 when clean, 1 on findings naming file:line, 2 without args."""
        from necro.capture.verify import main

        clean = tmp_path / "clean.json"
        clean.write_text('{"a": 1}\n', encoding="utf-8")
        assert main([str(clean)]) == 0
        bad = tmp_path / "bad.json"
        bad.write_text('{"a": 1}\n{"u": "x@y.org"}\n', encoding="utf-8")
        assert main([str(bad)]) == 1
        assert f"{bad}:2:" in capsys.readouterr().out
        assert main([]) == 2

    def test_directory_scan_does_not_double_count_files(self, tmp_path: Path) -> None:
        """A *.rvc.jsonl file matched by two globs is scanned once."""
        (tmp_path / "x.rvc.jsonl").write_text("{}\n", encoding="utf-8")
        assert len(collect_paths([tmp_path])) == 1


@pytest.mark.prop("PROP-CAP-3")
@given(
    n=st.integers(min_value=1, max_value=9),
)
def test_placeholder_values_never_flagged(n: int) -> None:
    """For any typed placeholder under any secret key, the verifier reports nothing."""
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "p.json"
        f.write_text(
            json.dumps({"token": f"<TOKEN_{n}>", "serial": f"<SERIAL_{n}>", "note": "x"}) + "\n",
            encoding="utf-8",
        )
        assert scan_file(f) == []


@pytest.mark.prop("PROP-CAP-3")
def test_field_name_mapping_is_not_a_secret_but_a_real_value_still_is() -> None:
    """A Grave Model ``param_map`` such as {"serial": "serial"} names a field, not a serial."""
    from necro.capture.verify import scan_text

    assert scan_text('{"param_map": {"serial": "serial"}}') == []
    assert scan_text('{"param_map": {"serial": "SN12345678"}}') != []
    assert scan_text('{"serial": "token"}') != []
