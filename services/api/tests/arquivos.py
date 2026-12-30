"""Arquivos fiscais FICTÍCIOS para os testes da API."""


def chave(numero: int, cnpj: str = "11222333000181") -> str:
    base = f"352703{cnpj}55001{numero:09d}1{numero:08d}"
    soma, peso = 0, 2
    for d in reversed(base):
        soma += (ord(d) - 48) * peso
        peso = 2 if peso == 9 else peso + 1
    resto = soma % 11
    return base + str(0 if resto < 2 else 11 - resto)


def nfe(numero: int = 1, emitente: str = "11222333000181", destino: str = "99888777000166",
        vprod: str = "100.00", total: str | None = None) -> bytes:  # fmt: skip
    return (
        f'<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe"><NFe><infNFe Id="NFe{chave(numero, emitente)}">'
        f"<ide><mod>55</mod><serie>1</serie><nNF>{numero}</nNF><dhEmi>2027-03-10T10:00:00-03:00</dhEmi>"
        f"<tpNF>1</tpNF></ide><emit><CNPJ>{emitente}</CNPJ></emit><dest><CNPJ>{destino}</CNPJ></dest>"
        f'<det nItem="1"><prod><cProd>P</cProd><xProd>Produto</xProd><NCM>19059090</NCM><CFOP>5102</CFOP>'
        f"<vProd>{vprod}</vProd></prod><imposto><ICMS><ICMS00><CST>00</CST></ICMS00></ICMS>"
        "<IBSCBS><CST>000</CST><cClassTrib>000001</cClassTrib></IBSCBS></imposto></det>"
        f"<total><ICMSTot><vProd>{total or vprod}</vProd></ICMSTot></total></infNFe></NFe>"
        "<protNFe><infProt><cStat>100</cStat></infProt></protNFe></nfeProc>"
    ).encode()


def sped(cnpj: str = "11222333000181") -> bytes:
    linhas = [
        f"|0000|017|0|01032027|31032027|EMPRESA FICTICIA|{cnpj}||SP|||||A|1|",
        "|0200|P|Produto|||UN|00|19059090||00||||",
    ]
    regs = {"0000": 1, "0200": 1, "9900": 4, "9999": 1}
    for r, n in sorted(regs.items()):
        linhas.append(f"|9900|{r}|{n}|")
    linhas.append(f"|9999|{len(linhas) + 1}|")
    return ("\r\n".join(linhas) + "\r\n").encode("latin-1")
