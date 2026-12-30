"""Esquema e acesso ao PostgreSQL, com isolamento por escritório e por cliente."""

from banco.migrar import aplicar_migracoes
from banco.sessao import abrir_sessao

__all__ = ["aplicar_migracoes", "abrir_sessao"]
