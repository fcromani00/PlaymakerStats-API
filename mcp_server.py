"""Servidor MCP do PlaymakerStats.

Expõe os dados de jogadores como tools do Model Context Protocol, para
qualquer agente de IA (Claude, etc.) consultar direto.

Transportes:
- **stdio** (padrão ao rodar ``python mcp_server.py``): uso local, ex. no
  Claude Desktop.
- **Streamable HTTP**: montado na API FastAPI em ``/mcp`` (ver ``main.py``),
  em modo stateless — o que permite rodar em serverless na Vercel.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse, urlunparse

from fastapi import HTTPException
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from scraper import (
    PLAYER_URL_RE,
    _cache_get,
    _cache_set,
    fetch_player_html,
    parse_player_page,
)

mcp = MCPServer(
    name="playmakerstats",
    instructions=(
        "Consulta dados públicos de jogadores de futebol no playmakerstats.com. "
        "Use get_player_data com o link do perfil do jogador para obter nome, "
        "idade, time, posição, valor de mercado, contrato, agente e Instagram."
    ),
)


@mcp.tool()
async def get_player_data(player_page_link: str) -> dict[str, Any]:
    """Busca os dados de um jogador a partir do link do perfil dele no playmakerstats.com.

    Args:
        player_page_link: Link da página do jogador.
            Ex: https://www.playmakerstats.com/player/richard-rios/744267

    Returns:
        Dicionário com nome, idade, data de nascimento, nacionalidade, time,
        posição, pé preferido, altura, valor de mercado, fim do contrato,
        agente, Instagram e as fotos do jogador e do time. Campos não
        encontrados na página vêm como null.
    """
    parsed = urlparse(player_page_link)
    clean_url = urlunparse(parsed._replace(query="", fragment=""))

    if not PLAYER_URL_RE.match(clean_url):
        raise ValueError(
            "URL inválida. O link deve ser do playmakerstats.com e seguir o formato de perfil de jogador."
        )

    cached = _cache_get(clean_url)
    if cached is not None:
        return cached

    try:
        html = await fetch_player_html(clean_url)
    except HTTPException as exc:
        raise RuntimeError(exc.detail) from exc

    data = parse_player_page(html, clean_url)
    _cache_set(clean_url, data)
    return data


# App Starlette para o transporte Streamable HTTP. `stateless_http=True` faz
# cada requisição ser independente (sem sessão), o que funciona em serverless.
# O path é "/" porque a app é montada em "/mcp" na API FastAPI (ver main.py).
# A proteção contra DNS rebinding é desligada de propósito: ela só aceita
# Host localhost/127.0.0.1, e no deploy (Vercel) o Host é o domínio do
# projeto — inclusive URLs de preview, que mudam a cada branch. O servidor é
# público e só lê dados públicos, então não há nada local a proteger.
mcp_app = mcp.streamable_http_app(
    streamable_http_path="/",
    stateless_http=True,
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=False
    ),
)

if __name__ == "__main__":
    # Uso local via stdio (ex.: Claude Desktop).
    mcp.run(transport="stdio")
