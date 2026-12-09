"""Segurança da borda: TLS, autenticação e ACL. Saída em tabela, com o motivo de cada resultado."""
import os, socket, sys, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from rich import box
from rich.table import Table
from comum import HOST, PORT, ZONAS, T_SENSOR, T_ESTADO, T_CMD, conectar, conectar_e_esperar, publicar, assinar
from visual import console, salvar_resultado

linhas = []


def check(grupo, nome, ok, detalhe=""):
    linhas.append({"criterio": f"{grupo}: {nome}", "ok": bool(ok), "detalhe": detalhe})
    console.print(f"  {'[bold green]✔[/]' if ok else '[bold red]✘[/]'} {nome}  [dim]{detalhe}[/]")


def cliente(usuario, **kw):
    c = conectar(usuario, **kw)
    rc = conectar_e_esperar(c)
    return c, rc


def aceito(rc):
    return rc is not None and not rc.is_failure


def negado(rc):
    """Só vale como 'bloqueado' se o broker RESPONDEU com falha; sem resposta não prova nada."""
    return rc is not None and rc.is_failure


def pode_publicar(c, topico):
    rc = publicar(c, topico)
    return aceito(rc), rc


def fechar(c):
    c.loop_stop()
    c.disconnect()


console.rule("[bold]1. Criptografia (só MQTT sobre TLS)")
try:
    socket.create_connection((HOST, 1883), timeout=3).close()
    check("TLS", "porta 1883 (texto puro) fechada", False, "a porta 1883 aceitou conexão")
except OSError:
    check("TLS", "porta 1883 (texto puro) fechada", True, "conexão recusada, como esperado")

c = conectar("z1", tls=False)
ok = threading.Event()
c.on_connect = lambda *a, **k: ok.set()
try:
    c.connect(HOST, PORT, keepalive=10)
    c.loop_start()
    conectou = ok.wait(3)
except OSError:
    conectou = False
check("TLS", "cliente sem TLS na 8883 é recusado", not conectou, "o broker não completou o handshake" if not conectou else "conectou sem TLS!")
c.loop_stop()

console.rule("[bold]2. Autenticação")
c, rc = cliente("z1", senha="errada")
check("Auth", "senha errada recusada", negado(rc), f"CONNACK: {rc}")
fechar(c)
c, rc = cliente("fantasma")
check("Auth", "usuário inexistente recusado", negado(rc), f"CONNACK: {rc}")
fechar(c)

console.rule("[bold]3. ACL dos sensores (cada um só no próprio tópico)")
for i, z in enumerate(ZONAS):
    vizinho = ZONAS[(i + 1) % len(ZONAS)]
    c, rc = cliente(z)
    if rc is None or rc.is_failure:
        check("ACL", f"{z.upper()} conecta", False, f"CONNACK: {rc}")
        continue
    ok1, r1 = pode_publicar(c, T_SENSOR.format(z))
    check("ACL", f"{z.upper()} publica em {T_SENSOR.format(z)}", ok1, f"PUBACK: {r1}")
    ok2, r2 = pode_publicar(c, T_SENSOR.format(vizinho))
    check("ACL", f"{z.upper()} bloqueado em {T_SENSOR.format(vizinho)}", negado(r2), f"PUBACK: {r2}")
    fechar(c)

c, _ = cliente("z1")
ok1, r1 = pode_publicar(c, T_ESTADO)
check("ACL", "sensor bloqueado em casa/atuador/estado", negado(r1), f"PUBACK: {r1}")
ok2, r2 = pode_publicar(c, T_CMD)
check("ACL", "sensor bloqueado em casa/alarme/comando", negado(r2), f"PUBACK: {r2}")
fechar(c)

# O Mosquitto aceita o SUBSCRIBE (SUBACK "Granted") mas só ENTREGA o que a ACL de leitura permite.
# Por isso o teste correto é: o sensor assina casa/#, outro sensor publica, e o sensor não recebe nada.
recebido = {"sensor": [], "monitor": []}
cs, _ = cliente("z1")
cs.on_message = lambda cl, ud, m: recebido["sensor"].append(m.topic)
cm, _ = cliente("monitor")
cm.on_message = lambda cl, ud, m: recebido["monitor"].append(m.topic)
assinar(cs, "casa/#")
assinar(cm, "casa/#")
co, _ = cliente("z2")
publicar(co, T_SENSOR.format("z2"), '{"teste": "acl"}')
time.sleep(1.5)
check("ACL", "sensor assina casa/# mas não recebe nada (leitura negada)",
      not recebido["sensor"] and T_SENSOR.format("z2") in recebido["monitor"],
      f"sensor recebeu {len(recebido['sensor'])} mensagens; o monitor, que pode ler, recebeu {len(recebido['monitor'])}")
for x in (cs, cm, co):
    fechar(x)

console.rule("[bold]4. ACL do atuador, controle e monitor")
c, _ = cliente("atuador")
ok1, r1 = pode_publicar(c, T_ESTADO)
check("ACL", "atuador publica o próprio estado", ok1, f"PUBACK: {r1}")
ok2, r2 = pode_publicar(c, T_SENSOR.format("z1"))
check("ACL", "atuador bloqueado em casa/sensor/z1", negado(r2), f"PUBACK: {r2}")
fechar(c)
c, _ = cliente("controle")
ok1, r1 = pode_publicar(c, T_CMD)
check("ACL", "controle publica em casa/alarme/comando", ok1, f"PUBACK: {r1}")
ok2, r2 = pode_publicar(c, T_SENSOR.format("z1"))
check("ACL", "controle bloqueado em casa/sensor/z1", negado(r2), f"PUBACK: {r2}")
fechar(c)
c, _ = cliente("monitor")
rs = assinar(c, "casa/#")
check("ACL", "monitor lê casa/#", aceito(rs), f"SUBACK: {rs}")
ok2, r2 = pode_publicar(c, T_SENSOR.format("z1"))
check("ACL", "monitor é só leitura (bloqueado ao publicar)", negado(r2), f"PUBACK: {r2}")
fechar(c)

ok = sum(l["ok"] for l in linhas)
total = len(linhas)
t = Table(box=box.SIMPLE_HEAD, title="Resumo")
t.add_column("Grupo")
t.add_column("Passou", justify="right")
t.add_column("Falhou", justify="right")
for g in dict.fromkeys(l["criterio"].split(":")[0] for l in linhas):
    ls = [l for l in linhas if l["criterio"].startswith(g + ":")]
    p = sum(l["ok"] for l in ls)
    t.add_row(g, f"[green]{p}[/]", f"[red]{len(ls) - p}[/]" if len(ls) - p else "0")
console.print()
console.print(t)
cor = "green" if ok == total else "red"
console.print(f"[bold {cor}]{ok}/{total} verificações passaram[/]")
salvar_resultado("teste_acl", linhas)
sys.exit(0 if ok == total else 1)
