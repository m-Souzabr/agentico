"""Modelos sobre as tabelas que as migrações SQL criam. O Django nunca altera estas tabelas.

Só entram as colunas de que o painel precisa. Documentos, notas e pareceres de clientes ficam
de fora de propósito: o painel não mostra conteúdo de cliente.
"""

import uuid

from banco.autenticacao import Papel
from django.contrib.auth.models import AbstractBaseUser
from django.db import models
from django.db.models.functions import Now


class Usuario(AbstractBaseUser):
    password = None  # type: ignore[assignment]  # a senha fica em `credencial`, fora do painel
    last_login = None

    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    escritorio_id = models.UUIDField(editable=False)
    email = models.TextField("e-mail")
    nome = models.TextField()
    papel = models.TextField(
        choices=[
            ("administrador", "Administrador"),
            ("contador_responsavel", "Contador responsável"),
            ("usuario", "Usuário"),
        ]
    )

    USERNAME_FIELD = "email"
    is_active = True

    class Meta:
        managed = False
        db_table = "usuario"
        verbose_name = "usuário"
        verbose_name_plural = "usuários"

    def __str__(self) -> str:
        return self.nome

    def get_short_name(self) -> str:
        return str(self.nome)

    def has_usable_password(self) -> bool:
        return False  # esconde "alterar senha": o painel não mexe em credenciais

    @property
    def is_staff(self) -> bool:
        return self.papel in (Papel.ADMINISTRADOR.value, Papel.CONTADOR_RESPONSAVEL.value)

    # Quem decide o que cada um vê e muda são as classes de `admin.py`.
    def has_perm(self, perm: str, obj: object = None) -> bool:
        return self.is_staff

    def has_module_perms(self, app_label: str) -> bool:
        return self.is_staff


class Cliente(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    escritorio_id = models.UUIDField(editable=False)
    nome = models.TextField()
    cnpj = models.TextField("CNPJ", null=True)
    regime = models.TextField(
        null=True,
        choices=[("simples", "Simples Nacional"), ("presumido", "Lucro Presumido"), ("real", "Lucro Real")],
    )

    class Meta:
        managed = False
        db_table = "cliente"

    def __str__(self) -> str:
        return self.nome


class Regra(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    escritorio_id = models.UUIDField(editable=False)
    cliente = models.ForeignKey(
        Cliente,
        models.PROTECT,
        null=True,
        blank=True,
        help_text="Só quando a regra vale para um único cliente",
    )
    tributo = models.CharField(max_length=40)
    chave = models.CharField(max_length=200)
    valor = models.DecimalField(max_digits=20, decimal_places=8)
    unidade = models.CharField(
        max_length=20, choices=[("percentual", "Percentual"), ("reais", "Reais"), ("fator", "Fator")]
    )
    norma = models.CharField(max_length=500, help_text="Lei, artigo e inciso que definem o valor")
    descricao = models.TextField("descrição")
    vigencia_inicio = models.DateField("início da vigência")
    vigencia_fim = models.DateField("fim da vigência", null=True, blank=True)
    revisado_por = models.ForeignKey(
        Usuario, models.PROTECT, db_column="revisado_por", null=True, editable=False
    )
    revisado_em = models.DateTimeField(null=True, editable=False)
    criado_em = models.DateTimeField(db_default=Now(), editable=False)

    class Meta:
        managed = False
        db_table = "regra"
        verbose_name = "regra fiscal"
        verbose_name_plural = "regras fiscais"

    def __str__(self) -> str:
        return f"{self.tributo} / {self.chave}"

    @property
    def esta_revisada(self) -> bool:
        return self.revisado_em is not None


class Norma(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    tipo = models.TextField()
    numero = models.TextField("número")
    ano = models.IntegerField()
    ementa = models.TextField()
    fonte_url = models.TextField("fonte")
    vigencia_inicio = models.DateField("início da vigência")
    vigencia_fim = models.DateField("fim da vigência", null=True)

    class Meta:
        managed = False
        db_table = "norma"

    def __str__(self) -> str:
        return f"{self.tipo} {self.numero}/{self.ano}"


class Dispositivo(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    norma = models.ForeignKey(Norma, models.PROTECT)
    referencia = models.TextField("referência")
    texto = models.TextField()
    fonte_url = models.TextField("fonte")
    vigencia_inicio = models.DateField("início da vigência")
    vigencia_fim = models.DateField("fim da vigência", null=True)

    class Meta:
        managed = False
        db_table = "dispositivo"

    def __str__(self) -> str:
        return self.referencia
