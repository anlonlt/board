#!/usr/bin/env python3
"""C14 (owner, 2026-12-08): `board_token.py forget` makes old tokens stop unlocking a running board at once; a token the
owner keeps still unlocks, with no expiry. Runs with a temp XDG_CONFIG_HOME: never the real ~/.config."""
import http.client
import importlib.util
import json
import os
import shutil
import tempfile
import threading
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


board_server = _load("kit_board_server_c14", os.path.join(ROOT, "kit", "board", "board_server.py"))
board_token = _load("kit_board_token_c14", os.path.join(ROOT, "kit", "board", "board_token.py"))


class ForgetOnARunningBoard(unittest.TestCase):
    def setUp(self):
        self.xdg = tempfile.mkdtemp(prefix="kit-c14-xdg-")
        self.old_xdg = os.environ.get("XDG_CONFIG_HOME")
        os.environ["XDG_CONFIG_HOME"] = self.xdg
        self.td = tempfile.mkdtemp(prefix="kit-c14-")
        os.makedirs(os.path.join(self.td, ".kit"))
        shutil.copyfile(os.path.join(ROOT, "kit", "board", "board.template.html"), os.path.join(self.td, ".kit", "board.html"))
        self.srv, _ = board_server.start_server(self.td, host="127.0.0.1", port=0, token="current-tok")
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        if self.old_xdg is None:
            os.environ.pop("XDG_CONFIG_HOME", None)
        else:
            os.environ["XDG_CONFIG_HOME"] = self.old_xdg
        shutil.rmtree(self.xdg, True)
        shutil.rmtree(self.td, True)

    def unlock(self, tok):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=30)
        c.request("POST", "/_api/unlock", body=json.dumps({"token": tok}), headers={"Content-Type": "application/json"})
        r = c.getresponse()
        r.read()
        c.close()
        return r.status

    def test_forgotten_tokens_get_401_kept_and_current_still_unlock(self):
        board_token.retire("leaked-old", None)
        board_token.retire("phone-old", None)
        self.assertEqual(self.unlock("leaked-old"), 200, "before forget, a retired token unlocks (the phone convenience)")
        self.assertEqual(board_token.forget(keep=["phone-old"]), (1, 1))
        self.assertEqual(self.unlock("leaked-old"), 401, "forgotten: refused at once, no restart")
        self.assertEqual(self.unlock("phone-old"), 200, "kept by the owner")
        self.assertEqual(self.unlock("current-tok"), 200, "the current token always works")


if __name__ == "__main__":
    unittest.main()
