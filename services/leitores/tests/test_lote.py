import io
import zipfile

from leitores import ler_arquivos
from tests.fixtures import c100, c170, nfe_xml, sped_txt


def _zip(arquivos: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, dados in arquivos.items():
            z.writestr(nome, dados)
    return buf.getvalue()


def test_mistura_xml_sped_e_zip() -> None:
    lote = ler_arquivos([
        ("a.xml", nfe_xml(numero=1)),
        ("mes.zip", _zip({"b.xml": nfe_xml(numero=2), "pasta/c.xml": nfe_xml(numero=3)})),
        ("efd.txt", sped_txt([c100(), c170()])),
    ])  # fmt: skip
    assert [n for n, _ in lote.notas] == ["a.xml", "mes.zip!b.xml", "mes.zip!pasta/c.xml"]
    assert len(lote.escrituracoes) == 1 and lote.problemas == [] and lote.duplicadas == []


def test_arquivo_repetido_e_mesma_chave_com_conteudo_diferente() -> None:
    a = nfe_xml(numero=1)
    lote = ler_arquivos(
        [("a.xml", a), ("copia.xml", a), ("outra.xml", nfe_xml(numero=1, total_vprod="1.00"))]
    )
    assert len(lote.notas) == 1
    iguais = {d.arquivo: d.conteudo_identico for d in lote.duplicadas}
    assert iguais == {"copia.xml": True, "outra.xml": False}
    assert all(d.igual_a == "a.xml" for d in lote.duplicadas)


def test_sped_duplicado_do_mesmo_periodo() -> None:
    s = sped_txt([c100(), c170()])
    lote = ler_arquivos([("1.txt", s), ("2.txt", s)])
    assert len(lote.escrituracoes) == 1
    assert lote.duplicadas[0].referencia == "11222333000181 03/2027"


def test_invalidos_sao_apontados_sem_barrar_os_bons() -> None:
    lote = ler_arquivos([("bom.xml", nfe_xml(numero=1)), ("ruim.xml", b"<x/>"), ("foto.jpg", b"\xff\xd8\xff"),
                         ("vazio.txt", b"")])  # fmt: skip
    assert len(lote.notas) == 1
    motivos = {p.arquivo: p.motivo for p in lote.problemas}
    assert set(motivos) == {"ruim.xml", "foto.jpg", "vazio.txt"}
    assert "Formato não reconhecido" in motivos["foto.jpg"]


def test_zip_corrompido_aninhado_e_com_arquivo_de_sistema() -> None:
    interno = _zip({"x.xml": nfe_xml(numero=9)})
    lote = ler_arquivos([
        ("quebrado.zip", b"PK\x03\x04lixo"),
        ("pacote.zip", _zip({"dentro.zip": interno, "__MACOSX/._a.xml": b"x", "ok.xml": nfe_xml(numero=2)})),
    ])  # fmt: skip
    motivos = {p.arquivo: p.motivo for p in lote.problemas}
    assert "corrompido" in motivos["quebrado.zip"]
    assert "ZIP dentro de ZIP" in motivos["pacote.zip!dentro.zip"]
    assert [n for n, _ in lote.notas] == ["pacote.zip!ok.xml"]


def test_zip_com_arquivos_demais_e_recusado(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import leitores.lote as m

    monkeypatch.setattr(m, "MAX_ARQUIVOS_NO_ZIP", 2)
    lote = ler_arquivos([("g.zip", _zip({f"{i}.xml": nfe_xml(numero=i) for i in range(1, 4)}))])
    assert lote.notas == [] and "mais de 2 arquivos" in lote.problemas[0].motivo


def test_zip_descompactado_grande_demais_e_recusado(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import leitores.lote as m

    monkeypatch.setattr(m, "MAX_BYTES_DESCOMPACTADOS", 1000)
    lote = ler_arquivos([("bomba.zip", _zip({"a.txt": b"0" * 5000}))])
    assert lote.notas == [] and "grande demais" in lote.problemas[0].motivo


def test_zip_com_arquivo_protegido_por_senha_e_apontado() -> None:
    dados = bytearray(_zip({"secreto.xml": b"conteudo", "ok.xml": nfe_xml(numero=5)}))
    dados[dados.find(b"PK\x01\x02") + 8] |= 0x1  # bit de criptografia da 1ª entrada do diretório
    lote = ler_arquivos([("s.zip", bytes(dados))])
    assert [p.arquivo for p in lote.problemas] == ["s.zip!secreto.xml"]
    assert "senha" in lote.problemas[0].motivo and len(lote.notas) == 1


def test_guarda_os_bytes_originais_so_dos_arquivos_aceitos() -> None:
    a = nfe_xml(numero=1)
    lote = ler_arquivos([("a.xml", a), ("copia.xml", a), ("ruim.xml", b"<x/>")])
    assert lote.originais == {"a.xml": a}
