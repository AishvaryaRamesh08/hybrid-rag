#!/bin/bash
# =============================================================================
# install_neo4j.sh - installs Neo4j Community on the EC2 instance (Ubuntu). Re-runnable.
#
# Sized for the t3.medium (about 3.8 GB RAM) that already runs MariaDB, MongoDB, ChromaDB and the
# embedding model: Neo4j gets a 512 MB heap and a 256 MB page cache, which is plenty for this graph
# (well under a thousand nodes).
#
# Before running: add NEO4J_PASSWORD=<your password> to /opt/gigavolt/config.env (README.md, step 5.5).
# Usage on EC2:   sudo bash /opt/gigavolt/graph_rag/ops/install_neo4j.sh
# =============================================================================
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Run it with sudo: sudo bash $0"; exit 1; }

CONFIG_ENV=/opt/gigavolt/config.env
NEO4J_PASSWORD=$(grep -E '^NEO4J_PASSWORD=' "$CONFIG_ENV" | tail -1 | cut -d= -f2- | tr -d '"'"'"'' || true)
if [ -z "${NEO4J_PASSWORD}" ]; then
  echo "NEO4J_PASSWORD is not in $CONFIG_ENV. Add it first (README.md, step 5.5)."; exit 1
fi
if [ ${#NEO4J_PASSWORD} -lt 8 ]; then
  echo "Neo4j needs a password of at least 8 characters."; exit 1
fi

echo ">>> 1/6 Java runtime (Neo4j runs on the JVM)"
apt-get update -q
apt-get install -y -q wget gnupg
apt-get install -y -q openjdk-21-jre-headless || apt-get install -y -q openjdk-25-jre-headless
java -version 2>&1 | head -1

echo ">>> 2/6 Neo4j apt repository and signing key"
install -d -m 0755 /etc/apt/keyrings
wget -qO- https://debian.neo4j.com/neotechnology.gpg.key | gpg --dearmor --yes -o /etc/apt/keyrings/neotechnology.gpg
echo 'deb [signed-by=/etc/apt/keyrings/neotechnology.gpg] https://debian.neo4j.com stable latest' \
  > /etc/apt/sources.list.d/neo4j.list
apt-get update -q

echo ">>> 3/6 Neo4j Community"
apt-get install -y -q neo4j
neo4j --version || true

echo ">>> 4/6 Memory and network settings in /etc/neo4j/neo4j.conf"
CONF=/etc/neo4j/neo4j.conf
set_conf() {   # set_conf key value: uncomment-and-replace if present, else append
  if grep -qE "^#?$1=" "$CONF"; then sed -i -E "s|^#?$1=.*|$1=$2|" "$CONF"; else echo "$1=$2" >> "$CONF"; fi
}
set_conf server.memory.heap.initial_size 384m
set_conf server.memory.heap.max_size 512m
set_conf server.memory.pagecache.size 256m
set_conf server.default_listen_address 127.0.0.1     # reachable only from the instance (or an SSH tunnel)
grep -E "^server\.(memory|default_listen)" "$CONF"

echo ">>> 5/6 Password (set while Neo4j is stopped, before its first real start)"
systemctl stop neo4j 2>/dev/null || true
neo4j-admin dbms set-initial-password "$NEO4J_PASSWORD" || echo "(initial password was already set earlier)"

echo ">>> 6/6 Start Neo4j and enable it at boot"
systemctl enable neo4j
systemctl restart neo4j
shell() { cypher-shell -a bolt://127.0.0.1:7687 "$@"; }
for i in $(seq 1 40); do
  if shell -u neo4j -p "$NEO4J_PASSWORD" "RETURN 1;" >/dev/null 2>&1; then
    echo "Neo4j is up and accepts the password from config.env."
    shell -u neo4j -p "$NEO4J_PASSWORD" "CALL dbms.components() YIELD name, versions, edition RETURN name, versions, edition;"
    free -m | head -2
    exit 0
  fi
  # Started once before with the default password: change it to the one in config.env
  if shell -u neo4j -p neo4j -d system "ALTER CURRENT USER SET PASSWORD FROM 'neo4j' TO '$NEO4J_PASSWORD';" >/dev/null 2>&1; then
    echo "Default password replaced with the one in config.env."; continue
  fi
  sleep 3
done
echo "Neo4j did not accept a connection within 2 minutes. Check: sudo journalctl -u neo4j -n 60 --no-pager"; exit 1
