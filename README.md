# PlaymakerStats API

API em FastAPI que extrai dados públicos de um perfil de jogador do
[playmakerstats.com](https://www.playmakerstats.com) e devolve em JSON.

Exemplo: `GET /player?player_page_link=https://www.playmakerstats.com/player/richard-rios/744267`

Retorna nome, idade, data de nascimento, nacionalidade, time, posição, pé
preferido, altura, valor de mercado, fim do contrato, agente, Instagram e as
fotos do jogador e do time — quando o dado existe na página; o que não for
encontrado vem como `null`.

## Rodar localmente

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload
```

Acesse `http://localhost:8000/docs` para testar o endpoint no Swagger.

## Testes

```bash
pip install -r requirements-dev.txt
pytest
```

Os testes usam um HTML de exemplo e não acessam a internet.

## Deploy

O projeto usa `vercel.json` e roda como função serverless na Vercel
(`python3.10`, `main.py` como entrypoint).

## Como funciona

1. A URL é validada por regex — só aceita perfil de jogador do playmakerstats.
2. O HTML é baixado com `httpx` assíncrono e timeout de 15s (5s para conectar).
3. Os campos são extraídos com BeautifulSoup (`lxml`). Se um seletor mudar no
   site, o campo vira `null` em vez de derrubar a resposta.
4. O resultado fica em cache em memória por 1h (máx. 256 entradas) — o perfil
   de um jogador muda pouco e cada chamada raspava o site de novo.

## Servidor MCP

Além da API REST, o projeto é um servidor MCP (Model Context Protocol):
qualquer agente de IA pode consultar os dados de jogadores como uma tool.

- **Tool:** `get_player_data(player_page_link)` — os mesmos dados do
  endpoint REST, a partir do link do perfil no playmakerstats.com.

### Usar localmente (stdio, ex.: Claude Desktop)

```bash
python mcp_server.py
```

No `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "playmakerstats": {
      "command": "/caminho/do/projeto/.venv/bin/python",
      "args": ["/caminho/do/projeto/mcp_server.py"]
    }
  }
}
```

### Usar via HTTP (deploy Vercel)

O servidor MCP está montado na própria API, em `/mcp`, com transporte
Streamable HTTP em modo stateless (cada requisição é independente, o que
funciona em serverless). Aponte o cliente MCP para:

```
https://<seu-dominio>/mcp
```

### Testar o MCP

```bash
pytest tests/test_mcp.py
```

## Próximos passos

- Somar tools: `search_player` (buscar por nome), estatísticas da temporada
  e comparação entre jogadores.
