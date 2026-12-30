"""CNPJ numérico e alfanumérico (12 posições de 0-9/A-Z e 2 dígitos verificadores numéricos)."""

import re

_PESOS_1 = (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
_PESOS_2 = (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
_FORMATO = re.compile(r"^[0-9A-Z]{12}[0-9]{2}$")


class CnpjInvalido(ValueError):
    pass


def normalizar(texto: str) -> str:
    """Tira pontos, barra, hífen e espaços e põe em maiúsculas."""
    return re.sub(r"[.\-/\s]", "", texto).upper()


def _dv(base: str, pesos: tuple[int, ...]) -> int:
    soma = sum((ord(c) - 48) * p for c, p in zip(base, pesos, strict=True))
    resto = soma % 11
    return 0 if resto < 2 else 11 - resto


def validar(texto: str) -> str:
    """Devolve o CNPJ normalizado ou levanta `CnpjInvalido`."""
    cnpj = normalizar(texto)
    if not _FORMATO.match(cnpj):
        raise CnpjInvalido("O CNPJ tem 14 posições: 12 letras ou números e 2 dígitos")
    if len(set(cnpj)) == 1:
        raise CnpjInvalido("CNPJ inválido")
    d1 = _dv(cnpj[:12], _PESOS_1)
    d2 = _dv(cnpj[:12] + str(d1), _PESOS_2)
    if cnpj[12:] != f"{d1}{d2}":
        raise CnpjInvalido("Os dígitos verificadores do CNPJ não conferem")
    return cnpj


def formatar(cnpj: str) -> str:
    return f"{cnpj[:2]}.{cnpj[2:5]}.{cnpj[5:8]}/{cnpj[8:12]}-{cnpj[12:]}"
