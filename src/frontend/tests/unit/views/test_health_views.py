from flask import url_for


def test_machine_health_endpoint_returns_json(client):
    response = client.get(url_for("base.healthz"))

    assert response.status_code == 200
    assert response.get_json() == {"application": "frontend", "status": "ok"}
