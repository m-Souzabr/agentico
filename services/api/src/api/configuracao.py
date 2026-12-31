"""O que o servidor precisa para atender: conexão, armazenamento, relógio e limites."""

import logging
import os
import threading
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

import psycopg
from agente.modelo import Modelo, Precos
from banco.ambiente import conectar
from banco.armazenamento import Armazenamento, ArmazenamentoLocal, ArmazenamentoS3

from api.noticias import buscar_url

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Assistente:
    """O modelo de IA e o gasto permitido. Nada disso tem padrão no código."""

    modelo: Modelo
    nome_do_modelo: str
    precos: Precos
    teto_custo_usd: Decimal


def em_segundo_plano(tarefa: Callable[[], None]) -> None:
    """Roda a tarefa sem segurar o pedido. O estado fica no banco, então reiniciar não perde nada."""
    threading.Thread(target=tarefa, daemon=True, name="tarefa-em-segundo-plano").start()


@dataclass
class Configuracao:
    conectar: Callable[[], psycopg.Connection]
    armazenamento: Armazenamento
    executar_em_segundo_plano: Callable[[Callable[[], None]], None] = em_segundo_plano
    assistente: Assistente | None = None
    buscar_noticias: Callable[[str], bytes] = buscar_url
    max_falhas_login: int = 5
    janela_login_s: int = 300
    relogio: Callable[[], float] = time.monotonic
    hoje: Callable[[], date] = lambda: datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    falhas_login: dict[str, list[float]] = field(default_factory=lambda: defaultdict(list))


def _armazenamento() -> Armazenamento:
    bucket = os.environ.get("AGENTICO_S3_BUCKET")
    if bucket:
        return ArmazenamentoS3(bucket)
    return ArmazenamentoLocal(Path(os.environ.get("AGENTICO_ARQUIVOS_DIR", ".agentico-arquivos")))


def _assistente() -> Assistente | None:
    """Só existe com a chave, o modelo, os preços e o teto informados no ambiente."""
    if not os.environ.get("OPENAI_API_KEY") or not os.environ.get("AGENTICO_MODELO"):
        return None
    try:
        entrada, saida, teto = (
            Decimal(os.environ[f"AGENTICO_{nome}"])
            for nome in ("PRECO_ENTRADA_USD", "PRECO_SAIDA_USD", "TETO_PERGUNTA_USD")
        )
    except (KeyError, InvalidOperation):
        log.error("Assistente desligado: informe os preços por milhão de tokens e o teto por pergunta")
        return None
    from agente.openai_responses import OpenAIResponses

    return Assistente(OpenAIResponses(), os.environ["AGENTICO_MODELO"], Precos(entrada, saida), teto)


_atual: Configuracao | None = None


def configuracao() -> Configuracao:
    global _atual
    if _atual is None:
        _atual = Configuracao(conectar=conectar, armazenamento=_armazenamento(), assistente=_assistente())
    return _atual


def definir_configuracao(nova: Configuracao | None) -> None:
    """Troca a configuração (testes). `None` volta a ler as variáveis de ambiente."""
    global _atual
    _atual = nova
