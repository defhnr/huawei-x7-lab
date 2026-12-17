import asyncio
import json
import tempfile
import unittest
from pathlib import Path

import asyncssh

from lab import auth, state
from lab.__main__ import control, execute, listen
from lab.cli import CLI

PASSWORD = "CadastroFicticio@123"
CHANGED = "AlteradaFicticia@456"


class UserFlow(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(setattr, state, "DATA", state.DATA)
        state.DATA = Path(tmp.name)
        self.cli = CLI()
        self.send("enable", "config")

    def send(self, *lines, cli=None):
        cli = cli or self.cli
        output = []
        for line in lines:
            out = execute(cli, line)
            self.assertNotIn("Failure:", out, line + ": " + out)
            output.append(out)
        return "\n".join(output)

    def add_user(self, name, level=3, reenter=1, info="", password=PASSWORD):
        return self.send(
            "terminal user name",
            name,
            password,
            password,
            "",
            str(level),
            str(reenter),
            info,
            "n",
        )

    def session(self, username):
        with state.state() as (s, _):
            auth.change_password(s, username, CHANGED)
            cli = CLI(s["generation"], username)
            cli.begin(s)
        return cli

    def test_complete_registration_password_change_and_persistence(self):
        out = self.add_user("leandro", 1, 4, "Equipe de suporte")
        self.assertIn("User profile name", out)
        self.assertIn("Common User", out)
        self.assertIn("Reenter Number", out)
        self.assertNotIn(PASSWORD, out)
        with state.state() as (s, _):
            self.assertEqual(
                auth.attributes(s, "leandro"),
                {
                    "profile": "root",
                    "level": 1,
                    "reenter": 4,
                    "info": "Equipe de suporte",
                },
            )
            self.assertTrue(auth.authenticate(s, "leandro", PASSWORD))
            self.assertNotIn(PASSWORD, json.dumps(s))
        self.session("leandro")
        self.send("save")
        control(["reboot"])
        with state.state() as (s, _):
            self.assertTrue(auth.authenticate(s, "leandro", CHANGED))
            self.assertEqual(auth.attributes(s, "leandro")["level"], 1)
            self.assertEqual(auth.attributes(s, "leandro")["info"], "Equipe de suporte")

    def test_bad_password_and_confirmation_do_not_abort_the_wizard(self):
        self.send("terminal user name", "leandro")
        self.assertIn("Failure:", execute(self.cli, "curta"))
        self.assertTrue(self.cli.creating)
        self.assertIn("User Password", self.cli.input_prompt())
        self.send(PASSWORD)
        self.assertIn("Failure:", execute(self.cli, CHANGED))
        self.assertIn("User Password", self.cli.input_prompt())
        self.send(PASSWORD, PASSWORD, "root", "3", "1")
        with state.state() as (s, _):
            self.assertNotIn("leandro", s["run"]["users"])
        self.send("", "n")
        with state.state() as (s, _):
            self.assertIn("leandro", s["run"]["users"])

    def test_metadata_validation_preserves_the_current_step(self):
        self.send("terminal user name", "leandro", PASSWORD, PASSWORD)
        for bad in ["x" * 16, "perfil-nao-criado"]:
            self.assertIn("Failure:", execute(self.cli, bad))
            self.assertIn("profile name", self.cli.input_prompt())
        self.send("")
        self.assertIn("Failure:", execute(self.cli, "4"))
        self.assertIn("User's Level", self.cli.input_prompt())
        self.send("2")
        self.assertIn("Failure:", execute(self.cli, "5"))
        self.assertIn("Reenter", self.cli.input_prompt())
        self.send("0")
        self.assertIn("Failure:", execute(self.cli, "x" * 31))
        self.send("Contato", "n")
        self.assertIn("Operator", self.send("display terminal user name leandro"))
        self.assertIn("Contato", self.send("display terminal user all"))

    def test_repeat_and_cancel_do_not_create_partial_accounts(self):
        self.send(
            "terminal user name", "primeiro", PASSWORD, PASSWORD, "", "3", "1", ""
        )
        self.assertIn("Failure:", execute(self.cli, "talvez"))
        self.send("y", "segundo", PASSWORD)
        self.cli.cancel()
        self.send("display terminal user all")
        with state.state() as (s, _):
            self.assertIn("primeiro", s["run"]["users"])
            self.assertNotIn("segundo", s["run"]["users"])

    def test_common_user_and_operator_have_distinct_permissions(self):
        self.add_user("comum01", 1)
        common = self.session("comum01")
        self.send(
            "display version", "enable", "display current-configuration", cli=common
        )
        for command in ["config", "save"]:
            self.assertIn("Permissão insuficiente", execute(common, command))
        self.add_user("opera01", 2)
        operator = self.session("opera01")
        self.send("enable", "config", "vlan 200", "save", cli=operator)
        for command in [
            "terminal user name",
            "terminal user delete comum01",
            "sysman service ssh enable",
        ]:
            self.assertIn("Permissão insuficiente", execute(operator, command))
            self.assertIsNone(operator.pending)
        self.send("return", cli=operator)
        self.assertIn("Permissão insuficiente", execute(operator, "reboot"))

    def test_administrator_can_only_manage_lower_levels(self):
        self.add_user("admin01", 3)
        admin = self.session("admin01")
        self.send(
            "enable",
            "config",
            "terminal user name",
            "admin02",
            PASSWORD,
            PASSWORD,
            "root",
            cli=admin,
        )
        self.assertIn("nível inferior", execute(admin, "3"))
        self.send("2", "1", "", "n", cli=admin)
        self.assertIn(
            "não pode ser removido", execute(admin, "terminal user delete root")
        )
        self.assertIn("nível inferior", execute(admin, "terminal user delete admin01"))
        self.send("terminal user delete admin02", cli=admin)

    def test_password_limit_matches_the_128_character_prompt(self):
        password = "Aa1@" + "x" * 124
        self.send("terminal user name", "limite1")
        self.assertIn("Failure:", execute(self.cli, password + "x"))
        self.send(password, password, "root", "3", "1", "", "n")
        with state.state() as (s, _):
            self.assertTrue(auth.authenticate(s, "limite1", password))

    def test_legacy_user_keeps_its_credentials_and_administrator_access(self):
        with state.state() as (s, _):
            s["run"]["users"]["antigo1"] = auth.encode(PASSWORD)
        with state.state() as (s, _):
            self.assertTrue(auth.authenticate(s, "antigo1", PASSWORD))
            self.assertEqual(auth.attributes(s, "antigo1")["level"], 3)
        self.assertIn("Administrator", self.send("display terminal user name antigo1"))

    def test_concurrent_duplicate_returns_to_the_name_prompt(self):
        self.send("terminal user name", "repetido", PASSWORD, PASSWORD, "", "3", "1")
        other = CLI()
        self.send(
            "enable",
            "config",
            "terminal user name",
            "repetido",
            CHANGED,
            CHANGED,
            "",
            "2",
            "1",
            "",
            "n",
            cli=other,
        )
        self.assertIn("outra sessão", execute(self.cli, ""))
        self.assertIn("User Name", self.cli.input_prompt())
        with state.state() as (s, _):
            self.assertTrue(auth.authenticate(s, "repetido", CHANGED))
            self.assertFalse(auth.authenticate(s, "repetido", PASSWORD))

    async def test_real_ssh_registration_prompts_retry_and_restricted_login(self):
        with state.state() as (s, _):
            auth.change_password(s, "root", CHANGED)
        async with asyncio.timeout(25), await listen(port=0) as listener:
            opts = dict(
                host="127.0.0.1",
                port=listener.get_port(),
                known_hosts=None,
                client_keys=None,
            )
            async with asyncssh.connect(
                username="root", password=CHANGED, **opts
            ) as conn:
                p = await conn.create_process(term_type="xterm", term_size=(120, 80))
                await p.stdout.readuntil("huawei>")

                async def send(line, end):
                    p.stdin.write(line + "\r")
                    return await p.stdout.readuntil(end)

                await send("enable", "huawei#")
                await send("config", "huawei(config)#")
                await send("terminal user name", "User Name(length<6,15>): ")
                await send("leandro", "User Password(length<12,128>): ")
                failed = await send("curta", "User Password(length<12,128>): ")
                self.assertIn("Failure:", failed)
                self.assertNotIn("curta", failed)
                self.assertNotIn(
                    PASSWORD, await send(PASSWORD, "Confirm Password(length<12,128>): ")
                )
                self.assertNotIn(
                    PASSWORD,
                    await send(PASSWORD, "User profile name(<=15 chars)[root]: "),
                )
                await send("", "Administrator: ")
                await send("1", "Permitted Reenter Number(0--4): ")
                await send("4", "User's Appended Info(<=30 chars): ")
                await send("Suporte", "Repeat this operation? (y/n)[n]: ")
                await send("n", "huawei(config)#")
                p.stdin.write("\x04")
                await p.wait()
            async with asyncssh.connect(
                username="leandro", password=PASSWORD, **opts
            ) as conn:
                p = await conn.create_process(term_type="xterm")
                await p.stdout.readuntil("New password: ")
                p.stdin.write(CHANGED + "\r")
                await p.stdout.readuntil("Confirm password: ")
                p.stdin.write(CHANGED + "\r")
                await p.stdout.readuntil("huawei>")
                p.stdin.write("enable\r")
                await p.stdout.readuntil("huawei#")
                p.stdin.write("config\r")
                denial = await p.stdout.readuntil("huawei#")
                self.assertIn("Permissão insuficiente", denial)
                p.stdin.write("\x04")
                await p.wait()
