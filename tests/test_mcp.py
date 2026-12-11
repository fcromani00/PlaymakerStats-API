"""Testes do servidor MCP (montado em /mcp na API FastAPI).

Não acessam a internet: o download do HTML é substituído por um exemplo fixo.
"""

import json

import pytest
from fastapi.testclient import TestClient

import main
import mcp_server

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
  </div>
</body>
</html>
"""

PLAYER_URL = "https://www.playmakerstats.com/player/richard-rios/744267"

HEADERS = {
    "Accept": "application/json, text/event-stream",
    "Content-Type": "application/json",
}


@pytest.fixture(autouse=True)
def clear_cache(monkeypatch):
    async def fake_fetch(url: str) -> str:
        return SAMPLE_HTML

    monkeypatch.setattr(mcp_server, "fetch_player_html", fake_fetch)
    monkeypatch.setattr(main, "fetch_player_html", fake_fetch)
    import scraper

    scraper._cache.clear()
    yield
    scraper._cache.clear()


@pytest.fixture(scope="module")
def client():
    # Escopo de módulo: o session manager do MCP só pode iniciar uma vez por
    # instância — um TestClient por teste tentaria reiniciá-lo e falharia.
    # O lifespan roda uma vez aqui e vale para todos os testes do módulo.
    with TestClient(main.app) as c:
        yield c


def _sse_payload(response) -> dict:
    """Extrai o último payload JSON de uma resposta SSE do MCP."""
    assert response.status_code == 200, response.text[:500]
    payloads = []
    for line in response.text.splitlines():
        if line.startswith("data: "):
            payloads.append(json.loads(line[len("data: "):]))
    assert payloads, f"nenhum payload SSE em: {response.text[:500]}"
    return payloads[-1]


def _rpc(client, request_id, method, params=None):
    body = {"jsonrpc": "2.0", "id": request_id, "method": method}
    if params is not None:
        body["params"] = params
    return client.post("/mcp", headers=HEADERS, json=body)


def test_mcp_initialize(client):
    payload = _sse_payload(
        _rpc(
            client,
            1,
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "0.1"},
            },
        )
    )
    assert "result" in payload
    assert payload["result"]["serverInfo"]["name"] == "playmakerstats"


def test_mcp_tools_list_has_get_player_data(client):
    _sse_payload(
        _rpc(
            client,
            1,
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "0.1"},
            },
        )
    )
    payload = _sse_payload(_rpc(client, 2, "tools/list", {}))
    names = [tool["name"] for tool in payload["result"]["tools"]]
    assert "get_player_data" in names


def test_mcp_tools_call_returns_player_data(client):
    _sse_payload(
        _rpc(
            client,
            1,
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "0.1"},
            },
        )
    )
    payload = _sse_payload(
        _rpc(
            client,
            2,
            "tools/call",
            {
                "name": "get_player_data",
                "arguments": {"player_page_link": PLAYER_URL},
            },
        )
    )
    assert payload["result"].get("isError") in (None, False)
    text = payload["result"]["content"][0]["text"]
    data = json.loads(text)
    assert data["Short Name"] == "Richard Rios"
    assert data["Team"] == "Palmeiras"
    assert data["Age"] == "25"


def test_mcp_tools_call_invalid_url_is_error(client):
    _sse_payload(
        _rpc(
            client,
            1,
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "0.1"},
            },
        )
    )
    payload = _sse_payload(
        _rpc(
            client,
            2,
            "tools/call",
            {
                "name": "get_player_data",
                "arguments": {"player_page_link": "https://google.com/x"},
            },
        )
    )
    assert payload["result"]["isError"] is True
