"""PlaymakerStats API — dados de jogadores via scraping do playmakerstats.com.

REST: ``GET /player?player_page_link=<url>``.
MCP (Streamable HTTP, stateless): ``/mcp`` — tool ``get_player_data``.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import urlparse, urlunparse

from fastapi import FastAPI, HTTPException

from mcp_server import mcp_app
from scraper import (
    PLAYER_URL_RE,
    _cache_get,
    _cache_set,
    fetch_player_html,
    parse_player_page,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # A lifespan de apps montadas não roda sozinha no Starlette: sem isso, o
    # session manager do MCP nunca inicia e toda chamada a /mcp falha com
    # "Task group is not initialized".
    async with mcp_app.router.lifespan_context(mcp_app):
        yield


app = FastAPI(
    title="PlaymakerStats API",
    description="Extrai dados públicos de um perfil de jogador do playmakerstats.com.",
    version="1.2.0",
    lifespan=lifespan,
)

# Servidor MCP no mesmo deploy: qualquer cliente MCP fala com /mcp.
app.mount("/mcp", mcp_app)


@app.get("/")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "playmakerstats-api"}


@app.get("/player")
async def get_player_data(player_page_link: str) -> dict[str, Any]:
    """
    Args:
        player_page_link (str): Link da página do playmakerstats.com de um jogador.
            Ex: https://www.playmakerstats.com/player/richard-rios/744267

    Returns:
        json: Dicionário com as informações coletadas do perfil do jogador.
    """
    # Reconstrói a URL sem query (?) ou fragmento (#)
    parsed = urlparse(player_page_link)
    clean_url = urlunparse(parsed._replace(query="", fragment=""))

    if not PLAYER_URL_RE.match(clean_url):
        raise HTTPException(
            status_code=400,
            detail="URL inválida. O link deve ser do playmakerstats.com e seguir o formato de perfil de jogador.",
        )

    cached = _cache_get(clean_url)
    if cached is not None:
        return cached

    html = await fetch_player_html(clean_url)
    data = parse_player_page(html, clean_url)
    _cache_set(clean_url, data)
    return data
