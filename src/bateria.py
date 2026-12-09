"""Modelo simples da autonomia da bateria 18650 (critério 'Autonomia da bateria').
Todos os números abaixo são PREMISSAS típicas: troque pelos valores do datasheet do módulo comprado."""
import argparse, os, sys
sys.path.insert(0, os.path.dirname(__file__))
from rich import box
from rich.table import Table
from visual import console, salvar_resultado

p = argparse.ArgumentParser()
p.add_argument("--capacidade", type=float, default=2600, help="mAh nominal da célula 18650")
p.add_argument("--utilizavel", type=float, default=0.8, help="fração utilizável da capacidade")
p.add_argument("--ativo_ma", type=float, default=160, help="ESP32 com Wi-Fi + MQTT/TLS transmitindo")
p.add_argument("--ativo_s", type=float, default=4, help="segundos acordado por evento (conectar + publicar)")
p.add_argument("--sleep_chip_ma", type=float, default=0.01, help="deep sleep do chip/placa otimizada")
p.add_argument("--sleep_devkit_ma", type=float, default=5, help="deep sleep de um DevKit (regulador + USB-serial)")
p.add_argument("--queda_ma", type=float, default=30, help="Z1–Z4 em queda de energia: Wi-Fi conectado em modem-sleep")
p.add_argument("--pir_ma", type=float, default=0.065)
a = p.parse_args()

cap = a.capacidade * a.utilizavel
console.print(f"[bold]Bateria 18650: {a.capacidade:.0f} mAh nominais, {cap:.0f} mAh utilizáveis[/]\n"
              "[dim]Premissas típicas; confirme no datasheet do módulo e do ESP32.[/]\n")

t = Table(box=box.SIMPLE_HEAD, title="G1 (portão): deep sleep, acorda quando o portão abre")
t.add_column("Aberturas/dia", justify="right")
t.add_column("Placa otimizada")
t.add_column("DevKit (regulador + USB-serial)")
linhas, ref = [], None
for n in (10, 50, 200):
    ativo_h = n * a.ativo_s / 3600
    cols = []
    for sleep in (a.sleep_chip_ma, a.sleep_devkit_ma):
        media = (a.ativo_ma * ativo_h + sleep * (24 - ativo_h)) / 24
        dias = cap / media / 24
        cols.append(dias)
    barra = lambda d: "█" * min(30, int(d / 365 * 30) + 1)
    t.add_row(str(n), f"[green]{cols[0]:.0f} dias[/] {barra(cols[0])}", f"[yellow]{cols[1]:.0f} dias[/] {barra(cols[1])}")
    linhas.append({"criterio": f"G1 com {n} aberturas/dia", "ok": True,
                   "detalhe": f"placa otimizada {cols[0]:.0f} dias; DevKit {cols[1]:.0f} dias"})
console.print(t)

horas = cap / (a.queda_ma + a.pir_ma)
console.print(f"[bold]Z1–Z4 em queda de energia[/] (Wi-Fi conectado, {a.queda_ma:.0f} mA): "
              f"[bold]{horas:.0f} horas[/] ≈ {horas / 24:.1f} dias de reserva")
linhas.append({"criterio": "Z1–Z4 em queda de energia", "ok": True, "detalhe": f"{horas:.0f} h de reserva"})
console.print("[dim]Leitura: o que decide a autonomia do G1 é a corrente de deep sleep da placa, não a bateria.[/]")
salvar_resultado("bateria", linhas)
