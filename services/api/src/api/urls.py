from django.urls import include, path, re_path

from api import views
from api.painel.admin import painel

rotas = [
    path("saude", views.saude),
    path("sessao", views.sessao),
    path("login", views.login),
    path("logout", views.logout),
    path("eu", views.eu),
    path("clientes", views.clientes),
    path("clientes/<uuid:cliente_id>", views.cliente),
    path("clientes/<uuid:cliente_id>/documentos", views.documentos),
    path("clientes/<uuid:cliente_id>/documentos/<uuid:documento_id>/arquivo", views.baixar),
    path("clientes/<uuid:cliente_id>/importacao", views.importacao),
    path("clientes/<uuid:cliente_id>/dominio", views.dominio),
    path("clientes/<uuid:cliente_id>/notas", views.notas),
    path("normas", views.normas),
    path("normas/busca", views.busca_de_normas),
    path("pareceres", views.pareceres),
    path("pareceres/<uuid:parecer_id>", views.parecer),
    path("pareceres/<uuid:parecer_id>/arquivo", views.parecer_md),
    path("resposta-de-teste", views.resposta_de_teste),
    re_path(r"^", views.rota_desconhecida),
]

urlpatterns = [
    path("api/", include(rotas)),
    path("admin/", painel.urls),
    # Qualquer outro endereço é uma página da interface, que o React resolve.
    re_path(r"^(?!api(?:/|$)|admin(?:/|$)|static/|assets/).*$", views.interface),
]
