import sys

from calculo.executor import relatorio

texto, tudo_certo = relatorio()
print(texto)
sys.exit(0 if tudo_certo else 1)
