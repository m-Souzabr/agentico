"""Gera arquivos fiscais FICTÍCIOS para os testes. Nenhum dado de cliente real."""

from decimal import Decimal


def chave_valida(numero: int = 1, cnpj: str = "11222333000181", mod: str = "55") -> str:
    base = f"352703{cnpj}{mod}001{numero:09d}1{numero:08d}"
    assert len(base) == 43
    # Cálculo independente do módulo do pacote: pesos 2..9 da direita para a esquerda.
    soma, peso = 0, 2
    for d in reversed(base):
        soma += (ord(d) - 48) * peso
        peso = 2 if peso == 9 else peso + 1
    resto = soma % 11
    return base + str(0 if resto < 2 else 11 - resto)


ITEM_PADRAO = {
    "valor": "100.00", "desconto": "0.00", "ncm": "19059090", "cfop": "5102",
    "icms": "<ICMS00><orig>0</orig><CST>00</CST></ICMS00>",
    "pis": "<PISAliq><CST>01</CST></PISAliq>", "cofins": "<COFINSAliq><CST>01</CST></COFINSAliq>",
    "ibscbs": "<IBSCBS><CST>000</CST><cClassTrib>000001</cClassTrib><gIBSCBS><vBC>100.00</vBC>"
    "<gIBSUF><vIBSUF>0.10</vIBSUF></gIBSUF><vIBS>0.10</vIBS><gCBS><vCBS>0.90</vCBS></gCBS>"
    "</gIBSCBS></IBSCBS>",
}  # fmt: skip


def nfe_xml(  # noqa: PLR0913
    itens: list[dict[str, str]] | None = None,
    *,
    numero: int = 1,
    mod: str = "55",
    ns: bool = True,
    protocolo: str | None = "100",
    total_vprod: str | None = None,
    total_vibs: str | None = None,
    chave: str | None = None,
) -> bytes:
    itens = itens if itens is not None else [{}]
    chave = chave or chave_valida(numero, mod=mod)
    dets, soma = [], Decimal(0)
    for n, it in enumerate(itens, start=1):
        d = {**ITEM_PADRAO, **it}
        try:
            soma += Decimal(d["valor"])
        except ArithmeticError:
            pass  # valor inválido de propósito, para testar o leitor
        dets.append(
            f'<det nItem="{n}"><prod><cProd>P{n}</cProd><xProd>Produto {n}</xProd>'
            f"<NCM>{d['ncm']}</NCM><CFOP>{d['cfop']}</CFOP><vProd>{d['valor']}</vProd>"
            f"<vDesc>{d['desconto']}</vDesc></prod><imposto><ICMS>{d['icms']}</ICMS>"
            f"<PIS>{d['pis']}</PIS><COFINS>{d['cofins']}</COFINS>{d['ibscbs']}</imposto></det>"
        )
    vprod = total_vprod or str(soma)
    ibs_tot = total_vibs or str(sum(Decimal("0.10") for _ in itens))
    xmlns = ' xmlns="http://www.portalfiscal.inf.br/nfe"' if ns else ""
    nfe = (
        f'<NFe{xmlns}><infNFe Id="NFe{chave}" versao="4.00"><ide><mod>{mod}</mod><serie>1</serie>'
        f"<nNF>{numero}</nNF><dhEmi>2027-03-10T10:00:00-03:00</dhEmi><tpNF>1</tpNF></ide>"
        "<emit><CNPJ>11222333000181</CNPJ><xNome>Emitente Ficticio</xNome></emit>"
        "<dest><CNPJ>99888777000166</CNPJ><xNome>Destino Ficticio</xNome></dest>"
        f"{''.join(dets)}<total><ICMSTot><vProd>{vprod}</vProd><vDesc>0.00</vDesc>"
        f"<vNF>{vprod}</vNF></ICMSTot><IBSCBSTot><vBCIBSCBS>{vprod}</vBCIBSCBS><gIBS>"
        f"<vIBS>{ibs_tot}</vIBS></gIBS></IBSCBSTot></total></infNFe></NFe>"
    )
    if protocolo is None:
        return nfe.encode()
    return (
        f"<nfeProc{xmlns}>{nfe}<protNFe><infProt><cStat>{protocolo}</cStat></infProt></protNFe>"
        "</nfeProc>"
    ).encode()


def sped_txt(linhas: list[str], *, fechar: bool = True, cnpj: str = "11222333000181") -> bytes:
    """Monta um SPED com 0000 e os registros dados, calculando o bloco 9 (a menos que pedido)."""
    corpo = [f"|0000|017|0|01032027|31032027|EMPRESA FICTICIA LTDA|{cnpj}||SP|||||A|1|", *linhas]
    if fechar:
        regs: dict[str, int] = {}
        for ln in corpo:
            reg = ln.split("|")[1]
            regs[reg] = regs.get(reg, 0) + 1
        regs["9999"] = 1
        regs["9900"] = len(regs | {"9900": 0})  # um 9900 por tipo, inclusive 9900 e 9999
        for reg in sorted(regs):
            corpo.append(f"|9900|{reg}|{regs[reg]}|")
        corpo.append(f"|9999|{len(corpo) + 1}|")
    return ("\r\n".join(corpo) + "\r\n").encode("latin-1")


def c100(mod: str = "55", ind_oper: str = "0", ind_emit: str = "1", sit: str = "00", vl_merc: str = "100,00",
         chave: str | None = None) -> str:  # fmt: skip
    chv = chave if chave is not None else chave_valida(7, mod=mod)
    return (f"|C100|{ind_oper}|{ind_emit}||{mod}|{sit}|1|7|{chv}|10032027|10032027|{vl_merc}|0|0,00|0,00|"
            f"{vl_merc}|9|0,00|0,00|0,00|0,00|0,00|0,00|0,00|0,00|0,00|0,00|0,00|0,00|")  # fmt: skip


def c170(n: int = 1, cod: str = "P1", valor: str = "100,00", cst: str = "000", cfop: str = "5102",
         cst_pis: str = "01", cst_cofins: str = "01") -> str:  # fmt: skip
    campos = [""] * 37
    campos[0:11] = ["C170", str(n), cod, "descr", "1,0", "UN", valor, "0,00", "0", cst, cfop]
    campos[24], campos[30] = cst_pis, cst_cofins
    return "|" + "|".join(campos) + "|"
