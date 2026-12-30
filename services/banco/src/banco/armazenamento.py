"""Armazenamento dos arquivos originais: gravação única, sem sobrescrever."""

from pathlib import Path
from typing import Any, Protocol


class ArquivoJaExiste(Exception):
    pass


class ArquivoNaoEncontrado(Exception):
    pass


class Armazenamento(Protocol):
    def gravar(self, chave: str, conteudo: bytes) -> None: ...

    def ler(self, chave: str) -> bytes: ...

    def existe(self, chave: str) -> bool: ...


def _chave_segura(chave: str) -> str:
    partes = chave.split("/")
    if not chave or chave.startswith("/") or any(p in ("", ".", "..") for p in partes):
        raise ValueError(f"Chave de armazenamento inválida: {chave!r}")
    return chave


class ArmazenamentoLocal:
    """Para desenvolvimento e testes. Em produção usa-se o S3."""

    def __init__(self, raiz: Path) -> None:
        self._raiz = raiz.resolve()

    def _caminho(self, chave: str) -> Path:
        caminho = (self._raiz / _chave_segura(chave)).resolve()
        if self._raiz not in caminho.parents:
            raise ValueError(f"Chave fora da raiz: {chave!r}")
        return caminho

    def gravar(self, chave: str, conteudo: bytes) -> None:
        caminho = self._caminho(chave)
        caminho.parent.mkdir(parents=True, exist_ok=True)
        try:
            with caminho.open("xb") as arquivo:
                arquivo.write(conteudo)
        except FileExistsError as erro:
            raise ArquivoJaExiste(chave) from erro

    def ler(self, chave: str) -> bytes:
        try:
            return self._caminho(chave).read_bytes()
        except FileNotFoundError as erro:
            raise ArquivoNaoEncontrado(chave) from erro

    def existe(self, chave: str) -> bool:
        return self._caminho(chave).is_file()


class ArmazenamentoS3:
    """S3 em São Paulo (sa-east-1), com criptografia no servidor e sem sobrescrita."""

    REGIAO = "sa-east-1"

    def __init__(self, bucket: str, cliente: Any = None) -> None:
        if cliente is None:
            import boto3  # instalado com o extra "s3"

            cliente = boto3.client("s3", region_name=self.REGIAO)
        self._bucket = bucket
        self._s3 = cliente

    def gravar(self, chave: str, conteudo: bytes) -> None:
        _chave_segura(chave)
        if self.existe(chave):
            raise ArquivoJaExiste(chave)
        self._s3.put_object(
            Bucket=self._bucket, Key=chave, Body=conteudo, ServerSideEncryption="AES256"
        )

    def ler(self, chave: str) -> bytes:
        _chave_segura(chave)
        try:
            resposta = self._s3.get_object(Bucket=self._bucket, Key=chave)
        except self._s3.exceptions.NoSuchKey as erro:
            raise ArquivoNaoEncontrado(chave) from erro
        conteudo: bytes = resposta["Body"].read()
        return conteudo

    def existe(self, chave: str) -> bool:
        _chave_segura(chave)
        try:
            self._s3.head_object(Bucket=self._bucket, Key=chave)
        except self._s3.exceptions.ClientError as erro:
            codigo = str(erro.response.get("Error", {}).get("Code", ""))
            if codigo in ("404", "NoSuchKey", "NotFound"):
                return False
            raise
        return True
