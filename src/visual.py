import json
import os
import time
from rich.console import Console

console = Console(highlight=False)
PASTA = os.getenv("RESULTADOS_DIR", os.path.join(os.path.dirname(__file__), "..", "resultados"))


def spark(valores):
    """Mini-gráfico de barras em texto."""
    if not valores:
        return ""
    blocos = "▁▂▃▄▅▆▇█"
    lo, hi = min(valores), max(valores)
    if hi == lo:
        return blocos[0] * len(valores)
    return "".join(blocos[int((v - lo) / (hi - lo) * 7)] for v in valores)


def salvar_resultado(nome, linhas):
    """Grava resultados/<nome>.json e regenera resultados/relatorio.md com tudo que já rodou."""
    os.makedirs(PASTA, exist_ok=True)
    with open(os.path.join(PASTA, f"{nome}.json"), "w", encoding="utf-8") as f:
        json.dump({"quando": time.strftime("%Y-%m-%d %H:%M:%S"), "linhas": linhas}, f,
                  ensure_ascii=False, indent=2)
    md = ["# Relatório de testes – Cenário 1 (sensores e atuador)", ""]
    for arq in sorted(os.listdir(PASTA)):
        if not arq.endswith(".json"):
            continue
        with open(os.path.join(PASTA, arq), encoding="utf-8") as f:
            d = json.load(f)
        md += [f"## {arq[:-5]}  ({d['quando']})", "", "| Critério | Resultado | Detalhe |", "| --- | --- | --- |"]
        for l in d["linhas"]:
            md.append(f"| {l['criterio']} | {'Passou' if l['ok'] else 'FALHOU'} | {l['detalhe']} |")
        md.append("")
    with open(os.path.join(PASTA, "relatorio.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md))
