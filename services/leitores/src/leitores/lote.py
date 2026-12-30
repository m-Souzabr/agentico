"""Lê vários arquivos de uma vez (XML, SPED e ZIP) e aponta o que é inválido ou duplicado."""

import hashlib
import io
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass, field

from leitores.erros import ArquivoInvalido
from leitores.nfe import NotaFiscal, ler_nfe
from leitores.sped import Escrituracao, ler_efd_icms_ipi

MAX_ARQUIVOS_NO_ZIP = 5000
MAX_BYTES_DESCOMPACTADOS = 500 * 1024 * 1024
MAX_BYTES_POR_ARQUIVO = 200 * 1024 * 1024


@dataclass(frozen=True)
class Problema:
    arquivo: str
    motivo: str


@dataclass(frozen=True)
class Duplicada:
    arquivo: str
    referencia: str  # chave da nota ou "CNPJ período" da escrituração
    igual_a: str
    conteudo_identico: bool


@dataclass
class Lote:
    notas: list[tuple[str, NotaFiscal]] = field(default_factory=list)
    escrituracoes: list[tuple[str, Escrituracao]] = field(default_factory=list)
    problemas: list[Problema] = field(default_factory=list)
    duplicadas: list[Duplicada] = field(default_factory=list)
    originais: dict[str, bytes] = field(default_factory=dict)  # só dos arquivos aceitos


def _expandir(nome: str, conteudo: bytes, lote: Lote) -> list[tuple[str, bytes]]:
    try:
        zf = zipfile.ZipFile(io.BytesIO(conteudo))
    except zipfile.BadZipFile:
        lote.problemas.append(Problema(nome, "O ZIP está corrompido"))
        return []
    saida: list[tuple[str, bytes]] = []
    total = 0
    with zf:
        membros = [
            m for m in zf.infolist() if not m.is_dir() and not m.filename.startswith("__MACOSX/")
        ]
        if len(membros) > MAX_ARQUIVOS_NO_ZIP:
            lote.problemas.append(
                Problema(nome, f"O ZIP tem mais de {MAX_ARQUIVOS_NO_ZIP} arquivos")
            )
            return []
        for m in membros:
            rotulo = f"{nome}!{m.filename}"
            if m.flag_bits & 0x1:
                lote.problemas.append(Problema(rotulo, "Arquivo protegido por senha"))
                continue
            try:
                with zf.open(m) as f:
                    dados = f.read(MAX_BYTES_POR_ARQUIVO + 1)
            except (zipfile.BadZipFile, NotImplementedError, RuntimeError):
                lote.problemas.append(Problema(rotulo, "Não foi possível descompactar"))
                continue
            total += len(dados)
            if len(dados) > MAX_BYTES_POR_ARQUIVO or total > MAX_BYTES_DESCOMPACTADOS:
                lote.problemas.append(Problema(nome, "O ZIP descompactado é grande demais"))
                return []
            saida.append((rotulo, dados))
    return saida


def ler_arquivos(arquivos: Iterable[tuple[str, bytes]]) -> Lote:
    """Os nomes servem só de rótulo nos avisos: nada é gravado em disco a partir deles."""
    lote = Lote()
    notas_vistas: dict[str, tuple[str, str]] = {}  # chave -> (arquivo, hash)
    sped_visto: dict[tuple[str, object, object], tuple[str, str]] = {}

    def processar(nome: str, dados: bytes, dentro_de_zip: bool) -> None:
        inicio = dados.lstrip(b"\xef\xbb\xbf \t\r\n")[:8]
        hash_ = hashlib.sha256(dados).hexdigest()
        try:
            if dados[:4] == b"PK\x03\x04":
                if dentro_de_zip:
                    raise ArquivoInvalido("ZIP dentro de ZIP não é aberto")
                for sub_nome, sub_dados in _expandir(nome, dados, lote):
                    processar(sub_nome, sub_dados, True)
            elif inicio.startswith(b"<"):
                nota = ler_nfe(dados)
                anterior = notas_vistas.get(nota.chave)
                if anterior:
                    lote.duplicadas.append(
                        Duplicada(nome, nota.chave, anterior[0], anterior[1] == hash_)
                    )
                else:
                    notas_vistas[nota.chave] = (nome, hash_)
                    lote.notas.append((nome, nota))
                    lote.originais[nome] = dados
            elif inicio.startswith(b"|0000|"):
                esc = ler_efd_icms_ipi(dados)
                chave = (esc.cnpj, esc.inicio, esc.fim)
                anterior = sped_visto.get(chave)
                if anterior:
                    ref = f"{esc.cnpj} {esc.inicio:%m/%Y}"
                    lote.duplicadas.append(Duplicada(nome, ref, anterior[0], anterior[1] == hash_))
                else:
                    sped_visto[chave] = (nome, hash_)
                    lote.escrituracoes.append((nome, esc))
                    lote.originais[nome] = dados
            else:
                raise ArquivoInvalido(
                    "Formato não reconhecido: esperava XML de NF-e, SPED (.txt) ou ZIP"
                )
        except ArquivoInvalido as erro:
            lote.problemas.append(Problema(nome, str(erro)))

    for nome, dados in arquivos:
        processar(nome, dados, False)
    return lote
