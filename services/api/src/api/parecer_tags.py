"""Filtros do modelo do parecer."""

from django import template

from api.parecer_html import texto

register = template.Library()
register.filter("texto", texto, is_safe=True)
