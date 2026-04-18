from __future__ import annotations

from app.models.quote import QuoteSnapshot


def test_compute_hash_ignores_snapshot_hash_value():
    base = {
        "meta": {
            "quote_no": "Q-202604-00001",
            "snapshot_hash": "placeholder",
        },
        "line_items": [{"sku": "CPU-1", "quantity": 1}],
    }

    variant = {
        "meta": {
            "quote_no": "Q-202604-00001",
            "snapshot_hash": "another-value",
        },
        "line_items": [{"sku": "CPU-1", "quantity": 1}],
    }

    assert QuoteSnapshot.compute_hash(base) == QuoteSnapshot.compute_hash(variant)


def test_verify_hash_accepts_embedded_snapshot_hash():
    configuration = {
        "meta": {
            "quote_no": "Q-202604-00001",
            "snapshot_hash": "",
        },
        "line_items": [{"sku": "RAM-1", "quantity": 2}],
    }
    snapshot_hash = QuoteSnapshot.compute_hash(configuration)
    configuration["meta"]["snapshot_hash"] = snapshot_hash

    dummy = type("DummySnapshot", (), {})()
    dummy.snapshot_hash = snapshot_hash
    dummy.configuration = configuration
    dummy.compute_hash = QuoteSnapshot.compute_hash

    assert QuoteSnapshot.verify_hash(dummy) is True
