def test_health(client):
    assert client.get("/healthz").json() == {"status": "ok"}


def test_readyz_reports_freshness(client):
    body = client.get("/readyz").json()
    assert body["data_freshness"]["is_stale"] is True
