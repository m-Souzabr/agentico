"""O que o servidor precisa para atender: conexão, armazenamento, relógio e limites."""

import os
import threading
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import psycopg
from banco.ambiente import conectar
from banco.armazenamento import Armazenamento, ArmazenamentoLocal, ArmazenamentoS3

from api.noticias import buscar_url


def em_segundo_plano(tarefa: Callable[[], None]) -> None:
    """Roda a tarefa sem segurar o pedido. O estado fica no banco, então reiniciar não perde nada."""
    threading.Thread(target=tarefa, daemon=True, name="tarefa-em-segundo-plano").start()


@dataclass
class Configuracao:
    conectar: Callable[[], psycopg.Connection]
    armazenamento: Armazenamento
    executar_em_segundo_plano: Callable[[Callable[[], None]], None] = em_segundo_plano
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


_atual: Configuracao | None = None


def configuracao() -> Configuracao:
    global _atual
    if _atual is None:
        _atual = Configuracao(conectar=conectar, armazenamento=_armazenamento())
    return _atual


def definir_configuracao(nova: Configuracao | None) -> None:
    """Troca a configuração (testes). `None` volta a ler as variáveis de ambiente."""
    global _atual
    _atual = nova
