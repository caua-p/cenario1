#!/usr/bin/env bash
# Gera a CA e o certificado do broker. Senhas e chaves ficam fora da imagem.
set -e
cd "$(dirname "$0")/../mosquitto/certs"
openssl req -x509 -newkey rsa:2048 -nodes -keyout ca.key -out ca.crt -days 365 -subj "/CN=CasaIoT-CA"
openssl req -newkey rsa:2048 -nodes -keyout server.key -out server.csr -subj "/CN=mosquitto"
printf "subjectAltName=DNS:mosquitto,DNS:localhost\n" > san.ext
openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial \
  -out server.crt -days 365 -extfile san.ext
chmod 644 server.key ca.crt server.crt
rm -f server.csr san.ext
echo "Certificados gerados em mosquitto/certs"
