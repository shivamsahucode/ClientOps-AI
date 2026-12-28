"""Private container health probes."""

import socket
import sys
import urllib.request


def check(url):
    with urllib.request.urlopen(url, timeout=2) as response:
        if response.status != 200:
            raise RuntimeError("Probe failed")


if sys.argv[1] == "worker":
    for port in range(8110, 8114):
        check(f"http://127.0.0.1:{port}/.well-known/agent-card.json")
    with socket.create_connection(("temporal", 7233), timeout=2):
        pass
else:
    check("http://127.0.0.1:8000/health")
    check("http://opa:8181/health")
    check("http://keycloak:8080/realms/clientops/.well-known/openid-configuration")
    from clientops.dbconfig import engine

    with engine("workspace").connect() as db:
        db.exec_driver_sql("select 1")
