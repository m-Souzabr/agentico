"""Ponto de entrada: `uvicorn api.asgi:application`."""

import os
from collections.abc import Awaitable, Callable
from typing import Any, cast

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "api.settings")

Mensagem = dict[str, Any]
Receber = Callable[[], Awaitable[Mensagem]]
Enviar = Callable[[Mensagem], Awaitable[None]]
App = Callable[[Mensagem, Receber, Enviar], Awaitable[None]]

# 300 MB de arquivos, mais folga para os cabeçalhos de cada parte do envio.
MAX_BYTES_DO_PEDIDO = 302 * 1024 * 1024


def limitar_corpo(app: App, maximo: int = MAX_BYTES_DO_PEDIDO) -> App:
    """O Django em ASGI grava o corpo inteiro em disco antes de olhar o login: barra o excesso aqui."""

    async def limitado(scope: Mensagem, receive: Receber, send: Enviar) -> None:
        if scope["type"] != "http":
            return await app(scope, receive, send)
        declarado = dict(scope["headers"]).get(b"content-length", b"0")
        if not declarado.isdigit() or int(declarado) > maximo:
            corpo = b'{"detail": "Os arquivos passam de 300 MB no total"}'
            cabecalhos = [(b"content-type", b"application/json"), (b"connection", b"close")]
            await send({"type": "http.response.start", "status": 413, "headers": cabecalhos})
            await send({"type": "http.response.body", "body": corpo})
            return None
        recebido = 0

        async def contar() -> Mensagem:
            nonlocal recebido
            mensagem = await receive()
            recebido += len(mensagem.get("body", b""))
            return {"type": "http.disconnect"} if recebido > maximo else mensagem

        return await app(scope, contar, send)

    return limitado


application = limitar_corpo(cast(App, get_asgi_application()))
