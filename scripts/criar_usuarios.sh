#!/usr/bin/env bash
# Cria os usuários do broker. Senhas são de laboratório: lab-<usuario>-2026
set -e
cd "$(dirname "$0")/.."
PASSWD=mosquitto/config/passwd
touch "$PASSWD"
for u in g1 z1 z2 z3 z4 atuador controle monitor; do
  docker run --rm --user "$(id -u):$(id -g)" \
    -v "$PWD/mosquitto/config:/config" --entrypoint mosquitto_passwd \
    eclipse-mosquitto:2 -b /config/passwd "$u" "lab-$u-2026"
done
chmod 644 "$PASSWD"
echo "Usuários criados."
