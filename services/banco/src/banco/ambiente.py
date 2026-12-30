"""Separação entre desenvolvimento e produção.

Agentes de desenvolvimento e testes nunca conectam no banco com clientes reais: o código
recusa uma URL de produção fora do ambiente de produção.
"""

import os
from collections.abc import Mapping
from enum import StrEnum
from urllib.parse import parse_qs, urlparse

import psycopg

# Sufixos de provedores usados em produção; a lista de hosts exatos vem da configuração.
_SUFIXOS_DE_NUVEM = (".railway.app", ".rlwy.net", ".railway.internal", ".amazonaws.com")


class Ambiente(StrEnum):
    DESENVOLVIMENTO = "desenvolvimento"
    PRODUCAO = "producao"


class AmbienteInseguro(Exception):
    pass


def ambiente_atual(env: Mapping[str, str] | None = None) -> Ambiente:
    variaveis: Mapping[str, str] = os.environ if env is None else env
    bruto = variaveis.get("AGENTICO_AMBIENTE", Ambiente.DESENVOLVIMENTO.value).strip().lower()
    try:
        return Ambiente(bruto)
    except ValueError as erro:
        raise AmbienteInseguro(f"AGENTICO_AMBIENTE inválido: {bruto!r}") from erro


def _eh_local(host: str) -> bool:
    return host in ("", "localhost", "127.0.0.1", "::1") or host.startswith("/")


def validar_url(url: str, ambiente: Ambiente, hosts_producao: frozenset[str] = frozenset()) -> None:
    """Levanta `AmbienteInseguro` se a URL não combina com o ambiente."""
    alvo = urlparse(url)
    host = (alvo.hostname or "").lower()
    consulta = parse_qs(alvo.query)
    host_consulta = (consulta.get("host") or [""])[0].lower()
    hosts = {h for h in (host, host_consulta) if h}
    if ambiente is Ambiente.DESENVOLVIMENTO:
        for h in hosts:
            if h in hosts_producao or h.endswith(_SUFIXOS_DE_NUVEM):
                raise AmbienteInseguro(
                    f"Desenvolvimento não pode conectar em {h}: parece um banco de produção"
                )
        return
    if all(_eh_local(h) for h in hosts) or not hosts:
        raise AmbienteInseguro("Produção não pode apontar para um banco local")
    if (consulta.get("sslmode") or [""])[0] not in ("require", "verify-ca", "verify-full"):
        raise AmbienteInseguro("Produção exige conexão criptografada (sslmode=require ou mais)")


def url_do_banco(variaveis: Mapping[str, str]) -> str:
    """A URL configurada, depois de conferir que ela combina com o ambiente."""
    url = variaveis.get("AGENTICO_DATABASE_URL")
    if not url:
        raise AmbienteInseguro("AGENTICO_DATABASE_URL não definida")
    hosts = frozenset(
        h.strip().lower()
        for h in variaveis.get("AGENTICO_HOSTS_PRODUCAO", "").split(",")
        if h.strip()
    )
    validar_url(url, ambiente_atual(variaveis), hosts)
    return url


def conectar(env: Mapping[str, str] | None = None) -> psycopg.Connection:
    """Abre a conexão do app, depois de conferir ambiente e URL."""
    return psycopg.connect(url_do_banco(os.environ if env is None else env))
