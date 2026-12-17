import asyncio
import contextlib
import errno
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import asyncssh

from lab import state
from lab import auth
from lab.__main__ import console, control, listen, main
from tests.test_lab import FLOW


class Interface(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(setattr, state, "DATA", state.DATA)
        state.DATA = Path(tmp.name) / "aula" / "dados"
        with state.state() as (s, _):
            auth.change_password(s, "root", "RaizFicticia@123")

    def practice(self, lines, **kwargs):
        read = kwargs.pop("input_fn", lambda prompt: next(lines))
        passwords = kwargs.pop("password_fn", lambda prompt: "RaizFicticia@123")
        first = True

        def username_or_command(prompt):
            nonlocal first
            if first:
                first = False
                return "root"
            return read(prompt)

        return console(input_fn=username_or_command, password_fn=passwords, **kwargs)

    def test_console_provisions_and_preserves_lesson(self):
        lines = iter(FLOW.splitlines() + ["save", "return", "quit", "quit"])
        output = []
        self.practice(lines, output=output.append)
        self.assertFalse(any("Failure:" in x for x in output))
        with state.state() as (s, _):
            self.assertEqual(s["run"], s["saved"])
            self.assertIn("1", s["run"]["sp"])
            original = s["run"]
        second = iter(["quit"])
        self.practice(second, output=output.append)
        with state.state() as (s, _):
            self.assertEqual(original, s["run"])

    def test_console_help_and_invalid_input(self):
        lines = iter(["?", "display ?", 'display "?', "not-a-command", "quit"])
        output = []
        self.practice(lines, output=output.append)
        self.assertTrue(any("version" in x for x in output))
        self.assertTrue(any("Failure:" in x for x in output))
        with state.state() as (s, _):
            self.assertEqual(s["run"], state.config())

    def test_console_password_uses_separate_reader(self):
        lines = iter(
            [
                "enable",
                "config",
                "terminal user name",
                "aluno1",
                "root",
                "3",
                "1",
                "",
                "n",
                "return",
                "quit",
                "quit",
            ]
        )
        passwords = iter(["RaizFicticia@123", "Ficticia@12345", "Ficticia@12345"])
        prompts = []
        output = []

        def password(prompt):
            prompts.append(prompt)
            return next(passwords)

        self.practice(
            lines,
            password_fn=password,
            output=output.append,
        )
        self.assertEqual(len(prompts), 3)
        self.assertNotIn("Ficticia@12345", "\n".join(output))
        with state.state() as (s, _):
            self.assertIn("aluno1", s["run"]["users"])

    def test_console_cancel_and_eof_preserve_state(self):
        calls = iter(
            [
                "enable",
                "config",
                "vlan 100 smart",
                "terminal user name",
                KeyboardInterrupt(),
                "display vlan all",
                EOFError(),
            ]
        )
        output = []

        def read(prompt):
            x = next(calls)
            if isinstance(x, BaseException):
                raise x
            return x

        self.practice(None, input_fn=read, output=output.append)
        self.assertTrue(any("Entrada cancelada" in x for x in output))
        self.assertTrue(any("100" in x for x in output))
        with state.state() as (s, _):
            self.assertIn("100", s["run"]["vlan"])
            self.assertFalse(s["run"]["users"])

    def test_help_does_not_create_database(self):
        state.DATA = state.DATA / "help"
        with contextlib.redirect_stdout(io.StringIO()) as output:
            with self.assertRaises(SystemExit) as exc:
                main(["--help"])
        self.assertEqual(exc.exception.code, 0)
        self.assertIn("--data-dir", output.getvalue())
        self.assertFalse(state.DATA.exists())

    def test_data_directory_isolated_from_original_progress(self):
        original = state.DATA
        control(["slot", "1", "off"])
        other = original.parent / "outro laboratorio" / "dados"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["--data-dir", str(other), "show"]), 0)
        self.assertTrue((other / "lab.db").exists())
        with state.state() as (s, _):
            self.assertIn("1", s["slots"])
        state.DATA = original
        with state.state() as (s, _):
            self.assertNotIn("1", s["slots"])

    def test_invalid_port_is_rejected_without_creating_data(self):
        state.DATA = state.DATA / "invalid"
        for port in ["0", "65536", "abc"]:
            with self.subTest(port=port), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as exc:
                    main(["--port", port])
                self.assertEqual(exc.exception.code, 2)
        self.assertFalse(state.DATA.exists())

    def test_busy_port_reports_next_step(self):
        async def busy(port):
            raise OSError(errno.EADDRINUSE, "address already in use")

        with (
            patch("lab.__main__.serve", busy),
            contextlib.redirect_stderr(io.StringIO()) as output,
        ):
            self.assertEqual(main(["--port", "6001"]), 1)
        self.assertIn("--port 6002", output.getvalue())
        self.assertIn("console", output.getvalue())

    async def test_two_servers_use_independent_ports(self):
        async with (
            asyncio.timeout(15),
            await listen(port=0) as first,
            await listen(port=0) as second,
        ):
            self.assertNotEqual(first.get_port(), second.get_port())
            for listener in [first, second]:
                async with asyncssh.connect(
                    "127.0.0.1",
                    listener.get_port(),
                    username="root",
                    password="RaizFicticia@123",
                    known_hosts=None,
                    client_keys=None,
                ) as conn:
                    p = await conn.create_process(term_type="xterm")
                    self.assertIn("huawei>", await p.stdout.readuntil("huawei>"))
                    p.stdin.write("\x04")
                    await p.wait()
