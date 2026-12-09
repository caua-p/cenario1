import json, os, sys, time
sys.path.insert(0, os.path.dirname(__file__))
from comum import conectar, conectar_e_esperar

ultimo = {}
perdas = 0
eventos = 0
latencias = []


def on_message(client, ud, msg):
    global perdas, eventos
    dados = msg.payload.decode(errors="replace")
    if msg.topic.endswith("/status"):
        icone = "🟢" if '"online"' in dados else "🔴"
        print(f"{icone} STATUS  {msg.topic}: {dados}", flush=True)
        return
    if msg.topic.startswith("casa/atuador"):
        try:
            e = json.loads(dados)
            print(f"🚨 ATUADOR nível={e['nivel']} sirene={e['sirene']} refletores={e['refletores']} luz={e['luz']} modo={e['modo']}", flush=True)
        except (ValueError, KeyError, TypeError):
            print(f"🚨 ATUADOR {dados}", flush=True)
        return
    if msg.topic.startswith("casa/alarme"):
        print(f"🎛️  ALARME  {msg.topic}: {dados}", flush=True)
        return
    try:
        ev = json.loads(dados)
        z, seq = ev["zona"], ev["seq"]
    except (ValueError, KeyError, TypeError):
        print("⚠️  payload inválido:", dados, flush=True)
        return
    eventos += 1
    if seq == 1:  # nova sessão do sensor: não conta perda entre execuções
        ultimo[z] = 0
    if z in ultimo and seq > ultimo[z] + 1:
        perdas += seq - ultimo[z] - 1
    ultimo[z] = seq
    lat = (time.time() - ev["ts"]) * 1000
    latencias.append(lat)
    print(f"📡 EVENTO  zona={z} tipo={ev['tipo']} seq={seq} bat={ev['bateria']}V lat={lat:.1f}ms", flush=True)


def resumo():
    media = sum(latencias) / len(latencias) if latencias else 0
    print(f"RESUMO eventos={eventos} perdas={perdas} latencia_média={media:.1f}ms", flush=True)


c = conectar("monitor")
c.on_message = on_message
rc = conectar_e_esperar(c, subs=[("casa/#", 1)])
if rc is None or rc.is_failure:
    sys.exit(f"Falha ao conectar: {rc}")
print("monitor ouvindo casa/#", flush=True)
try:
    while True:
        time.sleep(1)
except KeyboardInterrupt:
    resumo()
