from datetime import date

from fastapi.testclient import TestClient

from genie.api import create_app
from genie import safebite


def test_safebite_disabled_by_default(monkeypatch, tmp_path):
    monkeypatch.delenv("GENIE_SAFEBITE", raising=False)
    with TestClient(create_app(f"sqlite:///{tmp_path / 'db.sqlite'}")) as client:
        res = client.get("/api/safebite/demo")
        assert res.status_code == 200
        body = res.json()
        assert body["enabled"] is False
        assert body["label"] == "DEMO DATA"


def test_safebite_enabled_labels_and_no_record(monkeypatch, tmp_path):
    monkeypatch.setenv("GENIE_SAFEBITE", "1")
    with TestClient(create_app(f"sqlite:///{tmp_path / 'db.sqlite'}")) as client:
        res = client.get("/api/safebite/demo", params={"restaurant_id": "R999"})
        assert res.status_code == 200
        body = res.json()
        assert body["enabled"] is True
        assert body["label"] == "DEMO DATA"
        assert "no demo record found" in body["message"]


def test_safebite_active_suspension_and_decay_and_reinstatement():
    records = safebite.load_records("data/safebite_demo.csv")
    # R001 has active suspension
    suspended = safebite.evaluate_restaurant("R001", records, today=date(2026, 12, 27))
    assert suspended["excluded"] is True
    assert suspended["label"] == "DEMO DATA"

    # R002 resolved 2026-09-01 -> partial decay on 2026-12-27
    decayed = safebite.evaluate_restaurant("R002", records, today=date(2026, 12, 27))
    assert decayed["excluded"] is False
    assert 0.0 < decayed["penalty"] < 0.25
    assert decayed["status"] == "resolved_violation"

    # R003 resolved 2025-07-01 -> >365 days ago -> reinstated (penalty 0)
    reinstated = safebite.evaluate_restaurant("R003", records, today=date(2026, 12, 27))
    assert reinstated["excluded"] is False
    assert reinstated["penalty"] == 0.0
    assert reinstated["status"] == "reinstated"


def test_safebite_apply_demo_filter_excludes_suspended():
    records = safebite.load_records("data/safebite_demo.csv")
    rows = [
        {"restaurant": {"id": "R001"}},
        {"restaurant": {"id": "R002"}},
        {"restaurant": {"id": "R099"}},
    ]
    filtered = safebite.apply_demo_filter(rows, records, today=date(2026, 12, 27))
    ids = [r["restaurant"]["id"] for r in filtered]
    assert ids == ["R002", "R099"]
    assert all(r["safebite_demo"]["label"] == "DEMO DATA" for r in filtered)


def test_safebite_rejects_non_synthetic(tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text(
        "restaurant_id,date,authority,action,status,effective_date,resolved_date,source_url,is_synthetic\n"
        "R001,2026-01-01,Real,violation,resolved,2026-01-01,2026-02-01,https://example.com,false\n",
        encoding="utf-8",
    )
    try:
        safebite.load_records(bad)
    except ValueError:
        return
    raise AssertionError("Expected ValueError for non-synthetic SafeBite record")
