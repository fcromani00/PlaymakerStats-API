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

## Próximos passos

- Virar também um servidor MCP: o endpoint `/player` mapeia direto para uma
  tool `get_player_data`, e dá para somar `search_player` (buscar por nome),
  estatísticas da temporada e comparação entre jogadores.
