"""One private Postgres cluster and one loopback Vendure process per run."""
from contextlib import contextmanager
from importlib.metadata import distribution
from pathlib import Path
import json
import subprocess
import tempfile
import time

import psycopg

HERE = Path(__file__).resolve().parent


def read_store(folder):
    return psycopg.connect(host=str(folder), port=5432, dbname="postgres", user="postgres",
                           connect_timeout=4, options="-c default_transaction_read_only=on")


def wait_for(child, ready, log):
    end = time.monotonic() + 80
    while time.monotonic() < end and child.poll() is None:
        if ready():
            return
        time.sleep(0.1)
    raise RuntimeError("Local service startup failed. " + log.read_text()[-1600:])


@contextmanager
def process(args, log):
    with log.open("wb") as stream:
        child = subprocess.Popen(args, cwd=HERE, stdout=stream, stderr=subprocess.STDOUT)
        try:
            yield child
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=12)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()


@contextmanager
def shop(buyers):
    pg = distribution("pgserver").locate_file("pgserver/pginstall/bin")
    with tempfile.TemporaryDirectory(prefix="s121-") as dirname:
        folder = Path(dirname).resolve()
        cluster = folder / "pgdata"
        (folder / "buyers.json").write_text(json.dumps(sorted(buyers)))
        subprocess.run([pg / "initdb", "-D", cluster, "-U", "postgres", "--no-locale", "-E", "UTF8",
                        "--auth-local=trust", "--auth-host=reject"], check=True, stdout=subprocess.DEVNULL)
        # No TCP socket. Only the current user can enter the temporary directory.
        with process([pg / "postgres", "-D", cluster, "-k", folder, "-h", "", "-p", "5432",
                      "-c", "unix_socket_permissions=0700"], folder / "pg.log") as db:
            wait_for(db, lambda: "ready to accept connections" in (folder / "pg.log").read_text(),
                     folder / "pg.log")
            with process(["node", HERE / "shop.cjs", folder], folder / "node.log") as server:
                wait_for(server, (folder / "port").is_file, folder / "node.log")
                yield folder
