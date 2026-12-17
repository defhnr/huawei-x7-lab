import asyncio
import json
import sqlite3
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

import asyncssh

from lab import auth, state
from lab.__main__ import console, control, execute, listen
from lab.cli import CLI, render

PASSWORD = "RaizFicticia@123"
OTHER = "OutraFicticia@456"


class InitialSetup(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(setattr, state, "DATA", state.DATA)
        state.DATA = Path(tmp.name)
        self.cli = CLI()

    def run_commands(self, commands):
        outputs = []
        for line in commands.splitlines():
            output = execute(self.cli, line)
            self.assertNotIn("Failure:", output, line + ": " + output)
            outputs.append(output)
        return "\n".join(outputs)

    def reject(self, command, contains=None):
        with state.state() as (s, _):
            before = deepcopy(s)
        output = execute(self.cli, command)
        self.assertIn("Failure:", output)
        if contains:
            self.assertIn(contains, output)
        with state.state() as (s, _):
            self.assertEqual(before, s)

    def test_initial_network_configuration_roundtrip(self):
        self.run_commands("""enable
config
board confirm 0
sysman server source ssh any-interface
sysman service ssh enable
sysman server source telnet any-interface
sysman service telnet enable
vlan 100
interface vlanif 100
ip address 172.16.255.2 30
quit
ip route-static 0.0.0.0 0 172.16.255.1
link-aggregation 0/8 0 egress-ingress workmode lacp-static
link-aggregation add-member 0/8/0 0/8 1
port vlan 100 0/8 0
vlan 1001
port vlan 1001 0/8 0
xpon port ont-auto-find all enable
xpon ont-fec all enable
save""")
        with state.state() as (s, _):
            before = deepcopy(s["run"])
            self.assertEqual(len(before["auto"]), 48)
            self.assertEqual(len(before["fec"]), 48)
            self.assertEqual(before, s["saved"])
        path = str(state.DATA / "rede.json")
        control(["export", path])
        control(["factory", "--confirm"])
        control(["import", path])
        with state.state() as (s, _):
            self.assertEqual(s["run"], before)

    def test_lacp_members_and_validation(self):
        self.run_commands("""enable
config
link-aggregation 0/8 0 egress-ingress workmode lacp-static
link-aggregation add-member 0/8/0 0/8 1""")
        self.reject("link-aggregation add-member 0/8/0 0/8 1", "já agregada")
        self.reject("link-aggregation 0/8 1 ingress workmode lacp-static")
        self.reject("link-aggregation add-member 0/8/0 0/3 1", "Uplink da X7")
        self.reject("undo link-aggregation add-member 0/8/0 0/8 0")
        self.run_commands("undo link-aggregation add-member 0/8/0 0/8 1")
        with state.state() as (s, _):
            self.assertEqual(s["run"]["lag"]["0/8/0"]["members"], ["0/8/0"])
        self.run_commands("undo link-aggregation 0/8 0")
        self.assertIn("Total: 0", self.run_commands("display link-aggregation all"))

    def test_fec_does_not_enable_discovery_and_combo_is_not_gpon(self):
        self.run_commands(
            "enable\nconfig\nboard confirm 0/1\ninterface gpon 0/1\nport 0 fec enable"
        )
        with state.state() as (s, _):
            self.assertEqual(s["run"]["fec"], {"0/1/0": True})
            self.assertFalse(s["run"]["auto"])
        self.reject("port 16 fec enable")
        self.reject("port flex-mode 1 combo-pon xgs/g wdm", "H901GPSF")
        self.run_commands("port 0 ont-auto-find enable\nport 0 fec disable")
        with state.state() as (s, _):
            self.assertFalse(s["run"]["fec"])
            self.assertIn("0/1/0", s["run"]["auto"])

    def test_global_commands_only_touch_confirmed_present_boards(self):
        self.run_commands("enable\nconfig")
        self.reject("xpon ont-fec all enable", "Confirme")
        self.run_commands("board confirm 0/1\nxpon ont-fec all enable")
        with state.state() as (s, _):
            self.assertEqual(len(s["run"]["fec"]), 16)
        self.run_commands(
            "interface gpon 0/1\nxpon port ont-auto-find all enable\nxpon ont-fec all disable"
        )
        with state.state() as (s, _):
            self.assertEqual(len(s["run"]["auto"]), 16)
            self.assertFalse(s["run"]["fec"])

    def test_x2_uplink_is_not_silently_remapped(self):
        self.run_commands("enable\nconfig\nvlan 100")
        self.reject("port vlan 100 0/3 0", "Uplink da X7")
        self.reject(
            "link-aggregation 0/3 0 egress-ingress workmode lacp-static", "Uplink da X7"
        )

    def test_root_first_login_changes_password_and_preserves_it_on_reboot(self):
        lines = iter(["root", "quit"])
        passwords = iter(["admin123", PASSWORD, PASSWORD])
        output = []
        self.assertTrue(
            console(
                input_fn=lambda p: next(lines),
                password_fn=lambda p: next(passwords),
                output=output.append,
            )
        )
        self.assertNotIn(PASSWORD, "\n".join(output))
        control(["reboot"])
        with state.state() as (s, _):
            self.assertTrue(auth.authenticate(s, "root", PASSWORD))
            self.assertFalse(auth.authenticate(s, "root", "admin123"))
            self.assertFalse(auth.must_change(s, "root"))
            self.assertEqual(s["run"], state.config())
            self.assertNotIn(PASSWORD, json.dumps(s))

    def test_password_change_cannot_be_bypassed_with_cancel_or_cli_command(self):
        lines = iter(["root", "quit"])
        values = iter(
            [
                "admin123",
                KeyboardInterrupt(),
                "enable",
                PASSWORD,
                OTHER,
                PASSWORD,
                PASSWORD,
            ]
        )
        output = []

        def password(prompt):
            value = next(values)
            if isinstance(value, BaseException):
                raise value
            return value

        self.assertTrue(
            console(
                input_fn=lambda p: next(lines),
                password_fn=password,
                output=output.append,
            )
        )
        self.assertTrue(any("Failure:" in x for x in output))
        with state.state() as (s, _):
            self.assertTrue(auth.authenticate(s, "root", PASSWORD))
            self.assertEqual(s["run"], state.config())

    def test_failed_authentication_and_abandoned_first_access(self):
        with state.state() as (s, _):
            self.assertFalse(auth.authenticate(s, "root", "senha-inválida"))
            self.assertFalse(auth.authenticate(s, "lab", "lab"))
        self.assertFalse(
            console(
                input_fn=lambda p: "root",
                password_fn=lambda p: "wrong",
                output=lambda v: None,
            )
        )
        names = iter(["root"])
        passwords = iter(["admin123", EOFError()])

        def password(prompt):
            x = next(passwords)
            if isinstance(x, BaseException):
                raise x
            return x

        console(
            input_fn=lambda p: next(names), password_fn=password, output=lambda v: None
        )
        with state.state() as (s, _):
            self.assertTrue(auth.must_change(s, "root"))

    def test_new_user_changes_password_and_removed_session_is_closed(self):
        self.run_commands(
            "enable\nconfig\nterminal user name\naluno1\n"
            + PASSWORD
            + "\n"
            + PASSWORD
            + "\nroot\n3\n1\n\nn"
        )
        with state.state() as (s, _):
            self.assertTrue(auth.authenticate(s, "aluno1", PASSWORD))
            student = CLI(s["generation"], "aluno1")
            student.begin(s)
        self.assertNotIn("Failure:", execute(student, OTHER))
        self.assertNotIn("Failure:", execute(student, OTHER))
        with state.state() as (s, _):
            self.assertTrue(auth.authenticate(s, "aluno1", OTHER))
            self.assertFalse(auth.authenticate(s, "aluno1", PASSWORD))
        self.run_commands("terminal user delete aluno1")
        self.assertIn("Reconecte", execute(student, "enable"))
        self.assertTrue(student.closed)

    def test_extended_bios_password_is_hidden_and_not_exported(self):
        self.run_commands(
            "enable\nconfig\nsysman security extended-bios password all\nFicticia@12345\nFicticia@12345"
        )
        with state.state() as (s, _):
            self.assertTrue(auth.verify("Ficticia@12345", s["access"]["bios"]))
            self.assertNotIn("Ficticia@12345", json.dumps(s))
            self.assertNotIn("bios", "\n".join(render(s["run"])))

    def test_simultaneous_first_logins_cannot_replace_a_changed_password(self):
        with state.state() as (s, _):
            first, second = CLI(s["generation"], "root"), CLI(s["generation"], "root")
            first.begin(s)
            second.begin(s)
        execute(first, PASSWORD)
        execute(first, PASSWORD)
        self.assertIn("Reconecte", execute(second, OTHER))
        self.assertTrue(second.closed)
        self.assertIsNone(second.pending)
        with state.state() as (s, _):
            self.assertTrue(auth.authenticate(s, "root", PASSWORD))
            self.assertFalse(auth.authenticate(s, "root", OTHER))

    def test_bios_rejects_long_password_and_mismatch_without_changing_secret(self):
        self.run_commands("enable\nconfig\nsysman security extended-bios password all")
        self.assertIn("Failure:", execute(self.cli, "FicticiaMuitoLonga@12345"))
        self.assertIn("Failure:", execute(self.cli, "enable"))
        execute(self.cli, "Ficticia@12345")
        self.assertIn("Failure:", execute(self.cli, "Diferente@1234"))
        with state.state() as (s, _):
            self.assertIsNone(s["access"]["bios"])
        self.cli.cancel()
        self.run_commands("display version")

    def test_existing_encrypted_user_is_preserved_by_migration(self):
        with state.state() as (s, _):
            s["run"]["users"]["antigo1"] = auth.encode(PASSWORD)
        with state.state() as (s, _):
            self.assertTrue(auth.authenticate(s, "antigo1", PASSWORD))
            self.assertFalse(auth.must_change(s, "antigo1"))

    def test_old_database_checkpoint_and_export_are_migrated(self):
        old = state.factory()
        old.pop("access")
        for key in ("run", "saved"):
            for name in ("fec", "services", "sources"):
                old[key].pop(name)
            old[key]["vlan"]["100"] = {"type": "smart", "ports": []}
            old[key]["lag"]["0/8"] = "0-1"
        with sqlite3.connect(state.DATA / "lab.db") as db:
            db.execute("create table states(name text primary key, body text)")
            db.executemany(
                "insert into states values(?, ?)",
                [("", json.dumps(old)), ("antigo", json.dumps(old))],
            )
        with state.state() as (s, _):
            self.assertEqual(s["run"]["lag"]["0/8/0"]["members"], ["0/8/0", "0/8/1"])
            self.assertIn("100", s["saved"]["vlan"])
        control(["reboot"])
        control(["reboot"])
        control(["restore", "antigo"])
        with state.state() as (s, _):
            self.assertEqual(s["generation"], 3)
            self.assertIn("fec", s["run"])
        path = state.DATA / "antigo.json"
        path.write_text(
            json.dumps(
                [
                    "vlan 100 smart",
                    "link-aggregation 0/8 0-1 ingress workmode lacp-static",
                ]
            )
        )
        control(["import", str(path)])
        with state.state() as (s, _):
            self.assertIn("0/8/0", s["run"]["lag"])

    async def test_old_ssh_authentication_cannot_open_a_shell_after_password_changes(
        self,
    ):
        async with asyncio.timeout(20), await listen(port=0) as listener:
            async with asyncssh.connect(
                "127.0.0.1",
                listener.get_port(),
                username="root",
                password="admin123",
                known_hosts=None,
                client_keys=None,
            ) as conn:
                with state.state() as (s, _):
                    auth.change_password(s, "root", PASSWORD)
                p = await conn.create_process(term_type="xterm")
                result = await p.wait()
                self.assertEqual(result.exit_status, 1)
                self.assertIn("Reconecte", result.stdout)
                self.assertNotIn("huawei>", result.stdout)

    async def test_real_ssh_root_login_change_reconnect_and_service_simulation(self):
        async with asyncio.timeout(20), await listen(port=0) as listener:
            opts = dict(
                host="127.0.0.1",
                port=listener.get_port(),
                username="root",
                known_hosts=None,
                client_keys=None,
            )
            async with asyncssh.connect(password="admin123", **opts) as conn:
                p = await conn.create_process(term_type="xterm", term_size=(100, 80))
                await p.stdout.readuntil("New password: ")
                p.stdin.write(PASSWORD + "\r")
                first = await p.stdout.readuntil("Confirm password: ")
                self.assertNotIn(PASSWORD, first)
                p.stdin.write(PASSWORD + "\r")
                second = await p.stdout.readuntil("huawei>")
                self.assertNotIn(PASSWORD, second)
                for line in [
                    "enable",
                    "config",
                    "sysman service ssh disable",
                    "sysman service telnet enable",
                ]:
                    p.stdin.write(line + "\r")
                    text = await p.stdout.readuntil("#")
                    self.assertNotIn("Failure:", text)
                p.stdin.write("\x04")
                await p.wait()
            with self.assertRaises(asyncssh.PermissionDenied):
                async with asyncssh.connect(password="admin123", **opts):
                    pass
            async with asyncssh.connect(password=PASSWORD, **opts) as conn:
                p = await conn.create_process(term_type="xterm")
                self.assertIn("huawei>", await p.stdout.readuntil("huawei>"))
                p.stdin.write("\x04")
                await p.wait()
