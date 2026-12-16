"""Collecte réelle d'un petit paquet ESEF (#50) — marqué `network`."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

from obole.data import esef, ixbrl

pytestmark = pytest.mark.network


def test_real_small_package_download_and_parse():
    try:
        records = esef.search_filings("CS.PA")
    except esef.EsefHttpError as exc:
        if exc.retryable or exc.status is None:
            pytest.skip(f"réseau indisponible : {exc}")
        raise
    record = next(
        (row for row in records if row["file_id"] == "FC136476873_20230321.zip"),
        None,
    )
    if record is None:
        pytest.skip("dépôt de référence absent de la source")

    fd, tmp_path = tempfile.mkstemp(suffix=".zip")
    os.close(fd)
    try:
        try:
            downloaded = esef.download_filing(record["url"], tmp_path)
        except esef.EsefHttpError as exc:
            if exc.retryable or exc.status is None:
                pytest.skip(f"réseau indisponible : {exc}")
            raise
        assert downloaded > 0
        with open(tmp_path, "rb") as stream:
            parsed = ixbrl.parse_source(stream)
        assert parsed.status == "ok"
        assert parsed.period_end == "2022-12-31"
        assert parsed.fact_count > 100
    finally:
        Path(tmp_path).unlink(missing_ok=True)
