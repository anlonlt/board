"""BW1, the owner's addition (comment owner-bw1-board-up-20261204, 2026-12-04): "a zero-token hook keeps the board server
up": checked and started again by a script before every prompt and every kit command, for the orchestrator and the
parts, so no command fails on a stopped board and no turn spends a tool call to restart it. On 12-04 the board stopped
3 times in the orchestrator's session with no line of its own in .kit/run/web-board.log: the restart now writes one,
naming the process that is gone.

A real board server runs in a temp project (its own port, never 8765) and is killed with SIGKILL, as it died there.

Run via: python3 -m unittest tests.test_bw1_board_up -v
"""
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def healthy(port):
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/_api/health" % port, timeout=3) as r:
            return bool(json.loads(r.read().decode()).get("ok"))
    except Exception:
        return False


class BoardUp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.proj = self.tmp / "proj"
        kit = self.proj / ".kit"
        (kit / "hooks").mkdir(parents=True)
        for f in (ROOT / "kit" / "board").iterdir():
            if f.is_file() and not f.name.startswith("test_"):
                shutil.copy(f, kit / f.name)
        shutil.copy(ROOT / "kit" / "board" / "board.template.html", kit / "board.html")
        for f in ("web_takeover.py", "test_guard.py", "hook.py"):
            shutil.copy(ROOT / "kit" / f, kit / f)
        for f in (ROOT / "kit" / "hooks").glob("*.py"):
            shutil.copy(f, kit / "hooks" / f.name)
        shutil.copy(ROOT / "scripts" / "kit.py", kit / "kit.py")
        shutil.copytree(ROOT / "kit" / "kitcore", kit / "kitcore", dirs_exist_ok=True)   # P3.4: kit.py needs its kitcore
        self.port = free_port()
        (kit / "config.json").write_text(json.dumps({"board_url": "http://127.0.0.1:%d" % self.port,
                                                     "kit": {"artifact_url": "https://claude.ai/artifact/TESTBOARD"}}))
        subprocess.run(["git", "init", "-q", str(self.proj)], check=True)
        self.env = dict(os.environ, KIT_BOARD_PORT=str(self.port), KIT_BOARD_UP_TEST="1", KIT_PLATFORM="web",
                        KIT_ARTIFACT_URL="https://claude.ai/artifact/TESTBOARD", CLAUDE_PROJECT_DIR=str(self.proj))
        self.env.pop("KIT_BOARD_URL", None)
        self.env.pop("KIT_ARTIFACT_DIR", None)
        self.start()
        self.addCleanup(self.kill)

    def takeover(self, *args):
        return subprocess.run([sys.executable, "-I", str(self.proj / ".kit" / "web_takeover.py")] + list(args),
                              env=self.env, capture_output=True, text=True, timeout=120, cwd=self.proj)

    def start(self):
        r = subprocess.run([sys.executable, "-I", "-c", "import sys; sys.path.insert(0, %r); import web_takeover as w; "
                            "print(w.start_board())" % str(self.proj / ".kit")], env=self.env, capture_output=True,
                           text=True, timeout=120, cwd=self.proj)
        self.assertTrue(healthy(self.port), r.stdout + r.stderr)
        for _ in range(40):                      # its database is on disk once it serves
            if (self.proj / ".kit" / "board_data" / "board.db").exists():
                break
            time.sleep(0.1)

    def pid(self):
        return json.loads((self.proj / ".kit" / "run" / "web-board.json").read_text())["pid"]

    def kill(self):
        try:
            os.kill(self.pid(), signal.SIGKILL)
        except (OSError, ValueError, KeyError):
            pass

    def die(self):
        """The board dies as it did on 12-04: killed, no word of its own in its log."""
        pid = self.pid()
        os.kill(pid, signal.SIGKILL)
        for _ in range(50):
            if not healthy(self.port):
                break
            time.sleep(0.1)
        self.assertFalse(healthy(self.port))
        return pid

    def prompt(self):
        """The UserPromptSubmit line exactly as this repo's settings run it (the dispatcher, the cli rows)."""
        data = {"hook_event_name": "UserPromptSubmit", "prompt": "hello", "cwd": str(self.proj)}
        r = subprocess.run([sys.executable, "-I", str(self.proj / ".kit" / "hook.py"), "cli", "UserPromptSubmit"],
                           input=json.dumps(data), env=self.env, capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def log(self):
        return (self.proj / ".kit" / "run" / "web-board.log").read_text()

    def test_I7_the_next_prompt_starts_a_killed_board_again_and_logs_the_process_gone(self):
        gone = self.die()
        out = self.prompt()
        self.assertTrue(healthy(self.port), out)
        self.assertIn("had stopped", out)
        self.assertIn("[board-up]", self.log())
        self.assertIn("process %d" % gone, self.log())
        self.assertIn("alive: no", self.log())
        self.assertNotEqual(self.pid(), gone)

    def test_stress_I7_an_up_board_costs_nothing_and_a_test_run_never_starts_one(self):
        out = self.prompt()
        self.assertNotIn("BOARD:", out)                                       # up: silent
        self.assertNotIn("[board-up]", self.log())
        self.die()
        env = dict(self.env)
        env.pop("KIT_BOARD_UP_TEST")
        env["KIT_TEST"] = "1"
        r = subprocess.run([sys.executable, "-I", str(self.proj / ".kit" / "web_takeover.py"), "up"], env=env,
                           capture_output=True, text=True, timeout=60)
        self.assertFalse(healthy(self.port), r.stdout + r.stderr)             # a test run never starts a board
        self.assertEqual(self.takeover("up").stdout.count("had stopped"), 1)  # outside one: started, said once
        self.assertTrue(healthy(self.port))
        self.assertEqual(self.takeover("up").stdout, "")                      # then silent again

    def test_I8_a_kit_command_on_a_stopped_board_starts_it_and_works(self):
        self.die()
        r = subprocess.run([sys.executable, "-I", str(self.proj / ".kit" / "kit.py"), "commands", "board"],
                           env=self.env, capture_output=True, text=True, timeout=120, cwd=self.proj)
        self.assertTrue(healthy(self.port), r.stdout + r.stderr)
        self.assertIn("had stopped", r.stderr)
        self.assertIn("started again by kit.py commands", self.log())

    def test_stress_I8_killed_twice_in_a_row_each_stop_is_logged_once(self):
        first = self.die()
        self.prompt()
        second = self.die()
        self.assertNotEqual(first, second)
        self.prompt()
        self.prompt()                                                          # up again: no third line
        lines = [x for x in self.log().splitlines() if x.startswith("[board-up]")]
        self.assertEqual(len(lines), 2, lines)
        self.assertIn("process %d" % first, lines[0])
        self.assertIn("process %d" % second, lines[1])


if __name__ == "__main__":
    unittest.main()
