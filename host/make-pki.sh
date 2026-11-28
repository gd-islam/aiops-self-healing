#!/usr/bin/env bash
# Creates (only if missing) in $1 (default /etc/aiops):
#   pki/ca.crt ca.key           our own small Certificate Authority
#   pki/server.crt server.key   actuator certificate, valid for IP $2 (default 10.10.10.1)
#   pki/<domain>.crt .key       one client certificate per agent (CN=aiops-<domain>)
#   tokens/<domain>             one random token per agent
#   tokens.json                 {"<token>": "<domain>"} read by the actuator
set -euo pipefail
DIR="${1:-/etc/aiops}"; IP="${2:-10.10.10.1}"
DOMAINS="shutdown disk network security"
mkdir -p "$DIR/pki" "$DIR/tokens"; chmod 700 "$DIR" "$DIR/pki" "$DIR/tokens"
cd "$DIR/pki"
if [ ! -f ca.crt ]; then
  openssl req -x509 -newkey rsa:2048 -nodes -days 3650 -subj "/CN=aiops-ca" \
    -addext "basicConstraints=critical,CA:TRUE" -addext "keyUsage=critical,keyCertSign,cRLSign" \
    -keyout ca.key -out ca.crt 2>/dev/null
fi
sign() {   # $1 = name, $2 = CN, $3 = extra extensions
  openssl req -newkey rsa:2048 -nodes -subj "/CN=$2" -keyout "$1.key" -out "$1.csr" 2>/dev/null
  printf "%b" "keyUsage=critical,digitalSignature,keyEncipherment\nauthorityKeyIdentifier=keyid\nsubjectKeyIdentifier=hash\n$3" > "$1.ext"
  openssl x509 -req -in "$1.csr" -CA ca.crt -CAkey ca.key -CAcreateserial -days 3650 -extfile "$1.ext" -out "$1.crt" 2>/dev/null
  rm -f "$1.csr" "$1.ext"
}
[ -f server.crt ] || sign server aiops-actuator "extendedKeyUsage=serverAuth\nsubjectAltName=IP:$IP\n"
for d in $DOMAINS; do
  [ -f "$d.crt" ] || sign "$d" "aiops-$d" "extendedKeyUsage=clientAuth\n"
  [ -f "$DIR/tokens/$d" ] || openssl rand -hex 24 > "$DIR/tokens/$d"
done
chmod 600 "$DIR"/pki/*.key "$DIR"/tokens/*
for d in $DOMAINS; do printf '{"%s": "%s"}\n' "$(cat "$DIR/tokens/$d")" "$d"; done | jq -s add > "$DIR/tokens.json"
chmod 600 "$DIR/tokens.json"
echo "PKI and tokens ready in $DIR"
