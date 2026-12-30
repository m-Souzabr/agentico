import pytest

from banco.ambiente import (
    Ambiente,
    AmbienteInseguro,
    ambiente_atual,
    conectar,
    validar_url,
)

DEV, PROD = Ambiente.DESENVOLVIMENTO, Ambiente.PRODUCAO


def test_ambiente_padrao_e_desenvolvimento() -> None:
    assert ambiente_atual({}) is DEV
    assert ambiente_atual({"AGENTICO_AMBIENTE": "Producao"}) is PROD
    with pytest.raises(AmbienteInseguro):
        ambiente_atual({"AGENTICO_AMBIENTE": "prod-ish"})


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://u:p@localhost:5432/agentico",
        "postgresql://u:p@127.0.0.1/agentico",
        "postgresql:///agentico?host=/tmp",
    ],
)
def test_desenvolvimento_aceita_banco_local(url: str) -> None:
    validar_url(url, DEV)


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://u:p@roundhouse.proxy.rlwy.net:1234/railway",
        "postgresql://u:p@db.internal.railway.internal/x",
        "postgresql://u:p@meu-rds.abc.sa-east-1.rds.amazonaws.com/x",
        "postgresql:///x?host=algo.proxy.rlwy.net",
    ],
)
def test_desenvolvimento_recusa_banco_de_nuvem(url: str) -> None:
    with pytest.raises(AmbienteInseguro):
        validar_url(url, DEV)


def test_desenvolvimento_recusa_hosts_de_producao_configurados() -> None:
    with pytest.raises(AmbienteInseguro):
        validar_url(
            "postgresql://u:p@banco.escritorio.com.br/x",
            DEV,
            frozenset({"banco.escritorio.com.br"}),
        )
    validar_url("postgresql://u:p@banco.escritorio.com.br/x", DEV)  # sem a lista, não há como saber


def test_producao_exige_banco_remoto_e_conexao_criptografada() -> None:
    validar_url("postgresql://u:p@banco.exemplo.com/x?sslmode=require", PROD)
    with pytest.raises(AmbienteInseguro):
        validar_url("postgresql://u:p@localhost/x?sslmode=require", PROD)
    with pytest.raises(AmbienteInseguro):
        validar_url("postgresql://u:p@banco.exemplo.com/x", PROD)
    with pytest.raises(AmbienteInseguro):
        validar_url("postgresql://u:p@banco.exemplo.com/x?sslmode=disable", PROD)


def test_conectar_recusa_producao_vinda_de_ambiente_de_desenvolvimento() -> None:
    env = {"AGENTICO_DATABASE_URL": "postgresql://u:p@x.proxy.rlwy.net/railway"}
    with pytest.raises(AmbienteInseguro):
        conectar(env)
    with pytest.raises(AmbienteInseguro):
        conectar({})
