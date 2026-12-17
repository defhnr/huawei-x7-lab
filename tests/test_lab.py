import asyncio
import tempfile
import unittest
from pathlib import Path

import asyncssh

from lab import state
from lab.__main__ import control, execute, listen
from lab.cli import CLI, options

SN = "4857544312345678"
FLOW = """enable
config
board confirm 0/1
vlan 100 smart
port vlan 100 0/8 0
dba-profile add profile-id 10 profile-name NET type4 max 102400
ont-lineprofile gpon profile-id 10 profile-name LP
tcont 1 dba-profile-id 10
gem add 1 eth tcont 1
gem mapping 1 0 vlan 100
commit
quit
ont-srvprofile gpon profile-id 10 profile-name SP
ont-port eth 1
commit
quit
interface gpon 0/1
port 0 ont-auto-find enable
ont add 0 0 sn-auth 4857544312345678 omci ont-lineprofile-id 10 ont-srvprofile-id 10 desc "Teste FTTH"
ont port native-vlan 0 0 eth 1 vlan 100 priority 0
quit
service-port 1 vlan 100 gpon 0/1/0 ont 0 gemport 1 multi-service user-vlan 100 tag-transform translate"""


class Lab(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(setattr, state, "DATA", state.DATA)
        state.DATA = Path(tmp.name)
        self.cli = CLI()

    def cmd(self, lines):
        for line in lines.splitlines():
            out = execute(self.cli, line)
            self.assertNotIn("Failure:", out, line + " " + out)
        return out

    def failcmd(self, line):
        with state.state() as (s, _):
            old = s
        self.assertIn("Failure:", execute(self.cli, line), line)
        with state.state() as (s, _):
            self.assertEqual(s, old)

    def test_empty(self):
        with state.state() as (s, _):
            self.assertFalse(any(v for k, v in s["run"].items() if k != "name"))
            self.assertEqual(s["run"], s["saved"])
            self.assertFalse(s["onus"] or s["links"] or s["events"])
        self.assertEqual(self.cmd("dis bo 0").count("Auto_find"), 3)
        self.assertIn("version", options("user", "disp "))
        self.failcmd("config")
        self.cmd("en\nconf")
        for bad in (
            "interface gpon 0/1",
            "vlan 4095 smart",
            "vlan 1 smart extra",
            "not-real",
            "board confirm 0/5",
            "dba-profile add profile-id 2 type3 assure 256 max 64",
        ):
            self.failcmd(bad)

    def test_gpon(self):
        control(["connect", "0/1/0", SN, "HG8010H"])
        before, after = FLOW.split("port 0 ont-auto-find enable\n")
        self.cmd(before)
        self.assertNotIn(SN, self.cmd("display ont autofind all"))
        self.assertIn(
            SN, self.cmd("port 0 ont-auto-find enable\ndisplay ont autofind 0")
        )
        self.cmd(after)
        self.assertNotIn(SN, self.cmd("display ont autofind all"))
        self.assertIn("no uplink", self.cmd("display service-port all"))
        control(["link", "0/8/0", "on"])
        self.assertIn("up", self.cmd("display service-port 1"))
        for bad in (
            "undo vlan 100",
            "dba-profile delete profile-id 10",
            "ont-lineprofile gpon delete profile-id 10",
            FLOW.splitlines()[-1]
            .replace("1 vlan", "2 vlan")
            .replace("user-vlan 100", "user-vlan 101"),
        ):
            self.failcmd(bad)
        self.cmd("interface gpon 0/1")
        self.failcmd("ont delete 0 0")
        self.failcmd(
            "ont add 0 1 sn-auth "
            + SN
            + " omci ont-lineprofile-id 10 ont-srvprofile-id 10"
        )
        self.assertIn("-18", self.cmd("display ont optical-info 0 0"))
        for k, v, expected in [
            ("power", "off", "Dying Gasp"),
            ("power", "on", "online"),
            ("loss", "15", "LOS"),
            ("loss", "0", "online"),
            ("cut", "on", "LOS"),
            ("cut", "off", "online"),
        ]:
            control(["set", SN, k, v])
            self.assertIn(expected, self.cmd("display ont info 0 0"))
        control(["set", SN, "mbps", "1300"])
        self.assertIn("saturation", self.cmd("display alarm active all"))
        self.assertIn("CLEAR LOS", self.cmd("display alarm history all"))
        control(["slot", "1", "off"])
        self.assertIn("Board offline", self.cmd("display ont info 0 all"))
        control(["slot", "1", "on"])
        self.cmd(
            "quit\nont-srvprofile gpon profile-id 10\nont-port eth 4\ncommit\nquit"
        )
        self.assertIn("mismatch", self.cmd("display service-port all"))
        control(["disconnect", SN])
        self.assertIn("LOS", self.cmd("display ont info by-sn " + SN))
        self.cmd(
            "undo service-port 1\ninterface gpon 0/1\nont delete 0 0\nquit\nundo port vlan 100 0/8 0\nundo vlan 100"
        )
        self.assertIn("Total: 0", self.cmd("display vlan all"))

    def test_lesson(self):
        self.cmd(FLOW)
        self.cmd("""sysname LAB
interface meth 0
ip address 192.0.2.2 255.255.255.0
quit
interface vlanif 100
ip address 198.51.100.2 24
quit
ip route-static 0.0.0.0 0 192.0.2.1
interface mpu 0/8
auto-neg 0 disable
display port state all
quit
link-aggregation 0/8 0-1 ingress workmode lacp-static
time 12:00:00 2026-01-01
save""")
        self.assertIn("2026-01-01", self.cmd("display time"))
        original = self.cmd("display saved-configuration")
        self.cmd("vlan 200 smart")
        control(["checkpoint", "Aula 1"])
        control(["reboot"])
        self.assertIn("reset", self.cmd("enable"))
        self.assertEqual(original, self.cmd("enable\ndisplay current-configuration"))
        path = str(state.DATA / "b.json")
        control(["export", path])
        control(["factory", "--confirm"])
        with state.state() as (s, _):
            self.assertEqual(s, state.factory() | {"generation": 2})
        control(["import", path])
        self.cmd("enable")
        self.assertEqual(original, self.cmd("enable\ndisplay current-configuration"))
        control(["restore", "Aula 1"])
        self.cmd("enable")
        self.assertIn("200", self.cmd("enable\ndisplay vlan all"))
        self.assertEqual(original, self.cmd("display saved-configuration"))

    def test_user(self):
        self.cmd(
            "enable\nconfig\nterminal user name\naluno1\nFicticia@12345\nFicticia@12345\nroot\n3\n1\n\nn"
        )
        self.assertIn("aluno1", self.cmd("display terminal user all"))
        self.cmd("terminal user delete aluno1")

    async def test_ssh(self):
        async with asyncio.timeout(15), await listen(port=0) as listener:
            async with asyncssh.connect(
                "127.0.0.1",
                listener.get_port(),
                username="root",
                password="admin123",
                known_hosts=None,
                client_keys=None,
            ) as conn:
                p = await conn.create_process(term_type="xterm", term_size=(100, 10))

                async def send(line, end):
                    p.stdin.write(line)
                    return await p.stdout.readuntil(end)

                await send("", "New password: ")
                await send("Ficticia@12345\r", "Confirm password: ")
                await send("Ficticia@12345\r", "huawei>")
                self.assertIn("version", await send("dis ?", "version"))
                self.assertIn("SPC200", await send("ver\r", "SPC200"))
                await send("\x1b[A\r", "SPC200")
                await send("en\t\r", "huawei#")
                await send("disp bo 0\r", "More")
                await send("q", "huawei#")
                for line in FLOW.splitlines()[1:]:
                    out = await send(line + "\r", "#")
                    self.assertNotIn("Failure:", out, line)
                self.assertIn(
                    "LOS", await send("display service-port all\r", "huawei(config)#")
                )
                p.stdin.write("\x04")
                await p.wait()

    def test_router(self):
        self.cmd(FLOW)
        self.failcmd("mac-address static service-port 9 0200-1234-5678")
        self.cmd("mac-address static service-port 1 0200-1234-5678")
        self.assertIn("0200-", self.cmd("display mac-address service-port 1"))
        self.failcmd("undo service-port 1")
        self.cmd("interface gpon 0/1")
        self.failcmd("ont internet-config 0 0 ip-index 0")
        self.failcmd("ont port route 0 0 eth 1-4 enable")
        self.cmd("""ont modify 0 0 desc Test
ont ipconfig 0 0 ip-index 0 pppoe vlan 100 priority 0 user-account username ficticio password lab
ont internet-config 0 0 ip-index 0
ont port route 0 0 eth 1 enable
quit""")
        self.assertIn("router/pppoe", self.cmd("display service-port all"))
        path = str(state.DATA / "config.json")
        control(["export", path])
        control(["import", path])
        self.cmd("enable")
        self.assertIn("router/pppoe", self.cmd("enable\ndisplay service-port all"))
        self.cmd("config\nundo mac-address static service-port 1 0200-1234-5678")
        self.assertIn("Total: 0", self.cmd("display mac-address"))
        Path(path).write_text('["vlan 0 smart"]')
        with self.assertRaises(ValueError):
            control(["import", path])
        self.assertIn("100", self.cmd("display vlan all"))

    def test_maintenance(self):
        self.cmd("enable\nconfig\nvlan 100 smart\nsave\nquit\nerase flash data\nn")
        self.assertIn("100", self.cmd("display saved-configuration"))
        self.cmd("erase flash data\ny")
        self.assertNotIn("100", self.cmd("display saved-configuration"))
        self.assertIn("100", self.cmd("display current-configuration"))
        self.cmd("reboot\ny")
        self.assertTrue(self.cli.closed)
        with state.state() as (s, _):
            self.assertEqual(s["run"], state.config())

    def test_profile_concurrency(self):
        self.cmd("""enable
config
dba-profile add profile-name FTTH type2 assure 10240
ont-lineprofile gpon profile-name LINHA
tcont 1 dba-profile-name FTTH
gem add 1 eth tcont 1
gem mapping 1 0 vlan 200
commit""")
        other = CLI()
        for line in (
            "enable",
            "config",
            "ont-lineprofile gpon profile-id 1",
            "gem mapping 1 1 vlan 201",
            "commit",
        ):
            self.assertEqual(execute(other, line), "")
        self.cmd("undo gem mapping 1 0")
        self.failcmd("commit")
        self.assertIn(
            "201", self.cmd("quit\ndisplay ont-lineprofile gpon profile-id 1")
        )
        self.cmd(
            "ont-lineprofile gpon profile-id 1\nundo gem mapping 1 0\nundo gem mapping 1 1\nundo gem add 1\nundo tcont 1\ncommit\nquit\nont-lineprofile gpon delete profile-id 1\ndba-profile delete profile-id 1"
        )
        self.assertIn("Total: 0", self.cmd("display dba-profile all"))

    def test_translation(self):
        self.cmd(FLOW)
        self.cmd("interface gpon 0/1\nont port native-vlan 0 0 eth 1 vlan 50\nquit")
        self.assertIn("check-VLAN", self.cmd("display service-port 1"))
        self.cmd(
            "ont-srvprofile gpon profile-id 10\nport vlan eth 1 translation 100 user-vlan 50\ncommit\nquit"
        )
        self.assertNotIn("check-VLAN", self.cmd("display service-port 1"))

    def test_network(self):
        self.cmd("enable\nconfig\nboard confirm 0\nvlan 2 standard\ninterface vlanif 2")
        self.failcmd("ip address 10.0.0.256 24")
        self.cmd("ip address 192.0.2.1 24\nquit")
        self.failcmd("undo vlan 2")
        self.assertIn("192.0.2.1", self.cmd("display ip interface brief"))
        self.cmd("interface vlanif 2\nundo ip address\nquit\nundo vlan 2")
        self.cmd("ip route-static 0.0.0.0 0 192.0.2.1")
        self.assertIn("192.0.2.1", self.cmd("display ip routing-table"))
        self.cmd(
            "undo ip route-static 0.0.0.0 0 192.0.2.1\nlink-aggregation 0/8 0-1 ingress workmode lacp-static"
        )
        self.assertIn("0/8/1", self.cmd("display link-aggregation all"))
        self.cmd("undo link-aggregation 0/8 0-1")
        self.assertIn(
            "disable",
            self.cmd("interface mpu 0/8\nauto-neg 1 disable\ndisplay port state 1"),
        )
        self.assertIn(
            "disable",
            self.cmd(
                "quit\ninterface gpon 0/3\nport 15 ont-auto-find disable\ndisplay port state 15"
            ),
        )
