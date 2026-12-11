"""PlaymakerStats API — dados de jogadores via scraping do playmakerstats.com.

Um único endpoint público: ``GET /player?player_page_link=<url>``.
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any, Callable, TypeVar
from urllib.parse import urljoin, urlparse, urlunparse

import httpx
from bs4 import BeautifulSoup
from fastapi import FastAPI, HTTPException

logger = logging.getLogger(__name__)

app = FastAPI(
    title="PlaymakerStats API",
    description="Extrai dados públicos de um perfil de jogador do playmakerstats.com.",
    version="1.1.0",
)

PLAYER_URL_RE = re.compile(r"^https?://(www\.)?playmakerstats\.com/player/[^/]+/\d+")

# Timeout total de 15s (5s só para conectar): sem isso, uma resposta lenta do
# site derruba a função serverless da Vercel por timeout.
REQUEST_TIMEOUT = httpx.Timeout(15.0, connect=5.0)
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
    )
}

# Cache simples em memória: o perfil de um jogador muda pouco, não faz sentido
# raspar o site de novo a cada chamada. TTL de 1h, no máximo 256 entradas.
CACHE_TTL_SECONDS = 3600
CACHE_MAX_ENTRIES = 256
_cache: dict[str, tuple[float, dict[str, Any]]] = {}

T = TypeVar("T")


def _safe(fn: Callable[[], T], default: T | None = None) -> T | None:
    """Executa ``fn`` e devolve ``default`` se ela falhar.

    O scraping depende do HTML do site: se um seletor mudar, o campo vira
    ``None`` em vez de derrubar a resposta inteira com erro 500.
    """
    try:
        return fn()
    except Exception:  # noqa: BLE001 - qualquer falha de parsing vira None
        return default


def _cache_get(url: str) -> dict[str, Any] | None:
    entry = _cache.get(url)
    if entry is None:
        return None
    cached_at, data = entry
    if time.monotonic() - cached_at > CACHE_TTL_SECONDS:
        del _cache[url]
        return None
    return data


def _cache_set(url: str, data: dict[str, Any]) -> None:
    if len(_cache) >= CACHE_MAX_ENTRIES:
        oldest = min(_cache, key=lambda key: _cache[key][0])
        del _cache[oldest]
    _cache[url] = (time.monotonic(), data)


async def fetch_player_html(url: str) -> str:
    """Baixa o HTML do perfil do jogador, com timeout e erros mapeados."""
    try:
        async with httpx.AsyncClient(
            timeout=REQUEST_TIMEOUT, headers=HEADERS, follow_redirects=True
        ) as client:
            response = await client.get(url)
    except httpx.TimeoutException as exc:
        raise HTTPException(
            status_code=504,
            detail="playmakerstats.com demorou demais para responder. Tente novamente.",
        ) from exc
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=502, detail=f"Erro ao acessar a página: {exc}"
        ) from exc

    if response.status_code == 404:
        raise HTTPException(
            status_code=404, detail="Jogador não encontrado no playmakerstats.com."
        )
    if response.status_code != 200:
        raise HTTPException(
            status_code=502,
            detail=f"playmakerstats.com respondeu com status {response.status_code}.",
        )
    return response.text


def parse_player_page(html: str, player_url: str) -> dict[str, Any]:
    """Extrai os campos do jogador a partir do HTML do perfil."""
    soup = BeautifulSoup(html, "lxml")

    profile_soup = soup.find("div", class_="rbbox nofooter")
    # Inicializados aqui: antes, se a div do perfil não existisse, essas
    # variáveis nem eram criadas e o código quebrava com NameError (500).
    divs_bio_half = profile_soup.find_all("div", class_="bio_half") if profile_soup else []
    divs_bio = profile_soup.find_all("div", class_="bio") if profile_soup else []

    data: dict[str, Any] = {
        "Player ID": None,
        "Short Name": None,
        "Full Name": None,
        "Team": None,
        "Age": None,
        "Birth Date": None,
        "Nationality": None,
        "Citizenship": None,
        "Position": None,
        "Foot": None,
        "Height (cm)": None,
        "Market Value": None,
        "Contract Expires": None,
        "Player Agent": None,
        "Player Agent Link": None,
        "Player img url": None,
        "Team img url": None,
        "Instagram": None,
        "PlaymakerStats Profile": player_url,
    }

    data["Player ID"] = _safe(
        lambda: re.compile(r"/player/[^/]+/(\d+)").search(player_url).group(1)  # type: ignore[union-attr]
    )

    data["Short Name"] = _safe(
        lambda: soup.find("div", class_="player_name").find("span").get_text(strip=True)  # type: ignore[union-attr]
    )

    def _birth_date() -> str | None:
        bio_half_div = soup.find("div", class_="bio_half")
        born_age_element = bio_half_div.find("span", string="Born/Age")
        if born_age_element:
            birth_date = born_age_element.find_next_sibling(string=True)
            if birth_date:
                return birth_date.strip()
        return None

    data["Birth Date"] = _safe(_birth_date)

    def _foot() -> str | None:
        for div in divs_bio_half:
            span = div.find("span")
            if span and "Preferred foot" in span.text:
                return div.text.split("Preferred foot")[1].strip().lower()
        return None

    data["Foot"] = _safe(_foot)

    def _age() -> str | None:
        age_element = (
            soup.find("div", class_="bio_half").find("span", class_="small").get_text(strip=True)  # type: ignore[union-attr]
        )
        match = re.search(r"\((\d+) -yrs-old\)", age_element)
        return match.group(1) if match else None

    data["Age"] = _safe(_age)

    data["Nationality"] = _safe(
        lambda: soup.find("div", class_="bio_half")  # type: ignore[union-attr]
        .find("div", class_="micrologo_and_text")
        .find("div", class_="text")
        .get_text(strip=True)
    )

    def _citizenship() -> str | None:
        for div_half in divs_bio_half:
            span = div_half.find("span", string="Dual Nationality")
            if not span:
                continue
            micrologo_div = span.find_next_sibling("div", class_="micrologo_and_text")
            if micrologo_div:
                text_div = micrologo_div.find("div", class_="text")
                if text_div:
                    return text_div.get_text(strip=True)
        return None

    data["Citizenship"] = _safe(_citizenship)

    def _team() -> str | None:
        title = soup.find("title").get_text(strip=True)
        match = re.search(r" - ([^-]+) - ", title)
        return match.group(1).strip() if match else None

    data["Team"] = _safe(_team)

    def _full_name() -> str | None:
        meta_tag = soup.find("meta", {"name": "description"})["content"]
        match = re.search(r"^(.+?) is a \d+-year-old Football player", meta_tag)
        return match.group(1).strip() if match else None

    data["Full Name"] = _safe(_full_name)

    data["Position"] = _safe(
        lambda: soup.find("span", string="Position")  # type: ignore[union-attr]
        .find_next_sibling("tr")
        .find_all("td")[1]
        .get_text(strip=True)
    )

    def _contract() -> str | None:
        if not profile_soup:
            return None
        contract_span = profile_soup.find("span", class_="label", string="Contract")
        if contract_span:
            value_node = contract_span.next_sibling
            if value_node and isinstance(value_node, str):
                return value_node.strip()
        return None

    data["Contract Expires"] = _safe(_contract)

    def _ld_json() -> str | None:
        script_tag = soup.find("script", type="application/ld+json")
        return script_tag.string if script_tag else None

    def _player_img() -> str | None:
        script = _ld_json()
        if not script:
            return None
        match = re.search(r'"image"\s*:\s*"([^"]+)"', script)
        return match.group(1) if match else None

    data["Player img url"] = _safe(_player_img)

    def _height() -> int | None:
        script = _ld_json()
        if not script:
            return None
        match = re.search(r'"height"\s*:\s*"(\d+)', script)
        if not match:
            return None
        height = int(match.group(1))
        return height if height != 0 else None

    data["Height (cm)"] = _safe(_height)

    def _team_img() -> str | None:
        team = data["Team"]
        if not team:
            return None
        img_tag = soup.find("img", {"title": re.compile(re.escape(team))})
        if img_tag and img_tag.get("src"):
            return "https://www.playmakerstats.com" + img_tag["src"]
        return None

    data["Team img url"] = _safe(_team_img)

    def _market_value() -> str | None:
        market_value_div = soup.find("div", class_="rectangle", title="Market value")
        if not market_value_div:
            return None
        value_div = market_value_div.find("div", class_="value")
        if not value_div:
            return None
        span = value_div.find("span")
        if not span:
            return None
        return span.get_text(strip=True).replace("\xa0", " ").strip()

    data["Market Value"] = _safe(_market_value)

    def _agent() -> tuple[str | None, str | None]:
        for div_bio in divs_bio:
            span_agent = div_bio.find("span", string="Agent")
            if not span_agent:
                continue
            agent_link_tag = span_agent.find_next_sibling("a")
            if agent_link_tag:
                return (
                    agent_link_tag.get_text(strip=True),
                    urljoin(player_url, agent_link_tag["href"]),
                )
        return None, None

    agent_name, agent_link = _safe(_agent, (None, None))
    data["Player Agent"] = agent_name
    data["Player Agent Link"] = agent_link

    def _instagram() -> str | None:
        for div in divs_bio:
            if "Other connections" in div.text:
                link = div.find("a", href=re.compile(r"https://www\.instagram\.com/"))
                if link:
                    match = re.search(
                        r"https://www\.instagram\.com/([^/]+)", link["href"]
                    )
                    if match:
                        return "@" + match.group(1)
        return None

    data["Instagram"] = _safe(_instagram)

    return data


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
        logger.info("cache hit: %s", clean_url)
        return cached

    html = await fetch_player_html(clean_url)
    data = parse_player_page(html, clean_url)
    _cache_set(clean_url, data)
    return data
