"""Blizzard Battle.net API – optional secondary source (OAuth2 client credentials).

Credentials live only in the backend environment (BLIZZARD_CLIENT_ID / BLIZZARD_CLIENT_SECRET);
the token is cached in memory and never sent to the browser. The app works fully without it.
Docs: https://develop.battle.net/documentation/guides/using-oauth/client-credentials-flow
"""

from __future__ import annotations

import time
from typing import Any

import httpx

from app.core.config import get_settings


class BlizzardError(Exception):
    pass


class BlizzardNotConfigured(BlizzardError):
    pass


_token: dict[str, Any] = {"value": None, "expires": 0.0}


class BlizzardClient:
    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        s = get_settings()
        self.client_id = s.blizzard_client_id
        self.client_secret = s.blizzard_client_secret
        self.region = s.blizzard_region
        self.namespace = s.blizzard_static_namespace
        self.locale = s.blizzard_locale
        self._http = httpx.Client(timeout=20, transport=transport, headers={"User-Agent": s.user_agent})

    @property
    def configured(self) -> bool:
        return bool(self.client_id and self.client_secret)

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "BlizzardClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def token(self) -> str:
        if not self.configured:
            raise BlizzardNotConfigured("BLIZZARD_CLIENT_ID/BLIZZARD_CLIENT_SECRET não configurados")
        if _token["value"] and _token["expires"] > time.time() + 60:
            return _token["value"]
        try:
            resp = self._http.post(
                "https://oauth.battle.net/token",
                data={"grant_type": "client_credentials"},
                auth=(self.client_id, self.client_secret),
            )
        except httpx.HTTPError as exc:
            raise BlizzardError(f"falha ao obter token: {exc}") from exc
        if resp.status_code != 200:
            raise BlizzardError(f"token recusado (HTTP {resp.status_code})")
        data = resp.json()
        _token["value"] = data.get("access_token")
        _token["expires"] = time.time() + int(data.get("expires_in", 0))
        if not _token["value"]:
            raise BlizzardError("resposta de token sem access_token")
        return _token["value"]

    def get(self, path: str, namespace: str | None = None) -> Any:
        if not path.startswith("/data/") and not path.startswith("/profile/"):
            raise BlizzardError("somente caminhos /data/... são permitidos")
        url = f"https://{self.region}.api.blizzard.com{path}"
        try:
            resp = self._http.get(
                url,
                params={"namespace": namespace or self.namespace, "locale": self.locale},
                headers={"Authorization": f"Bearer {self.token()}"},
            )
        except httpx.HTTPError as exc:
            raise BlizzardError(f"falha de rede: {exc}") from exc
        if resp.status_code == 404:
            raise BlizzardError(f"não encontrado: {path} (namespace {namespace or self.namespace})")
        if resp.status_code != 200:
            raise BlizzardError(f"HTTP {resp.status_code} para {path}")
        return resp.json()

    def item(self, item_id: int, namespace: str | None = None) -> Any:
        return self.get(f"/data/wow/item/{int(item_id)}", namespace)
