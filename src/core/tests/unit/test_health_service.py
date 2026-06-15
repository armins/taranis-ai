from core.service import health


def test_health_response_can_skip_worker_requirement(monkeypatch):
    monkeypatch.setattr(health.Config, "HEALTHCHECK_REQUIRE_WORKERS", False)
    monkeypatch.setattr(health, "check_database", lambda: "up")
    monkeypatch.setattr(health, "check_seed_data", lambda: "up")
    monkeypatch.setattr(health, "broker_health_applicable", lambda: True)
    monkeypatch.setattr(health, "check_broker", lambda: "up")
    monkeypatch.setattr(health, "check_workers", lambda: "down")

    payload, status_code = health.get_health_response()

    assert status_code == 200
    assert payload == {
        "healthy": True,
        "services": {
            "database": "up",
            "seed_data": "up",
            "broker": "up",
            "workers": "n/a",
        },
    }
