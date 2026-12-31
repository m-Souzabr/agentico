from django.urls import include, path, re_path

from api import importar_clientes, views, workflows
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
    path("importacoes", importar_clientes.lista),
    path("importacoes/<uuid:importacao_id>/empresas", importar_clientes.empresas),
    path("importacoes/<uuid:importacao_id>/empresas/<uuid:empresa_id>", importar_clientes.empresa),
    path("importacoes/<uuid:importacao_id>/arquivos", importar_clientes.arquivos),
    path("importacoes/<uuid:importacao_id>/arquivos/<uuid:arquivo_id>/ligar", importar_clientes.ligar),
    path("importacoes/<uuid:importacao_id>/arquivos/<uuid:arquivo_id>/remover", importar_clientes.remover),
    path("importacoes/<uuid:importacao_id>/respostas", importar_clientes.responder),
    path("importacoes/<uuid:importacao_id>/adicionar", importar_clientes.adicionar),
    path("importacoes/<uuid:importacao_id>/desfazer", importar_clientes.desfazer),
    path("importacoes/<uuid:importacao_id>/descartar", importar_clientes.descartar),
    path("regras/importacao", views.importar_planilha_de_regras),
    path("normas", views.normas),
    path("normas/busca", views.busca_de_normas),
    path("workflows", workflows.workflows),
    path("workflows/<uuid:andamento_id>", workflows.workflow),
    path("workflows/<uuid:andamento_id>/salvar", workflows.salvar),
    path("workflows/<uuid:andamento_id>/perguntas/<str:chave>", workflows.responder),
    path("workflows/<uuid:andamento_id>/etapas/<int:numero>/executar", workflows.executar),
    path("workflows/<uuid:andamento_id>/etapas/<int:numero>/concluir", workflows.concluir),
    path("workflows/<uuid:andamento_id>/ordem", workflows.ordem),
    path("carteira/prioridades", workflows.prioridades),
    path("workflows/<uuid:andamento_id>/aprovar", workflows.aprovar),
    path("workflows/<uuid:andamento_id>/devolver", workflows.devolver),
    path("workflows/<uuid:andamento_id>/desfazer", workflows.desfazer),
    path("noticias", views.noticias),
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
