r"""The whole way with the AutoCADs open on this computer, run by hand (CEMENGAL/CEM_Workspace#72):

    MCP client -> bridge -> service on 127.0.0.1:7449 -> connector -> AutoCAD

The service, the connector and the bridge are the real ones, each a process of its own. Only who is calling is invented:
a CEM_API on loopback that knows one person, by made-up sessions, so nobody signs in and no real session is read.

In each AutoCAD it reads, makes a few entities on the current layer and deletes those by handle, and checks they are
gone and the layers are as they were. It never saves, never deletes by layer, colour or type, and never sends undo.
Logs to %TEMP%\Cemengal\AutocadMCP\live-test-yyyyMMdd.log, never beside this script (docs/decisions/0003).
"""
import asyncio
import datetime
import json
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from contextlib import asynccontextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from autocad_mcp.profile import AUTOCAD
from autocad_mcp.temp_files import TempFolder

TOOL_TIMEOUT = datetime.timedelta(seconds=90)  # the service's own limit is 60 s, and it says so


class WhoIsIt(BaseHTTPRequestHandler):
    """CEM_API's `GET /auth/me` for one invented person, with a session for each role."""

    # Made up anew in each run: while it lasts, the service answers on loopback to whoever has one of them (CWE-798).
    SESSIONS = {role: uuid.uuid4().hex for role in ("lector", "editor", "admin")}
    ROLES = {f"Bearer {session}": role for role, session in SESSIONS.items()}

    def do_GET(self):
        role = self.ROLES.get(self.headers.get("Authorization", "")) if self.path == "/auth/me" else None
        body = json.dumps({"id": 1, "email": "live@example.com", "full_name": "Live Test", "is_active": True, "role": role}).encode()
        self.send_response(200 if role else 401)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *arguments):
        pass


class Stage:
    """Everything between the client and AutoCAD, with its folders apart from the user's own."""

    def __init__(self):
        self.folder = Path(tempfile.mkdtemp(prefix="cem-autocad-live-"))
        self.service = self.connector = None

    def __enter__(self):
        with socket.socket() as taken:
            if taken.connect_ex(("127.0.0.1", AUTOCAD.default_port)) == 0:
                raise RuntimeError(f"port {AUTOCAD.default_port} is taken: a local service is running; stop it first")
        self.cert = self._certificate()
        self.cem_api = ThreadingHTTPServer(("127.0.0.1", 0), WhoIsIt)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(self.cert)
        self.cem_api.socket = tls.wrap_socket(self.cem_api.socket, server_side=True)
        threading.Thread(target=self.cem_api.serve_forever, daemon=True).start()
        self.start_service()
        self.start_connector()
        return self

    def __exit__(self, *error):
        for process in (self.connector, self.service):
            self.stop(process)
        self.cem_api.shutdown()
        shutil.rmtree(self.folder, ignore_errors=True)

    def _certificate(self):
        key, name = ec.generate_private_key(ec.SECP256R1()), x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "localhost")])
        now = datetime.datetime.now(datetime.timezone.utc)
        day = datetime.timedelta(days=1)
        cert = (
            x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1)
            .not_valid_before(now - day).not_valid_after(now + day)
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), False).sign(key, hashes.SHA256())
        )
        path = self.folder / "cem-api.pem"
        private = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
        path.write_bytes(private + cert.public_bytes(serialization.Encoding.PEM))
        return path

    def _start(self, name, *arguments, **env):
        with (self.folder / f"{name}.log").open("ab") as log:
            return subprocess.Popen([sys.executable, "-P", "-m", "autocad_mcp", "--transport", *arguments], cwd=self.folder,
                                    env={**os.environ, "PYTHONIOENCODING": "utf-8", **env}, stdout=log, stderr=log)

    def start_service(self):
        self.service = self._start("service", "service", "--cem-api-cert", str(self.cert), CEM_API_PORT=str(self.cem_api.server_address[1]))
        for _ in range(600):
            if self.service.poll() is not None:
                break
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", AUTOCAD.default_port)) == 0:
                    return
            time.sleep(0.1)
        raise RuntimeError(f"the service did not start: {self.said('service')}")

    def start_connector(self):
        self.connector = self._start("connector", "connector", LOCALAPPDATA=str(self.sign_in("admin")))

    @staticmethod
    def stop(process):
        """This stage's own processes only. A venv's python.exe is a launcher: what works is its child."""
        if process is not None and process.poll() is None:
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
            process.wait(10)

    def said(self, name):
        return (self.folder / f"{name}.log").read_text(encoding="utf-8", errors="replace").strip()

    def sign_in(self, role):
        """What the sign-in window leaves, for the invented person with this role."""
        local = self.folder / role
        user = AUTOCAD.user_dir({"LOCALAPPDATA": str(local)})
        user.mkdir(parents=True, exist_ok=True)
        (user / "session-token").write_text(WhoIsIt.SESSIONS[role], encoding="ascii")
        (user / "service.json").write_text('{"service": "local"}', encoding="ascii")
        return local

    @asynccontextmanager
    async def client(self, role, session=None):
        env = {**os.environ, "LOCALAPPDATA": str(self.sign_in(role)), AUTOCAD.url_env: f"http://localhost:{AUTOCAD.default_port}{AUTOCAD.mcp_path}"}
        started = StdioServerParameters(command=sys.executable, args=["-P", "-m", "autocad_mcp", "--transport", "bridge"], cwd=self.folder, env=env)
        with (self.folder / "bridge.log").open("a", encoding="utf-8") as log:
            async with stdio_client(started, errlog=log) as (read, write), ClientSession(read, write) as client:
                await client.initialize()
                if session:
                    await client.call_tool("autocad_use_session", {"session": session})
                yield client


class Bench:
    """What was asked, what came back, and whether it is what was expected."""

    def __init__(self, stage):
        self.stage, self.lines, self.failures = stage, [], []

    def say(self, text):
        self.lines.append(text)
        print(text, flush=True)

    def check(self, label, ok, detail=""):
        self.say(f"  {'PASS' if ok else 'FAIL'}  {label}{f'  ({detail})' if detail else ''}")
        if not ok:
            self.failures.append(label)

    async def call(self, client, tool, **arguments):
        """The answer as data, and every text the model reads."""
        started = time.perf_counter()
        result = await client.call_tool(tool, arguments, read_timeout_seconds=TOOL_TIMEOUT)
        texts = [block.text for block in result.content]
        shown = " ".join(" | ".join(texts).split())
        self.say(f"    {tool} {json.dumps(arguments, ensure_ascii=False)} [{time.perf_counter() - started:.2f} s] {shown[:300]}")
        try:
            return json.loads(texts[0]), texts
        except (ValueError, IndexError):
            return {"error": texts[0] if texts else ""}, texts

    async def sessions(self, client, wanted=lambda found: bool(found), seconds=120):
        """The AutoCADs joined to the service, once they are the ones wanted."""
        deadline, found = time.monotonic() + seconds, None
        while time.monotonic() < deadline:
            result = await client.call_tool("autocad_sessions", {})
            found = json.loads(result.content[0].text)["sessions"]
            if wanted(found):
                return found
            await asyncio.sleep(1)
        raise RuntimeError(f"the AutoCADs joined are {found}; the connector says: {self.stage.said('connector')}")

    async def one_autocad(self, session):
        self.say(f"\n== {session['document']} (pid {session['pid']})")
        async with self.stage.client("admin", session["id"]) as client:
            before, _ = await self.call(client, "get_drawing_info")
            if "error" in before:
                return self.check("reads the drawing", False, before["error"])
            listed, _ = await self.call(client, "get_entities", max_entities=25)
            self.check("lists its entities", listed.get("returned_count", 99) <= 25)
            made = []
            for tool, arguments in (
                ("create_line", {"start": [0, 0], "end": [10, 5], "color": "red", "thickness": 0.5}),
                ("create_circle", {"center": [5, 5], "radius": 2, "color": "blue"}),
                ("create_arc", {"center": [0, 0], "radius": 3, "start_angle": 0, "end_angle": 90}),
                ("create_text", {"position": [0, -2], "text": "CEM live test", "height": 0.5}),
            ):
                result, _ = await self.call(client, tool, **arguments)
                handles = result.get("handles") or [h for h in [result.get("handle")] if h]
                self.check(tool, result.get("success") and handles, result.get("error", ""))
                made += handles
            if made:
                *rest, last = made
                result, _ = await self.call(client, "delete_entity_by_handle", handle=last)
                self.check("deletes one by its handle", result.get("success"), result.get("error", ""))
                result, _ = await self.call(client, "delete_entities_by_handles", handles=rest)
                self.check("deletes the rest", result.get("deleted_count") == len(rest))
                result, _ = await self.call(client, "delete_entities_by_handles", handles=made)
                self.check("every entity it made is gone", result.get("deleted_count") == 0)
            after, _ = await self.call(client, "get_drawing_info")
            names = [sorted(layer["name"] for layer in info["available_layers"]) for info in (before, after)]
            self.check("the layers are as they were", names[0] == names[1])
        async with self.stage.client("lector", session["id"]) as client:
            result, texts = await self.call(client, "create_line", start=[0, 0], end=[1, 1])
            self.check("a lector cannot draw", "needs the CEM role editor" in texts[0])

    async def cut_and_back(self):
        self.say("\n== The service stops and starts again")
        async with self.stage.client("admin") as client:
            before = {each["id"] for each in await self.sessions(client)}
        self.stage.stop(self.stage.service)
        self.stage.start_service()
        async with self.stage.client("admin") as client:
            after = {each["id"] for each in await self.sessions(client, lambda found: len(found) >= len(before))}
        self.check("the same AutoCADs come back by themselves", before == after)

    async def run(self):
        async with self.stage.client("admin") as client:
            found = await self.sessions(client)
        for session in found:
            await self.one_autocad(session)
        await self.cut_and_back()


def main():
    lines, failures = [], ["it did not start"]
    try:
        with Stage() as stage:
            bench = Bench(stage)
            lines, failures = bench.lines, bench.failures
            try:
                asyncio.run(bench.run())
            finally:
                bench.say(f"\nThe connector's window:\n{stage.said('connector')}")
    except Exception as error:
        failures.append(repr(error))
        lines.append(repr(error))
    verdict = "FAILED: " + ", ".join(failures) if failures else "ALL CHECKS PASSED"
    log = TempFolder().log_path("live-test")
    with open(log, "a", encoding="utf-8") as file:
        file.write(f"=== {datetime.datetime.now():%Y-%m-%d %H:%M:%S}\n" + "\n".join([*lines, verdict]) + "\n")
    print(f"{verdict}\nLog: {log}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    sys.exit(main())
