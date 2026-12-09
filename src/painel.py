"""Painel ao vivo no terminal: planta da casa, zonas, atuador e log de eventos.
Uso: docker compose run --rm painel   (Ctrl+C para sair)"""
import collections, json, os, sys, threading, time
sys.path.insert(0, os.path.dirname(__file__))
from rich import box
from rich.console import Group
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from comum import HOST, PORT, ZONAS, T_ESTADO, conectar, conectar_e_esperar

# nome, x, y (metros) – posições do documento de requisitos
LOCAIS = {"g1": ("Portão", 11, 0.5), "z1": ("Frente", 10.5, 9.5), "z2": ("Corredor dir.", 10.5, 15),
          "z3": ("Corredor esq.", 1.5, 15), "z4": ("Fundos", 9, 21)}
ATUADOR_POS = (4, 9)
RECENTE = 4.0  # segundos que a zona fica "DETECTOU"

lock = threading.Lock()
zonas = {z: dict(status=None, ultimo=0.0, tipo="-", n=0, seq=0, bat=None, lat=None, perdas=0) for z in ZONAS}
estado = {}
log = collections.deque(maxlen=12)
conectado = False


def _log(txt):
    log.append(f"[dim]{time.strftime('%H:%M:%S')}[/] {txt}")


def processar(topico, payload, agora=None):
    """Atualiza o estado a partir de uma mensagem MQTT (também usado para testar sem broker)."""
    global estado
    agora = agora or time.time()
    try:
        d = json.loads(payload)
    except ValueError:
        d = None
    partes = topico.split("/")
    with lock:
        if topico == T_ESTADO and isinstance(d, dict):
            antes = estado.get("nivel")
            estado = d
            if antes != d.get("nivel") or not log:
                cor = {0: "green", 1: "yellow", 2: "bold red"}.get(d.get("nivel"), "white")
                _log(f"[{cor}]ATUADOR nível {d.get('nivel')}[/] sirene={d.get('sirene')} · {d.get('motivo', '')}")
        elif len(partes) == 4 and partes[1] == "sensor" and partes[3] == "status" and partes[2] in zonas and isinstance(d, dict):
            z = zonas[partes[2]]
            antes = z["status"]
            z["status"] = d.get("status")
            if antes != z["status"]:
                cor = {"online": "green", "desligado": "grey70"}.get(z["status"], "bold red")
                _log(f"[{cor}]{partes[2].upper()} {z['status']}[/]" + ("  ⚠ possível sabotagem (LWT)" if z["status"] == "offline" else ""))
        elif len(partes) == 3 and partes[1] == "sensor" and partes[2] in zonas and isinstance(d, dict) and "seq" in d:
            z = zonas[partes[2]]
            if d["seq"] == 1:
                z["seq"] = 0
            if d["seq"] > z["seq"] + 1:
                z["perdas"] += d["seq"] - z["seq"] - 1
            z.update(ultimo=agora, tipo=d.get("tipo", "-"), seq=d["seq"], bat=d.get("bateria"),
                     lat=(agora - d.get("ts", agora)) * 1000)
            z["n"] += 1
            if z["status"] is None:
                z["status"] = "online"
            _log(f"[yellow]{partes[2].upper()} {d.get('tipo')}[/] seq={d['seq']} lat={z['lat']:.0f}ms")


def estilo_zona(z, agora):
    s = zonas[z]
    if s["status"] == "offline":
        return "bold white on red"
    if agora - s["ultimo"] < RECENTE:
        return "bold black on yellow"
    if s["status"] == "online":
        return "bold black on green"
    return "dim white on grey23"


def planta(agora):
    W, H = 30, 12
    grade = [[(" ", "") for _ in range(W)] for _ in range(H)]

    def poe(x, y, txt, est):
        col, lin = int(x * 2 + 0.5) - 1, int(y / 2 + 0.5)
        for i, ch in enumerate(txt):
            if 0 <= col + i < W and 0 <= lin < H:
                grade[lin][col + i] = (ch, est)

    for z, (_, x, y) in LOCAIS.items():
        poe(x, y, z.upper(), estilo_zona(z, agora))
    n = estado.get("nivel")
    est_at = {2: "bold white on red", 1: "bold black on yellow"}.get(n, "bold white on blue")
    poe(*ATUADOR_POS, "AT", est_at)
    t = Text()
    for lin in grade:
        for ch, est in lin:
            t.append(ch, style=est or None)
        t.append("\n")
    t.append("\n■ ", style="green"); t.append("online  ")
    t.append("■ ", style="yellow"); t.append("detectou\n")
    t.append("■ ", style="red"); t.append("offline ")
    t.append("■ ", style="blue"); t.append("atuador")
    return Panel(t, title="Planta (frente ▲)", box=box.ROUNDED, width=36)


def tabela_zonas(agora):
    t = Table(box=box.SIMPLE_HEAD, expand=True)
    for col in ("Zona", "Local", "Status", "Último evento", "Eventos", "Bat.", "Latência", "Perdas"):
        t.add_column(col)
    for z in ZONAS:
        s = zonas[z]
        if s["status"] == "offline":
            st = "[bold white on red] OFFLINE [/]"
        elif s["status"] == "online":
            st = "[green]● online[/]"
        elif s["status"] == "desligado":
            st = "[dim]○ desligado[/]"
        else:
            st = "[dim]○ sem dados[/]"
        dt = agora - s["ultimo"]
        if not s["n"]:
            ult = "[dim]-[/]"
        elif dt < RECENTE:
            ult = f"[bold yellow]DETECTOU ({s['tipo']})[/]"
        else:
            ult = f"{s['tipo']} há {dt:.0f}s"
        lat = "-" if s["lat"] is None else f"[{'green' if s['lat'] < 50 else 'yellow' if s['lat'] < 200 else 'red'}]{s['lat']:.0f} ms[/]"
        t.add_row(f"[bold]{z.upper()}[/]", LOCAIS[z][0], st, ult, str(s["n"]),
                  "-" if s["bat"] is None else f"{s['bat']}V", lat,
                  f"[red]{s['perdas']}[/]" if s["perdas"] else "0")
    return t


def painel_atuador():
    n = estado.get("nivel")
    if n is None:
        return Panel("[dim]aguardando estado do atuador…[/]", title="Atuador", box=box.ROUNDED)
    nome, cor, barra = {0: ("REPOUSO", "green", "▱▱▱"), 1: ("NÍVEL 1 · LUZ DA ZONA", "yellow", "▰▱▱"),
                        2: ("NÍVEL 2 · ALARME", "bold red", "▰▰▰")}[n]
    on = estado.get("sirene") == "on"
    t = Text()
    t.append(f" {barra}  {nome}\n", style=cor)
    t.append("  Sirene:     "); t.append("🔊 LIGADA\n" if on else "○ desligada\n", style="bold red" if on else "dim")
    t.append("  Refletores: "); t.append("💡 LIGADOS\n" if estado.get("refletores") == "on" else "○ desligados\n", style="bold yellow" if estado.get("refletores") == "on" else "dim")
    if estado.get("luz"):
        t.append(f"  Luz da zona: {', '.join(z.upper() for z in estado['luz'])}\n", style="yellow")
    t.append(f"  Modo: {estado.get('modo', '-')}   Motivo: {estado.get('motivo', '-')}", style="dim")
    return Panel(t, title="Atuador", box=box.ROUNDED, border_style={0: "green", 1: "yellow", 2: "red"}.get(n, "white"))


def montar():
    agora = time.time()
    with lock:
        topo = Panel(Text.from_markup(
            f"[bold]🏠 Segurança Residencial · Cenário 1[/]   broker {HOST}:{PORT} (TLS)   "
            f"{'[green]● conectado[/]' if conectado else '[red]○ desconectado[/]'}   {time.strftime('%H:%M:%S')}"),
            box=box.ROUNDED)
        grade = Table.grid(expand=True, padding=(0, 1))
        grade.add_column(width=36)
        grade.add_column(ratio=1)
        grade.add_row(planta(agora), Group(tabela_zonas(agora), painel_atuador()))
        logp = Panel("\n".join(log) or "[dim]sem eventos ainda…[/]", title="Últimos eventos", box=box.ROUNDED, height=15)
        return Group(topo, grade, logp, Text("Ctrl+C para sair", style="dim"))


def main():
    global conectado
    c = conectar("monitor")
    c.on_message = lambda cl, ud, m: processar(m.topic, m.payload)
    rc = conectar_e_esperar(c, subs=[("casa/#", 1)])
    if rc is None or rc.is_failure:
        sys.exit(f"Falha ao conectar: {rc}")
    conectado = True
    try:
        with Live(get_renderable=montar, screen=True, refresh_per_second=4):
            while True:
                time.sleep(0.25)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
