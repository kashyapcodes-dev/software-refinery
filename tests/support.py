"""Run the scorer as a subprocess against a local Langfuse stand-in. Never the real one."""
import json, os, shutil, subprocess, sys, tempfile, threading, unittest, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCORERS = REPO / "scorers"
SCRIPT = Path("refinery-verifier") / "refinery_verify.py"


class Standin(ThreadingHTTPServer):
    """Records every write in `.posts`; keeps prompt versions in `.prompts`."""

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.prompts, self.posts = [], []
        threading.Thread(target=self.serve_forever, daemon=True).start()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, body, code=200):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        return json.loads(self.rfile.read(int(self.headers["Content-Length"])))

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        label = urllib.parse.parse_qs(url.query).get("label", [None])[0]
        name = urllib.parse.unquote(url.path.rsplit("/", 1)[1])
        for p in self.server.prompts:
            if p["name"] == name and label in p["labels"]:
                return self.reply(p)
        self.reply({}, 404)

    def do_POST(self):
        body = self.body()
        self.server.posts.append((self.path, body))
        if self.path == "/api/public/v2/prompts":
            version = 1 + sum(p["name"] == body["name"] for p in self.server.prompts)
            self.server.prompts.append({**body, "version": version})
            return self.reply({"version": version})
        self.reply({"id": body.get("id", "id")})


def clean_env(**extra):
    """The caller's env minus anything that could point the scorer at a real Langfuse."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("LANGFUSE_", "REFINERY_VERIFIER_")) and not k.lower().endswith("_proxy")}
    return {**env, "REFINERY_VERIFIER_ENV": os.devnull, "NO_PROXY": "127.0.0.1,localhost",
            "PYTHONDONTWRITEBYTECODE": "1", **extra}


class ScorerCase(unittest.TestCase):
    """Each test gets a private copy of scorers/ (safe to edit) and its own stand-in."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        shutil.copytree(SCORERS, self.tmp / "scorers")
        self.langfuse = Standin()
        self.addCleanup(self.langfuse.server_close)
        self.addCleanup(self.langfuse.shutdown)

    def run_scorer(self, *args, python_flags=(), stdin=None, env=None):
        env = clean_env(**(env or {}), LANGFUSE_PUBLIC_KEY="pk-fake", LANGFUSE_SECRET_KEY="sk-fake",
                        LANGFUSE_HOST=f"http://127.0.0.1:{self.langfuse.server_port}")
        return subprocess.run([sys.executable, *python_flags, str(self.tmp / "scorers" / SCRIPT), *args],
                              input=stdin, capture_output=True, text=True, env=env, cwd=self.tmp, timeout=60)
