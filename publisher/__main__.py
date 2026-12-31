import argparse
import getpass
import json
import os
import sqlite3
import sys
from pathlib import Path
from threading import Event, Thread

from .dashboard import dashboard
from .queue import DATABASE, INBOX, Queue


def watch(queue, stop):
    while not stop.wait(30):
        try:
            queue.scan(if_changed=True)
        except (OSError, sqlite3.Error):
            print("Sincronização incompleta. Nova leitura em 30 segundos.", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description="Fila local de clipes, sem publicação automática.")
    parser.add_argument("--inbox", type=Path, default=INBOX)
    parser.add_argument("--db", type=Path, default=DATABASE)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("scan", help="Sincronizar a inbox e listar a fila em JSON")
    commands.add_parser("dot", help="Listar os pedidos de texto pendentes em JSON")
    serve = commands.add_parser("serve", help="Abrir o painel privado em loopback")
    serve.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    queue = Queue(args.db, args.inbox)
    queue.scan()
    if args.command == "serve":
        password = os.environ.get("CLIP_DASHBOARD_PASSWORD")
        if not password and sys.stdin.isatty():
            password = getpass.getpass("Palavra-passe local para review (mínimo 16 caracteres): ")
        if not password or len(password) < 16:
            parser.error("Define CLIP_DASHBOARD_PASSWORD com pelo menos 16 caracteres.")
        with dashboard(queue, password, args.port) as server:
            print(f"Painel privado · porta local {server.server_port} · utilizador review", flush=True)
            stop = Event()
            watcher = Thread(target=watch, args=(queue, stop))
            watcher.start()
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                stop.set()
                watcher.join()
        return
    items = queue.items()
    if args.command == "dot":
        items = [{k: clip[k] for k in ("name", "sha256", "metadata", "media")}
                 for clip in items if not clip["issue"] and not clip["dot"]
                 and any(d["state"] == "pendente" for d in clip["deliveries"])]
    print(json.dumps(items, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
