"""Offline unit coverage for the optional ADP Hub provider."""

from __future__ import annotations

import sys
import types

from openjarvis.evals.datasets.adp import HF_MAX_RETRIES, ADPDataset


def test_adp_uses_bounded_download_config_and_parses_local_stream(monkeypatch):
    observed = {}

    class DownloadConfig:
        def __init__(self, *, max_retries):
            observed["retries"] = max_retries

    def load_dataset(*_args, **kwargs):
        observed["download_config"] = kwargs["download_config"]
        return iter(
            [
                {
                    "id": "local-1",
                    "content": [
                        {"source": "user", "content": "solve this"},
                        {"class_": "message_action", "content": "solution"},
                    ],
                    "details": {"fixture": True},
                }
            ]
        )

    monkeypatch.setitem(
        sys.modules,
        "datasets",
        types.SimpleNamespace(DownloadConfig=DownloadConfig, load_dataset=load_dataset),
    )
    dataset = ADPDataset()
    dataset.load(max_samples=1)
    records = list(dataset.iter_records())

    assert observed["retries"] == HF_MAX_RETRIES == 1
    assert len(records) == 1
    assert records[0].record_id == "local-1"
    assert records[0].problem == "solve this"
