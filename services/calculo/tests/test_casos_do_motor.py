"""Roda cada caso de referência de `casos/` contra o motor. Todos precisam acertar ao centavo."""

import pytest

from calculo.casos import carregar_casos
from calculo.executor import conferir

CASOS = carregar_casos()


@pytest.mark.parametrize("caso", CASOS, ids=[c.id for c in CASOS])
def test_caso_de_referencia(caso: object) -> None:
    from calculo.casos import Caso

    assert isinstance(caso, Caso)
    assert conferir(caso) == []
