"""Testes da PlaymakerStats API.

Não acessam a internet: o download do HTML é substituído por um exemplo fixo.
"""

import pytest
from fastapi.testclient import TestClient

import main

SAMPLE_HTML = """
<html>
<head>
  <title>Richard Rios - Palmeiras - Playmaker Stats</title>
  <meta name="description" content="Richard Rios is a 25-year-old Football player from Colombia.">
  <script type="application/ld+json">
    {"image": "https://www.playmakerstats.com/img/jogadores/744267.jpg", "height": "185 cm"}
  </script>
</head>
<body>
  <div class="player_name"><span>Richard Rios</span></div>
  <div class="rbbox nofooter">
    <div class="bio_half">
      <span>Born/Age</span> 02 Jun 2000
      <span class="small">(25 -yrs-old)</span>
      <div class="micrologo_and_text"><div class="text">Colombia</div></div>
    </div>
    <div class="bio_half"><span>Preferred foot</span> Right</div>
    <div class="bio"><span>Agent</span><a href="/agent/x/1">Top Agent</a></div>
  </div>
  <div class="rectangle" title="Market value">
    <div class="value"><span>€ 12.00m</span></div>
  </div>
</body>
</html>
"""

PLAYER_URL = "https://www.playmakerstats.com/player/richard-rios/744267"


@pytest.fixture(autouse=True)
def clear_cache():
    import scraper

    scraper._cache.clear()
    yield
    scraper._cache.clear()


@pytest.fixture
def client(monkeypatch):
    async def fake_fetch(url: str) -> str:
        return SAMPLE_HTML

    monkeypatch.setattr(main, "fetch_player_html", fake_fetch)
    return TestClient(main.app)


def test_health():
    assert TestClient(main.app).get("/").json() == {
        "status": "ok",
        "service": "playmakerstats-api",
    }


def test_invalid_url_returns_400(client):
    response = client.get("/player", params={"player_page_link": "https://google.com/x"})
    assert response.status_code == 400


def test_player_returns_parsed_fields(client):
    response = client.get("/player", params={"player_page_link": PLAYER_URL})
    assert response.status_code == 200
    data = response.json()
    assert data["Player ID"] == "744267"
    assert data["Short Name"] == "Richard Rios"
    assert data["Full Name"] == "Richard Rios"
    assert data["Team"] == "Palmeiras"
    assert data["Age"] == "25"
    assert data["Birth Date"] == "02 Jun 2000"
    assert data["Nationality"] == "Colombia"
    assert data["Foot"] == "right"
    assert data["Height (cm)"] == 185
    assert data["Market Value"] == "€ 12.00m"
    assert data["Player Agent"] == "Top Agent"
    assert data["PlaymakerStats Profile"] == PLAYER_URL


def test_second_call_uses_cache(monkeypatch, client):
    calls = {"n": 0}

    async def counting_fetch(url: str) -> str:
        calls["n"] += 1
        return SAMPLE_HTML

    monkeypatch.setattr(main, "fetch_player_html", counting_fetch)
    client.get("/player", params={"player_page_link": PLAYER_URL})
    client.get("/player", params={"player_page_link": PLAYER_URL})
    assert calls["n"] == 1


def test_missing_profile_div_does_not_crash(client, monkeypatch):
    async def empty_fetch(url: str) -> str:
        return "<html><head><title>x</title></head><body></body></html>"

    monkeypatch.setattr(main, "fetch_player_html", empty_fetch)
    response = client.get("/player", params={"player_page_link": PLAYER_URL})
    assert response.status_code == 200
    assert response.json()["Short Name"] is None
