"""Cenários ponta a ponta com sensores simulados. Mostra cada passo, mede latência/perda e
grava resultados/relatorio.md com a tabela de critérios de sucesso.
Pré-requisito: broker, atuador e monitor no ar (make up). Use --completo para incluir a janela de 30 s."""
import argparse, os, statistics, subprocess, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import threading, json
from rich import box
from rich.panel import Panel
from rich.progress import BarColumn, Progress, TextColumn
from rich.table import Table
from comum import ZONAS, T_SENSOR, T_STATUS, T_ESTADO, T_MODO, T_CMD, conectar, conectar_e_esperar, publicar
from sensor_sim import Sensor
from visual import console, salvar_resultado, spark

SRC = os.path.join(os.path.dirname(__file__), "..", "src")
DESLIGA_APOS = float(os.getenv("TESTE_DESLIGA_APOS", "10"))
resultados = []


class Observador:
    """Cliente 'monitor' que guarda tudo que passa em casa/# com a hora de chegada."""

    def __init__(self):
        self.msgs, self.lock = [], threading.Lock()
        self.c = conectar("monitor")
        self.c.on_message = self._msg
        rc = conectar_e_esperar(self.c, subs=[("casa/#", 1)])
        if rc is None or rc.is_failure:
            sys.exit(f"Observador não conectou: {rc}")
        time.sleep(0.5)  # deixa chegarem as mensagens retidas

    def _msg(self, c, ud, m):
        try:
            d = json.loads(m.payload)
        except ValueError:
            d = None
        with self.lock:
            self.msgs.append((time.time(), m.topic, d))

    def marca(self):
        with self.lock:
            return len(self.msgs)

    def lista(self, desde=0):
        with self.lock:
            return list(self.msgs[desde:])

    def esperar(self, pred, timeout=3.0, desde=0):
        fim = time.time() + timeout
        while True:
            for t, top, d in self.lista(desde):
                if pred(top, d):
                    return t, top, d
            if time.time() > fim:
                return None
            time.sleep(0.03)


def estado(**cond):
    return lambda top, d: top == T_ESTADO and isinstance(d, dict) and all(d.get(k) == v for k, v in cond.items())


def passo(txt):
    console.print(f"  [dim]→[/] {txt}")


def registra(criterio, ok, detalhe):
    resultados.append({"criterio": criterio, "ok": bool(ok), "detalhe": detalhe})
    console.print(f"  {'[bold green]✔ PASSOU[/]' if ok else '[bold red]✘ FALHOU[/]'}  {criterio}  [dim]{detalhe}[/]")


def resetar(obs, ctrl, modo="presente"):
    publicar(ctrl, T_MODO, modo, retain=True)
    m = obs.marca()
    publicar(ctrl, T_CMD, "reset")
    return obs.esperar(estado(nivel=0, modo=modo), 4, m)


def espera_com_barra(segundos, texto):
    with Progress(TextColumn("  " + texto), BarColumn(), TextColumn("{task.completed:.0f}/{task.total:.0f}s"),
                  console=console, transient=True) as prog:
        tarefa = prog.add_task("", total=segundos)
        t0 = time.time()
        while time.time() - t0 < segundos:
            prog.update(tarefa, completed=time.time() - t0)
            time.sleep(0.2)


# ---------------------------------------------------------------- cenários
def entrega(obs, sensores, n=20):
    console.rule("[bold]1. Entrega por zona (QoS 1): perda e latência")
    t = Table(box=box.SIMPLE_HEAD)
    for col in ("Zona", "Enviados", "Recebidos", "Perdas", "Lat. média", "p95", "Máx", "Latência (cada evento)"):
        t.add_column(col)
    todas, perdas_tot = [], 0
    with Progress(TextColumn("  enviando {task.description}"), BarColumn(), TextColumn("{task.completed}/{task.total}"),
                  console=console, transient=True) as prog:
        for z in ZONAS:
            tarefa = prog.add_task(z.upper(), total=n)
            m = obs.marca()
            for _ in range(n):
                sensores[z].enviar("porta")  # reed: no modo presente não aciona o atuador
                prog.advance(tarefa)
                time.sleep(0.03)
            obs.esperar(lambda top, d: False, 1.0, m)  # janela para chegarem as últimas
            ev = [(tr, d) for tr, top, d in obs.lista(m) if top == T_SENSOR.format(z) and isinstance(d, dict)]
            seqs = {d["seq"] for _, d in ev}
            lats = [(tr - d["ts"]) * 1000 for tr, d in ev]
            perdas = n - len(seqs)
            perdas_tot += perdas
            todas += lats
            if lats:
                t.add_row(z.upper(), str(n), str(len(seqs)), f"[red]{perdas}[/]" if perdas else "[green]0[/]",
                          f"{statistics.mean(lats):.1f} ms",
                          f"{sorted(lats)[int(len(lats) * .95) - 1]:.1f} ms", f"{max(lats):.1f} ms", spark(lats))
            else:
                t.add_row(z.upper(), str(n), "0", f"[red]{n}[/]", "-", "-", "-", "")
    console.print(t)
    registra("Evento de cada zona chega ao servidor sem perda", perdas_tot == 0,
             f"{len(ZONAS) * n} eventos enviados, {perdas_tot} perdidos (QoS 1)")
    if todas:
        registra("Latência e perda de mensagens medidas", True,
                 f"latência média {statistics.mean(todas):.1f} ms, máx {max(todas):.1f} ms (campos seq e ts)")
    else:
        registra("Latência e perda de mensagens medidas", False, "nenhum evento recebido")


def nivel1(obs, ctrl, sensores):
    console.rule("[bold]2. Nível 1: um PIR só acende a luz da zona")
    resetar(obs, ctrl)
    m = obs.marca()
    passo("z1 detecta movimento (1 voto)")
    sensores["z1"].enviar("pir")
    got = obs.esperar(estado(nivel=1), 3, m)
    ok = bool(got) and got[2]["luz"] == ["z1"] and got[2]["sirene"] == "off"
    indevido = obs.esperar(estado(nivel=2), 1.5, m)
    registra("Nível 1: 1 voto acende só a luz da zona", ok and not indevido,
             "luz de z1 acesa, sirene desligada" if ok and not indevido else f"estado recebido: {got[2] if got else 'nenhum'}")


def nivel2(obs, ctrl, sensores):
    console.rule("[bold]3. Nível 2: duas zonas em até 30 s")
    resetar(obs, ctrl)
    m = obs.marca()
    passo("z1 detecta movimento")
    sensores["z1"].enviar("pir")
    time.sleep(0.3)
    passo("z2 detecta movimento (2º voto, zona diferente)")
    ev = sensores["z2"].enviar("pir")
    got = obs.esperar(estado(nivel=2, sirene="on", refletores="on"), 3, m)
    registra("Nível 2 com duas zonas aciona o atuador", bool(got),
             f"sirene e refletores ON {(got[0] - ev['ts']) * 1000:.0f} ms após o 2º evento" if got else "atuador não ligou")
    if not got:
        return None
    passo("novo cliente conecta depois e lê o estado retido")
    visto = {}
    novo = conectar("monitor")
    novo.on_message = lambda c, ud, msg: visto.update(ret=msg.retain, d=json.loads(msg.payload))
    conectar_e_esperar(novo, subs=[(T_ESTADO, 1)])
    time.sleep(1.0)
    novo.loop_stop()
    ok = bool(visto) and visto["ret"] and visto["d"].get("sirene") == "on"
    registra("Atuador confirma o estado da sirene e dos refletores", ok,
             "estado publicado com retain: sirene on, refletores on" if ok else "estado retido não encontrado")
    return got[0]


def auto_off(obs, t_on):
    console.rule("[bold]4. Sirene desliga sozinha")
    passo(f"aguardando até {DESLIGA_APOS:.0f} s sem novos eventos")
    m = obs.marca()
    fim = time.time() + DESLIGA_APOS + 4
    got = None
    with Progress(TextColumn("  tempo até desligar"), BarColumn(), TextColumn("{task.completed:.0f}/{task.total:.0f}s"),
                  console=console, transient=True) as prog:
        tarefa = prog.add_task("", total=DESLIGA_APOS)
        while time.time() < fim and not got:
            prog.update(tarefa, completed=min(time.time() - t_on, DESLIGA_APOS))
            got = obs.esperar(estado(nivel=0, sirene="off"), 0.2, m)
    registra("Sirene desliga após um tempo sem comando", bool(got),
             f"desligou {got[0] - t_on:.1f} s depois de ligar" if got else "sirene continuou ligada")


def portas(obs, ctrl, sensores):
    console.rule("[bold]5. Porta/portão: modo Presente x Ausente")
    resetar(obs, ctrl, "presente")
    m = obs.marca()
    passo("modo PRESENTE: portão abre")
    sensores["g1"].enviar("portao")
    indevido = obs.esperar(estado(nivel=2), 1.5, m)
    registra("Abertura em modo Presente não dispara a sirene", indevido is None,
             "sirene continuou desligada" if indevido is None else "sirene ligou indevidamente")
    got = resetar(obs, ctrl, "ausente")
    passo("modo AUSENTE: portão abre")
    m = obs.marca()
    ev = sensores["g1"].enviar("portao")
    got = obs.esperar(estado(nivel=2, modo="ausente"), 3, m)
    registra("Abertura em modo Ausente já vale nível 2", bool(got),
             f"sirene ON {(got[0] - ev['ts']) * 1000:.0f} ms após a abertura" if got else "atuador não ligou")
    resetar(obs, ctrl, "presente")


def sabotagem(obs, sensores):
    console.rule("[bold]6. Sabotagem (Last Will)")
    m = obs.marca()
    passo("z3 é derrubado sem DISCONNECT")
    subprocess.run([sys.executable, os.path.join(SRC, "sensor_sim.py"), "--zona", "z3", "--sabotar"],
                   capture_output=True, timeout=20)
    got = obs.esperar(lambda top, d: top == T_STATUS.format("z3") and isinstance(d, dict) and d.get("status") == "offline", 5, m)
    registra("Sabotagem gera aviso (LWT)", bool(got),
             f"status offline de z3 publicado pelo broker em {(got[0] - obs.lista(m)[0][0]) * 1000:.0f} ms" if got else "nenhum aviso recebido")
    sensores["z3"].status("online")


def janela(obs, ctrl, sensores):
    console.rule("[bold]7. Janela de 30 s")
    resetar(obs, ctrl)
    passo("z1 detecta; z2 só detecta 31 s depois")
    sensores["z1"].enviar("pir")
    espera_com_barra(31, "esperando a janela expirar")
    m = obs.marca()
    sensores["z2"].enviar("pir")
    indevido = obs.esperar(estado(nivel=2), 2, m)
    registra("Votos fora da janela de 30 s não somam", indevido is None,
             "z2 sozinho gerou só nível 1" if indevido is None else "sirene ligou com votos fora da janela")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--completo", action="store_true", help="inclui o teste da janela de 30 s (+35 s)")
    a = p.parse_args()

    console.print(Panel("[bold]Cenário 1 · testes com sensores simulados[/]\nsensores → broker (TLS) → atuador → estado", box=box.ROUNDED))
    obs = Observador()
    ctrl = conectar("controle")
    if (conectar_e_esperar(ctrl) or None) is None:
        sys.exit("controle não conectou")
    passo("verificando se o atuador está no ar")
    if not resetar(obs, ctrl):
        console.print("[bold red]✘ O atuador não respondeu. Rode `make up` e confira `docker compose logs atuador`.[/]")
        sys.exit(2)
    console.print("  [green]✔[/] atuador respondeu")
    sensores = {z: Sensor(z) for z in ZONAS}
    for s in sensores.values():
        s.conectar()

    try:
        entrega(obs, sensores)
        nivel1(obs, ctrl, sensores)
        t_on = nivel2(obs, ctrl, sensores)
        if t_on:
            auto_off(obs, t_on)
        portas(obs, ctrl, sensores)
        sabotagem(obs, sensores)
        if a.completo:
            janela(obs, ctrl, sensores)
    finally:
        resetar(obs, ctrl)
        for s in sensores.values():
            s.fechar()

    console.rule("[bold]Resumo")
    t = Table(box=box.SIMPLE_HEAD)
    t.add_column("Critério")
    t.add_column("Resultado")
    t.add_column("Detalhe", overflow="fold")
    for r in resultados:
        t.add_row(r["criterio"], "[green]✔ Passou[/]" if r["ok"] else "[bold red]✘ FALHOU[/]", r["detalhe"])
    console.print(t)
    ok = sum(r["ok"] for r in resultados)
    cor = "green" if ok == len(resultados) else "red"
    console.print(Panel(f"[bold {cor}]{ok}/{len(resultados)} critérios passaram[/]   relatório: resultados/relatorio.md", box=box.ROUNDED))
    salvar_resultado("teste_cenarios", resultados)
    sys.exit(0 if ok == len(resultados) else 1)


if __name__ == "__main__":
    main()
