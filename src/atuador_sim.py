import argparse, collections, json, os, sys, threading, time
sys.path.insert(0, os.path.dirname(__file__))
from comum import T_ESTADO, T_MODO, T_CMD, conectar, conectar_e_esperar

p = argparse.ArgumentParser(description="Atuador: sirene e refletores")
p.add_argument("--modo", choices=["presente", "ausente"], default=os.getenv("ATUADOR_MODO", "presente"))
p.add_argument("--janela", type=float, default=30, help="segundos para somar votos PIR de zonas diferentes")
p.add_argument("--desliga_apos", type=float, default=float(os.getenv("ATUADOR_DESLIGA_APOS", "20")),
               help="segundos sem novos eventos até voltar ao repouso")
a = p.parse_args()

ABERTURAS = ("porta", "janela", "portao")
lock = threading.RLock()
votos = collections.deque()  # (ts, zona)
modo = a.modo
nivel = 0
timer = None
c = conectar("atuador")


def publica(n, luz=(), motivo=""):
    """Publica o estado real (retain): quem conecta depois já vê sirene/refletores."""
    global nivel
    nivel = n
    est = {"nivel": n, "sirene": "on" if n == 2 else "off", "refletores": "on" if n == 2 else "off",
           "luz": sorted(luz), "modo": modo, "motivo": motivo, "ts": time.time()}
    c.publish(T_ESTADO, json.dumps(est), qos=1, retain=True)
    print(f"[atuador] nível {n} sirene={est['sirene']} luz={est['luz']} modo={modo} ({motivo})", flush=True)


def agendar():
    global timer
    if timer:
        timer.cancel()
    timer = threading.Timer(a.desliga_apos, lambda: repouso("sem novos eventos"))
    timer.daemon = True
    timer.start()


def repouso(motivo):
    global timer
    with lock:
        if timer:
            timer.cancel()
            timer = None
        votos.clear()
        publica(0, motivo=motivo)


def disparar(motivo):
    with lock:
        votos.clear()
        publica(2, motivo=motivo)
        agendar()


def on_message(client, ud, msg):
    global modo
    t = msg.topic
    if t == T_MODO:
        novo = msg.payload.decode(errors="replace").strip()
        if novo in ("presente", "ausente"):
            with lock:
                modo = novo
                publica(nivel, motivo=f"modo alterado para {novo}")
        return
    if t == T_CMD:
        if msg.payload.decode(errors="replace").strip() == "reset":
            repouso("reset")
        return
    if t.endswith("/status"):
        return
    try:
        ev = json.loads(msg.payload)
    except ValueError:
        return
    if not isinstance(ev, dict):
        return
    zona, tipo, agora = ev.get("zona"), ev.get("tipo"), time.time()

    with lock:
        if tipo in ABERTURAS:
            if modo == "ausente":
                disparar(f"{tipo} aberta em {zona} com alarme em modo ausente")
            else:
                print(f"[atuador] {tipo} em {zona} no modo presente: sem ação", flush=True)
        elif tipo == "pir":
            votos.append((agora, zona))
            while votos and agora - votos[0][0] > a.janela:
                votos.popleft()
            zonas = {z for _, z in votos}
            if len(zonas) >= 2:
                disparar(f"PIR em {sorted(zonas)} dentro de {a.janela:.0f}s")
            elif nivel < 2:
                publica(1, luz=zonas, motivo=f"1 voto em {zona}")
                agendar()
            else:
                agendar()  # já em nível 2: só estende o tempo


c.on_message = on_message
rc = conectar_e_esperar(c, subs=[("casa/sensor/#", 1), ("casa/alarme/#", 1)])
if rc is None or rc.is_failure:
    sys.exit(f"Falha ao conectar: {rc}")
publica(0, motivo="iniciado")
print(f"[atuador] ouvindo sensores no modo {modo} (janela {a.janela:.0f}s, desliga após {a.desliga_apos:.0f}s)", flush=True)
while True:
    time.sleep(1)
