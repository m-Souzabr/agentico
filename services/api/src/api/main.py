"""Ponto de entrada: `uvicorn api.main:app`. Configuração só por variáveis de ambiente."""

import os
from pathlib import Path

from banco.ambiente import conectar
from banco.armazenamento import Armazenamento, ArmazenamentoLocal, ArmazenamentoS3

from api.app import Configuracao, criar_app


def _armazenamento() -> Armazenamento:
    bucket = os.environ.get("AGENTICO_S3_BUCKET")
    if bucket:
        return ArmazenamentoS3(bucket)
    return ArmazenamentoLocal(Path(os.environ.get("AGENTICO_ARQUIVOS_DIR", ".agentico-arquivos")))


app = criar_app(Configuracao(conectar=conectar, armazenamento=_armazenamento()))
