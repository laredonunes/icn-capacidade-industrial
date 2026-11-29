"""Configuração do conector: endereço da plataforma."""

import httpx
import pytest

from icn_connector.cloud import CloudClient, CloudError
from icn_connector.config import DEFAULT_CLOUD_URL, Settings, cloud_api_url


def test_site_address_becomes_api_address(tmp_path):
    """Quem cola o endereço do site no conector levava HTTP 405 (o GitHub Pages recusa POST)."""
    assert cloud_api_url("https://laredonunes.github.io/icn-capacidade-industrial/") == DEFAULT_CLOUD_URL
    assert cloud_api_url("laredonunes.github.io/icn-capacidade-industrial/conectar") == DEFAULT_CLOUD_URL
    assert cloud_api_url("") == DEFAULT_CLOUD_URL
    assert cloud_api_url(" http://localhost:8000/ ") == "http://localhost:8000"
    assert cloud_api_url("api.exemplo.com.br") == "https://api.exemplo.com.br"

    path = tmp_path / "config.json"
    Settings(cloud_url="https://laredonunes.github.io/icn-capacidade-industrial").save(path)
    assert Settings.load(path).cloud_url == DEFAULT_CLOUD_URL


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_405_explains_the_wrong_address(anyio_backend):
    transport = httpx.MockTransport(lambda _r: httpx.Response(405, text="Method Not Allowed"))
    client = CloudClient("https://exemplo.com.br", transport=transport)
    with pytest.raises(CloudError, match="não é a API da plataforma"):
        await client.pair_start()
    await client.close()
