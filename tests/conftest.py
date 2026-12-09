# SPDX-License-Identifier: EUPL-1.2
"""Közös tesztbeállítás."""
import pytest


@pytest.fixture(autouse=True)
def _szervezetlista_nelkul(monkeypatch, tmp_path):
    """Az adattár-építés tesztjei a saját, kitalált adatukkal dolgozzanak: a valódi szervezetlista ne keveredjen bele."""
    from pipeline import epites
    monkeypatch.setattr(epites, "SZERVEZETEK_FORRAS", tmp_path / "nincs-szervezetlista.json")
