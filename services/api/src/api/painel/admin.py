"""O que cada papel vê e muda no painel. As travas do banco valem mesmo se algo escapar aqui."""

from typing import Any

import psycopg
from banco.autenticacao import Acao, Papel, pode, sair
from banco.regras import RegraNaoEncontrada, revisar_regra
from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.db.models import QuerySet
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect

from api.acesso import CHAVE_DO_TOKEN, conexao, usuario_da_sessao
from api.painel.models import Cliente, Dispositivo, Norma, Regra, Usuario


class Painel(admin.AdminSite):
    site_header = "Agentico: painel do escritório"
    site_title = "Agentico"
    index_title = "Regras, cadastros e normas"

    def has_permission(self, request: HttpRequest) -> bool:
        return bool(request.user.is_authenticated and getattr(request.user, "is_staff", False))

    def login(self, request: HttpRequest, extra_context: Any = None) -> HttpResponse:
        """O login é um só, o do app: mesmo limite de tentativas e mesma sessão."""
        if request.user.is_authenticated:
            if self.has_permission(request):
                return HttpResponseRedirect("/admin/")
            raise PermissionDenied("O painel é do administrador e do contador responsável")
        return HttpResponseRedirect("/login?proximo=/admin/")

    def logout(  # type: ignore[override]
        self, request: HttpRequest, extra_context: Any = None
    ) -> HttpResponse:
        token = request.session.get(CHAVE_DO_TOKEN)
        if token:
            con = conexao(request)
            sair(con, token)
            con.commit()
        request.session.flush()
        return HttpResponseRedirect("/login")


painel = Painel(name="admin")
painel.disable_action("delete_selected")


class SoLeitura(admin.ModelAdmin):
    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False


@admin.register(Usuario, site=painel)
class UsuarioAdmin(SoLeitura):
    list_display = ("nome", "email", "papel")
    fields = ("nome", "email", "papel")
    ordering = ("nome",)


@admin.register(Cliente, site=painel)
class ClienteAdmin(SoLeitura):
    list_display = ("nome", "cnpj", "regime")
    list_filter = ("regime",)
    search_fields = ("nome", "cnpj")
    fields = ("nome", "cnpj", "regime")
    ordering = ("nome",)


@admin.register(Norma, site=painel)
class NormaAdmin(SoLeitura):
    list_display = ("__str__", "ementa", "vigencia_inicio", "vigencia_fim")
    search_fields = ("numero", "ementa")
    ordering = ("tipo", "ano", "numero")


@admin.register(Dispositivo, site=painel)
class DispositivoAdmin(SoLeitura):
    list_display = ("referencia", "norma", "vigencia_inicio", "vigencia_fim")
    list_select_related = ("norma",)
    search_fields = ("referencia", "texto")
    ordering = ("norma", "referencia")


class RegraForm(forms.ModelForm):
    class Meta:
        widgets = {"norma": forms.Textarea(attrs={"rows": 3, "cols": 80})}

    def clean_tributo(self) -> str:
        return str(self.cleaned_data["tributo"]).strip().upper()

    def clean(self) -> dict[str, Any]:
        dados = super().clean() or {}
        inicio, fim = dados.get("vigencia_inicio"), dados.get("vigencia_fim")
        if inicio and fim and fim < inicio:
            self.add_error("vigencia_fim", "O fim da vigência não pode ser antes do início")
        return dados


@admin.register(Regra, site=painel)
class RegraAdmin(admin.ModelAdmin):
    form = RegraForm
    list_display = (
        "tributo", "chave", "revisada", "valor_legivel", "vigencia_inicio", "vigencia_fim",
    )  # fmt: skip
    list_filter = ("tributo", ("revisado_por", admin.EmptyFieldListFilter))
    search_fields = ("tributo", "chave", "norma", "descricao")
    readonly_fields = ("revisado_por", "revisado_em")
    ordering = ("tributo", "chave", "-vigencia_inicio")
    actions = ("revisar",)

    @admin.display(description="valor", ordering="valor")
    def valor_legivel(self, obj: Regra) -> str:
        numero = f"{obj.valor.normalize():f}".replace(".", ",")
        return {"percentual": f"{numero}%", "reais": f"R$ {numero}"}.get(obj.unidade, numero)

    @admin.display(boolean=True, description="revisada")
    def revisada(self, obj: Regra) -> bool:
        return obj.esta_revisada

    def has_change_permission(self, request: HttpRequest, obj: Regra | None = None) -> bool:
        return obj is None or not obj.esta_revisada

    def has_delete_permission(self, request: HttpRequest, obj: Regra | None = None) -> bool:
        return obj is not None and not obj.esta_revisada

    def save_model(self, request: HttpRequest, obj: Regra, form: Any, change: bool) -> None:
        if not change:
            obj.escritorio_id = request.user.escritorio_id  # type: ignore[union-attr]
        super().save_model(request, obj, form, change)

    def has_revisar_permission(self, request: HttpRequest) -> bool:
        return pode(Papel(request.user.papel), Acao.REVISAR_REGRA)  # type: ignore[union-attr]

    def render_change_form(self, request: HttpRequest, context: Any, *args: Any, **kwargs: Any) -> Any:
        """O botão de revisar fica na própria regra, onde o contador lê a norma."""
        regra = kwargs.get("obj")
        pendente = regra is not None and not regra.esta_revisada
        context["pode_revisar"] = pendente and self.has_revisar_permission(request)
        context["so_o_contador_revisa"] = pendente and not context["pode_revisar"]
        return super().render_change_form(request, context, *args, **kwargs)

    def response_change(self, request: HttpRequest, obj: Regra) -> HttpResponse:
        if "_revisar" in request.POST:
            if not self.has_revisar_permission(request):
                raise PermissionDenied("Só o contador responsável revisa regras")
            if self._revisar_uma(request, obj):
                self.message_user(request, f"{obj}: revisada. Agora não pode mais ser alterada.")
            return self.response_post_save_change(request, obj)
        return super().response_change(request, obj)

    def _revisar_uma(self, request: HttpRequest, regra: Regra) -> bool:
        """Usa a transação do próprio painel: enxerga o que o formulário acabou de gravar."""
        usuario = usuario_da_sessao(request)
        assert usuario is not None
        connection.ensure_connection()
        con: psycopg.Connection = connection.connection
        try:
            revisar_regra(con, usuario, regra.id)
        except RegraNaoEncontrada:
            self.message_user(request, f"{regra}: já estava revisada", messages.WARNING)
        except psycopg.errors.ExclusionViolation:
            self.message_user(
                request, f"{regra}: já existe regra revisada para as mesmas datas", messages.ERROR
            )
        else:
            self.log_change(request, regra, "Regra revisada")
            return True
        return False

    @admin.action(description="Marcar como revisada: conferi o valor com a norma", permissions=["revisar"])
    def revisar(self, request: HttpRequest, regras: QuerySet[Regra]) -> None:
        feitas = sum(self._revisar_uma(request, regra) for regra in regras)
        if feitas:
            self.message_user(request, f"{feitas} regra(s) revisada(s). Agora não podem mais ser alteradas.")
