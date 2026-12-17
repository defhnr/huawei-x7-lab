import ipaddress
import re
import shlex
import time
from copy import deepcopy
from datetime import datetime

from . import auth
from .state import (
    BOARDS,
    alarms,
    check,
    config,
    load,
    match,
    num,
    port,
    ready,
    restart,
    serial,
    status,
)

VERSION = """  VERSION : MA5800V100R022C11
  PATCH   : SPC200
  PRODUCT : MA5800-X7
  Current Program Area : Area A
  Current Data Area : Area A"""
PROFILES = {
    "dba": "dba-profile",
    "line": "ont-lineprofile gpon",
    "srv": "ont-srvprofile gpon",
}
COMMON = """display version
display time
display board 0
display board <fs>
quit"""
SHOW = """display current-configuration
display saved-configuration
display vlan all
display vlan <vid>
display ip routing-table
display ip interface brief
display ont autofind all
display ont info by-sn <sn>
display service-port all
display service-port <index>
display service-port port <fsp>
display alarm active all
display alarm history all
display mac-address
display mac-address service-port <index>
display terminal user all
display terminal user name <user>
display link-aggregation all
save"""
MODES = {
    "user": "enable",
    "enable": """config
disable
reboot
erase flash data""",
    "config": """sysname <name>
terminal user name
terminal user delete <user>
time <time> <date>
time <date> <time>
board confirm <fs>
board confirm 0
vlan <vid> smart
vlan <vid> standard
vlan <vid>
undo vlan <vid>
port vlan <vid> <fs> <port>
undo port vlan <vid> <fs> <port>
interface gpon <fs>
interface mpu <fs>
interface meth 0
interface vlanif <vid>
ip route-static <network> <mask> <gateway>
undo ip route-static <network> <mask> <gateway>
link-aggregation <fs> <range> ingress workmode lacp-static
link-aggregation <fs> <range> egress-ingress workmode lacp-static
link-aggregation add-member <master> <fs> <port>
undo link-aggregation add-member <master> <fs> <port>
undo link-aggregation <fs> <range>
sysman server source ssh any-interface
sysman server source telnet any-interface
sysman service ssh enable
sysman service ssh disable
sysman service telnet enable
sysman service telnet disable
sysman security extended-bios password all
xpon port ont-auto-find all enable
xpon port ont-auto-find all disable
xpon ont-fec all enable
xpon ont-fec all disable
mac-address static service-port <index> <mac>
undo mac-address static service-port <index> <mac>
undo service-port <index>""",
    "mpu": """display port state all
display port state <port>
auto-neg <port> enable
auto-neg <port> disable""",
    "ip": """ip address <ip> <mask>
undo ip address""",
    "gpon": """port <port> ont-auto-find enable
port <port> ont-auto-find disable
port <port> fec enable
port <port> fec disable
port flex-mode <port> combo-pon xgs/g wdm
xpon port ont-auto-find all enable
xpon port ont-auto-find all disable
xpon ont-fec all enable
xpon ont-fec all disable
display port state <port>
display ont autofind <port>
display ont info <port> all
display ont info <port> <id>
display ont optical-info <port> <id>
ont delete <port> <id>
ont modify <port> <id> desc <text>
ont modify <port> <id> ont-lineprofile-id <line>
ont modify <port> <id> ont-srvprofile-id <srv>
ont ipconfig <port> <id> ip-index <index> pppoe vlan <vid> priority <pri> user-account username <user> password <password>
ont ipconfig <port> <id> ip-index <index> dhcp vlan <vid> priority <pri>
ont internet-config <port> <id> ip-index <index>
ont port route <port> <id> eth <range> enable
ont port route <port> <id> eth <range> disable
ont port native-vlan <port> <id> eth <uni> vlan <vid>
ont port native-vlan <port> <id> eth <uni> vlan <vid> priority <pri>""",
    "line": """tcont <t> dba-profile-id <dba>
tcont <t> dba-profile-name <name>
gem add <gem> eth tcont <t>
gem mapping <gem> <map> vlan <vid>
undo gem mapping <gem> <map>
undo gem add <gem>
undo tcont <t>
commit
display current-configuration""",
    "srv": """ont-port eth <count>
port vlan eth <uni> translation <vid> user-vlan <user>
commit
display current-configuration""",
}
for k, h in PROFILES.items():
    SHOW += f"\ndisplay {h} all\ndisplay {h} profile-id <id>"
    MODES["config"] += f"\n{h} delete profile-id <id>"
    for spec in [
        "profile-id <id>",
        "profile-id <id> profile-name <name>",
        "profile-name <name>",
    ]:
        if k == "dba":
            for t in [
                "type1 fix <rate>",
                "type2 assure <rate>",
                "type3 assure <min> max <rate>",
                "type4 max <rate>",
                "type5 fix <fix> assure <min> max <rate>",
            ]:
                MODES["config"] += f"\n{h} add {spec} {t}"
        else:
            MODES["config"] += f"\n{h} {spec}"
for idx in ["", "<index> "]:
    for tail in ["", " tag-transform translate", " tag-transform transparent"]:
        MODES["config"] += (
            f"\nservice-port {idx}vlan <vid> gpon <fsp> ont <id> gemport <gem> multi-service user-vlan <user>{tail}"
        )
for idx in ["", "<id> ", "ontid <id> "]:
    for tail in ["", " desc <text>"]:
        MODES["gpon"] += (
            f"\nont add <port> {idx}sn-auth <sn> omci ont-lineprofile-id <line> ont-srvprofile-id <srv>{tail}"
        )


def options(mode, line, execute=False):
    patterns = [
        p.split()
        for p in (
            COMMON
            + "\n"
            + MODES[mode]
            + ("\n" + SHOW + "\nreturn" if mode != "user" else "")
        ).splitlines()
    ]
    words = shlex.split(line)
    partial = "" if execute or line.endswith(" ") or not words else words.pop().lower()
    result = []
    for i, w in enumerate(words):
        keys = {a[i] for a in patterns if len(a) > i}
        choices = [k for k in keys if k.startswith(w.lower()) and not k.startswith("<")]
        if w.lower() in choices:
            choices = [w.lower()]
        check(len(choices) <= 1, "Ambiguous command")
        patterns = [
            a
            for a in patterns
            if len(a) > i and (a[i] in choices if choices else a[i].startswith("<"))
        ]
        check(
            patterns and w and w.isprintable(),
            "Unknown command or invalid parameter (lab)",
        )
        result.append(choices[0] if choices else w)
    if execute:
        check(any(len(a) == len(words) for a in patterns), "Incomplete command")
        return result
    return sorted(
        {
            a[len(words)] if len(a) > len(words) else "<cr>"
            for a in patterns
            if len(a) == len(words)
            and not partial
            or len(a) > len(words)
            and (a[len(words)].startswith(partial) or a[len(words)].startswith("<"))
        }
    )


def table(header, rows):
    rows = [header.split()] + [list(map(str, r)) for r in rows]
    widths = [max(map(len, col)) for col in zip(*rows)]
    lines = [
        "  " + "  ".join(w.ljust(n) for w, n in zip(r, widths)).rstrip() for r in rows
    ]
    sep = "  " + "-" * (len(lines[0]) - 2)
    return "\n".join([sep, lines[0], sep, *lines[1:], sep, f"  Total: {len(rows) - 1}"])


def free(d, limit, start=0):
    for i in range(start, limit):
        if str(i) not in d:
            return str(i)
    raise ValueError("No free ID")


def add(d, k, v):
    check(k not in d, "Already exists")
    d[k] = v


def vid(v):
    return num(v, 1, 4094)


def name(v):
    check(re.fullmatch(r"[\w.-]{1,50}", v))
    return v


def q(v):
    return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'


def profile(k, i, d):
    lines = [
        f"{PROFILES[k]} {'add ' if k == 'dba' else ''}profile-id {i} profile-name {d['name']}"
    ]
    if k == "dba":
        return [lines[0] + " " + d["spec"]]
    if k == "line":
        lines.extend(f" tcont {t} dba-profile-id {b}" for t, b in d["t"].items())
        lines.extend(f" gem add {g} eth tcont {t}" for g, t in d["gem"].items())
        lines.extend(f" gem mapping {j} vlan {v}" for j, v in d["map"].items())
    else:
        if "eth" in d:
            lines.append(" ont-port eth " + d["eth"])
        lines.extend(
            f" port vlan eth {u} translation {v} user-vlan {a}"
            for u, (v, a) in d["trans"].items()
        )
    return lines + [" commit", " quit"]


def render(c):
    lines = []
    if c["name"] != "huawei":
        lines.append("sysname " + c["name"])
    for i in c["boards"]:
        lines.append("board confirm 0/" + i)
    for v, d in c["vlan"].items():
        lines.append(f"vlan {v} {d['type']}")
        for p in d["ports"]:
            lines.append(f"port vlan {v} {p[:3]} {p[-1]}")
    for master, group in c["lag"].items():
        f, n = master.rsplit("/", 1)
        lines.append(
            f"link-aggregation {f} {n} {group['direction']} workmode lacp-static"
        )
        for member in group["members"]:
            if member != master:
                mf, mn = member.rsplit("/", 1)
                lines.append(f"link-aggregation add-member {master} {mf} {mn}")
    for proto, source in c["sources"].items():
        lines.append(f"sysman server source {proto} {source}")
    for proto, enabled in c["services"].items():
        lines.append(f"sysman service {proto} {'enable' if enabled else 'disable'}")
    for p, v in c["eth"].items():
        lines.extend(["interface mpu " + p[:3], f" auto-neg {p[-1]} {v}", " quit"])
    for f, ip in c["ip"].items():
        lines.extend(["interface " + f, " ip address " + ip, " quit"])
    for r in c["route"]:
        lines.append("ip route-static " + r)
    for k in PROFILES:
        for i, d in c[k].items():
            lines.extend(profile(k, i, d))
    for i in c["boards"]:
        f = "0/" + i
        block = [
            f" port {p[4:]} ont-auto-find enable"
            for p in c["auto"]
            if p.startswith(f + "/")
        ]
        block.extend(
            f" port {p[4:]} fec enable" for p in c["fec"] if p.startswith(f + "/")
        )
        for key, o in c["ont"].items():
            if key.startswith(f + "/"):
                block.append(
                    f" ont add {key[4:]} sn-auth {o['sn']} omci ont-lineprofile-id {o['line']} ont-srvprofile-id {o['srv']}"
                    + (" desc " + q(o["desc"]) if o["desc"] else "")
                )
                for j, v in c["native"].items():
                    if j.startswith(key + " "):
                        block.append(
                            f" ont port native-vlan {key[4:]} eth {j.split()[-1]} vlan {v}"
                        )
                for idx, wan in o.get("wan", {}).items():
                    block.append(f" ont ipconfig {key[4:]} ip-index {idx} {wan}")
                if "internet" in o:
                    block.append(
                        f" ont internet-config {key[4:]} ip-index {o['internet']}"
                    )
                if "route" in o:
                    block.append(f" ont port route {key[4:]} eth {o['route']} enable")
        if block:
            lines.extend(["interface gpon " + f, *block, " quit"])
    for i, b in c["sp"].items():
        lines.append(
            f"service-port {i} vlan {b['vlan']} gpon {b['key'].replace(' ', ' ont ')} gemport {b['gem']} multi-service user-vlan {b['user']}"
            + b["tag"]
        )
    lines.extend(
        f"mac-address static service-port {i} {mac}" for mac, i in c["mac"].items()
    )
    return lines


def validate(c):
    check(all(i in c["sp"] for i in c["mac"].values()), "Check static MAC bindings")
    for d in c["line"].values():
        check(
            all(b in c["dba"] for b in d["t"].values()), "DBA profile in use or missing"
        )
    for o in c["ont"].values():
        check(
            o["line"] in c["line"] and o["srv"] in c["srv"],
            "ONT profile in use or missing",
        )
    for o in c["ont"].values():
        n = c["srv"][o["srv"]].get("eth")
        if "route" in o:
            check(
                n and (n == "adaptive" or int(o["route"].split("-")[-1]) <= int(n)),
                "Invalid routed ETH port",
            )
    for j in c["native"]:
        key, u = j.rsplit(" ", 1)
        n = c["srv"][c["ont"][key]["srv"]].get("eth")
        check(n and (n == "adaptive" or int(u) <= int(n)), "Invalid ETH port")
    for b in c["sp"].values():
        check(
            b["key"] in c["ont"] and b["vlan"] in c["vlan"],
            "Check ONT and VLAN dependencies",
        )
        d = c["line"][c["ont"][b["key"]]["line"]]
        check(
            any(
                j.split()[0] == b["gem"] and v == b["user"] for j, v in d["map"].items()
            ),
            "GEM mapping does not match user VLAN",
        )


class CLI:
    def __init__(self, gen=0, username=None):
        self.mode = "user"
        self.gen = gen
        self.ctx = ""
        self.pending = None
        self.draft = None
        self.closed = False
        self.creating = False
        self.username = username
        self.login_required = False
        self.credential = None

    def begin(self, s):
        self.credential = deepcopy(auth.record(s, self.username))
        self.login_required = auth.must_change(s, self.username)
        if self.login_required:
            self.pending = ["login-password"]
            self.creating = True
            return (
                "Primeiro acesso: altere a senha antes de usar a CLI.\nNew password: "
            )
        return self.prompt(s["run"])

    def cancel(self):
        self.pending = ["login-password"] if self.login_required else None
        self.creating = self.login_required
        return "New password: " if self.login_required else None

    def prompt(self, c):
        suffix = {
            "user": ">",
            "enable": "#",
            "config": "(config)#",
            "gpon": f"(config-if-gpon-{self.ctx})#",
            "mpu": f"(config-if-mpu-{self.ctx})#",
            "ip": f"(config-if-{self.ctx.replace(' ', '')})#",
        }
        return c["name"] + suffix.get(
            self.mode, f"(config-gpon-{self.mode}profile-{self.ctx})#"
        )

    def run(self, s, line):
        if self.gen != s["generation"]:
            username = self.username
            self.__init__(s["generation"], username)
            if username is not None:
                self.closed = True
                return "Lab restored. Reconecte para autenticar no cenário atual."
            return "Lab restored. Session reset."
        if self.username is not None:
            if auth.record(s, self.username) != self.credential:
                self.closed = True
                self.pending = None
                self.creating = False
                return "Credencial alterada ou usuário removido. Reconecte."
            if self.login_required and self.pending is None:
                return self.begin(s)
        if self.pending is not None:
            return self.answer(s, line)
        if not line.strip():
            return ""
        a = options(self.mode, line, True)
        auth.authorize(s, self.username, a)
        c = s["run"]
        if a[0] == "display":
            return self.show(s, c, a[1:])
        if a[0] in ("enable", "disable", "config", "quit", "return"):
            if self.mode == "user" and a[0] == "quit":
                self.closed = True
            self.mode = {
                "disable": "user",
                "enable": "enable",
                "config": "config",
                "return": "enable",
                "quit": {"enable": "user", "config": "enable"}.get(self.mode, "config"),
            }[a[0]]
            self.draft = None
            self.ctx = ""
            return ""
        if a[0] == "save":
            s["saved"] = deepcopy(c)
            return "  Configuration saved successfully"
        if a[0] in ("erase", "reboot"):
            self.pending = a
            return (
                "Erase saved data"
                if a[0] == "erase"
                else "Reboot and discard unsaved changes"
            ) + "? (y/n)[n]: "
        if a[:3] == ["terminal", "user", "name"]:
            self.pending = {"kind": "user-create", "step": "name", "data": {}}
            self.creating = False
            return self.input_prompt()
        if a == ["sysman", "security", "extended-bios", "password", "all"]:
            self.pending = ["bios-password"]
            self.creating = True
            return "Extended BIOS password (12..15): "
        new = deepcopy(c)
        out = self.change(s, new, a)
        validate(new)
        s["run"] = new
        return out or ""

    def answer(self, s, line):
        a = self.pending
        if isinstance(a, dict) and a.get("kind") == "user-create":
            return self.create_user(s, line)
        if a and a[0] in ("login-password", "bios-password"):
            kind = a[0]
            try:
                auth.policy(line, 15 if kind == "bios-password" else 128)
                if len(a) == 1:
                    if kind == "login-password":
                        check(
                            not auth.authenticate(s, self.username, line),
                            "Use uma senha diferente",
                        )
                    self.pending = [kind, line]
                    return "Confirm password: "
                check(a[1] == line, "Passwords differ; digite uma nova senha")
                if kind == "login-password":
                    auth.change_password(s, self.username, line)
                    self.credential = deepcopy(auth.record(s, self.username))
                    self.login_required = False
                else:
                    s["access"]["bios"] = auth.encode(line)
                self.pending = None
                self.creating = False
                return "  Senha atualizada no laboratório."
            except ValueError:
                self.pending = [kind]
                self.creating = True
                raise
        self.pending = None
        if a and a[0] in ("erase", "reboot") and not getattr(self, "creating", False):
            if line.lower() != "y":
                return "Cancelled"
            if a[0] == "erase":
                s["saved"] = config()
            else:
                restart(s, s["saved"])
                self.closed = True
            return ""
        raise ValueError("Resposta sem operação interativa ativa")

    def input_prompt(self):
        if not isinstance(self.pending, dict):
            return "Password: " if self.creating else "Input: "
        return {
            "name": "User Name(length<6,15>): ",
            "password": "User Password(length<12,128>): ",
            "confirm": "Confirm Password(length<12,128>): ",
            "profile": "User profile name(<=15 chars)[root]: ",
            "level": "User's Level:\n  1. Common User  2. Operator  3. Administrator: ",
            "reenter": "Permitted Reenter Number(0--4): ",
            "info": "User's Appended Info(<=30 chars): ",
            "repeat": "Repeat this operation? (y/n)[n]: ",
        }[self.pending["step"]]

    def create_user(self, s, line):
        wizard = self.pending
        data, step = wizard["data"], wizard["step"]
        if step == "name":
            check(len(name(line)) in range(6, 16))
            check(
                line not in s["run"]["users"] and line != "root", "Usuário já existente"
            )
            data["name"] = line
            wizard["step"] = "password"
        elif step == "password":
            auth.policy(line)
            data["hash"] = auth.encode(line)
            wizard["step"] = "confirm"
        elif step == "confirm":
            if not auth.verify(line, data["hash"]):
                data.pop("hash")
                wizard["step"] = "password"
                raise ValueError("Passwords differ; digite novamente a senha")
            wizard["step"] = "profile"
        elif step == "profile":
            check(
                (line or "root") == "root",
                "Somente o perfil root está implementado nesta bancada",
            )
            data["profile"] = "root"
            wizard["step"] = "level"
        elif step == "level":
            level = int(num(line, 1, 3))
            if self.username not in (None, "root"):
                check(
                    level < auth.attributes(s, self.username)["level"],
                    "Só é possível criar usuário de nível inferior",
                )
            data["level"] = level
            wizard["step"] = "reenter"
        elif step == "reenter":
            data["reenter"] = int(num(line, 0, 4))
            wizard["step"] = "info"
        elif step == "info":
            check(
                len(line) <= 30 and (not line or line.isprintable()),
                "Use até 30 caracteres imprimíveis",
            )
            if data["name"] in s["run"]["users"]:
                wizard.update(step="name", data={})
                self.creating = False
                raise ValueError("Usuário criado por outra sessão; escolha outro nome")
            account = {k: v for k, v in data.items() if k != "name"}
            account.update(info=line, must_change=True)
            add(s["run"]["users"], data["name"], account)
            wizard["step"] = "repeat"
            wizard["data"] = {}
            self.creating = False
            return "  Adding user successfully\n" + self.input_prompt()
        elif step == "repeat":
            check(line.lower() in {"", "n", "y"}, "Responda y ou n")
            if line.lower() == "y":
                wizard.update(step="name", data={})
            else:
                self.pending = None
                self.creating = False
                return ""
        self.creating = wizard["step"] in {"password", "confirm"}
        return self.input_prompt()

    def change(self, s, c, a):
        h = a[0]
        if h == "sysname":
            c["name"] = name(a[1])
        elif h == "time":
            dt = datetime.strptime(
                " ".join(sorted(a[1:], key=lambda x: ":" in x)), "%Y-%m-%d %H:%M:%S"
            )
            check(2000 <= dt.year <= 2099)
            s["offset"] = dt.timestamp() - time.time()
        elif h == "terminal":
            check(a[3] != "root", "O usuário root não pode ser removido")
            if self.username not in (None, "root"):
                check(
                    auth.attributes(s, a[3])["level"]
                    < auth.attributes(s, self.username)["level"],
                    "Só é possível remover usuário de nível inferior",
                )
            del c["users"][a[3]]
        elif h == "board":
            ids = [
                i
                for i in s["slots"]
                if int(i) < 8 and i not in c["boards"] and a[2] in ("0", "0/" + i)
            ]
            check(ids, "No board to confirm")
            c["boards"].update(dict.fromkeys(ids, True))
        elif h == "interface":
            f = a[2]
            if a[1] in ("gpon", "mpu"):
                check(
                    re.fullmatch("0/[1-7]" if a[1] == "gpon" else "0/[89]", f)
                    and ready(s, f[2]),
                    "Board absent or not confirmed",
                )
                self.mode, self.ctx = a[1], f
            else:
                if a[1] == "vlanif":
                    check(f in c["vlan"], "VLAN does not exist")
                self.mode, self.ctx = "ip", " ".join(a[1:])
        elif self.mode == "ip":
            if self.ctx.startswith("vlanif"):
                check(self.ctx.split()[1] in c["vlan"])
            if h == "undo":
                del c["ip"][self.ctx]
            else:
                ip = ipaddress.IPv4Interface(a[2] + "/" + a[3])
                check(
                    all(
                        ip.ip != ipaddress.IPv4Interface(v.replace(" ", "/")).ip
                        for k, v in c["ip"].items()
                        if k != self.ctx
                    ),
                    "Duplicate IP",
                )
                c["ip"][self.ctx] = " ".join(a[2:])
        elif self.mode == "mpu":
            c["eth"][port(self.ctx + "/" + a[1], True)] = a[2]
        elif h == "xpon":
            targets = [
                f"0/{i}/{p}" for i in c["boards"] if ready(s, i) for p in range(16)
            ]
            check(
                targets,
                "Confirme uma placa GPON presente antes de usar o comando global",
            )
            target = c["auto" if a[1] == "port" else "fec"]
            for p in targets:
                if a[-1] == "enable":
                    target[p] = True
                else:
                    target.pop(p, None)
        elif h == "sysman":
            if a[1] == "service":
                c["services"][a[2]] = a[3] == "enable"
            else:
                c["sources"][a[3]] = a[4]
            return "  Configuração simulada. Nenhum serviço de rede real foi aberto ou fechado."
        elif self.mode == "gpon":
            return self.gpon(s, c, a)
        elif self.mode in ("srv", "line"):
            return self.edit(c, a)
        elif h in ("ont-lineprofile", "ont-srvprofile", "dba-profile"):
            return self.open_profile(c, a)
        elif h == "service-port":
            j = 1 if a[1] == "vlan" else 2
            i = free(c["sp"], 65536) if j == 1 else num(a[1], 0, 65535)
            key = port(a[j + 3]) + " " + num(a[j + 5], 0, 127)
            user = vid(a[j + 10])
            check(
                not any(
                    b["key"] == key and b["user"] == user for b in c["sp"].values()
                ),
                "Duplicate service",
            )
            add(
                c["sp"],
                i,
                dict(
                    key=key,
                    vlan=vid(a[j + 1]),
                    gem=num(a[j + 7], 0, 31),
                    user=user,
                    tag="".join(" " + x for x in a[j + 11 :]),
                ),
            )
        else:
            undo = h == "undo"
            if undo:
                a = a[1:]
            match a:
                case ["mac-address", "static", "service-port", i, mac]:
                    mac = mac.lower()
                    check(
                        re.fullmatch("[a-f0-9]{4}(-[a-f0-9]{4}){2}", mac)
                        and int(mac[1], 16) % 2 == 0
                        and mac != "0000-0000-0000"
                    )
                    if undo:
                        check(c["mac"][mac] == i)
                        del c["mac"][mac]
                    else:
                        add(c["mac"], mac, i)
                case ["service-port", i]:
                    del c["sp"][i]
                case ["vlan", v, t]:
                    add(c["vlan"], vid(v), dict(type=t, ports=[]))
                case ["vlan", v]:
                    if not undo:
                        add(c["vlan"], vid(v), {"type": "smart", "ports": []})
                        return
                    check(
                        not c["vlan"][v]["ports"] and "vlanif " + v not in c["ip"],
                        "VLAN in use",
                    )
                    del c["vlan"][v]
                case ["port", "vlan", v, f, n]:
                    p = port(f + "/" + n, True)
                    items = c["vlan"][v]["ports"]
                    if undo:
                        items.remove(p)
                    else:
                        check(p not in items, "Already exists")
                        items.append(p)
                case ["ip", "route-static", net, mask, gw]:
                    ipaddress.IPv4Network(net + "/" + mask)
                    ipaddress.IPv4Address(gw)
                    r = " ".join(a[2:])
                    if undo:
                        del c["route"][r]
                    else:
                        add(c["route"], r, True)
                case ["link-aggregation", "add-member", master, f, n]:
                    member = port(f + "/" + num(n, 0, 3), True)
                    check(ready(s, member.split("/")[1]), "Uplink offline")
                    group = c["lag"][master]
                    if undo:
                        check(
                            member != master,
                            "Remova o grupo para remover a porta mestre",
                        )
                        group["members"].remove(member)
                    else:
                        check(
                            not any(member in g["members"] for g in c["lag"].values()),
                            "Porta já agregada",
                        )
                        group["members"].append(member)
                case ["link-aggregation", f, r, *tail]:
                    bounds = r.split("-")
                    check(1 <= len(bounds) <= 2)
                    first, last = int(num(bounds[0], 0, 3)), int(num(bounds[-1], 0, 3))
                    check(first <= last)
                    master = port(f + "/" + str(first), True)
                    members = [
                        port(f + "/" + str(i), True) for i in range(first, last + 1)
                    ]
                    check(ready(s, master.split("/")[1]), "Uplink offline")
                    if undo:
                        if len(bounds) == 2:
                            check(c["lag"][master]["members"] == members)
                        del c["lag"][master]
                    else:
                        check(
                            not any(
                                p in g["members"]
                                for p in members
                                for g in c["lag"].values()
                            ),
                            "Porta já agregada",
                        )
                        add(
                            c["lag"], master, {"members": members, "direction": tail[0]}
                        )
                case _:
                    raise ValueError("Not implemented")

    def open_profile(self, c, a):
        k = {"dba-profile": "dba", "ont-lineprofile": "line", "ont-srvprofile": "srv"}[
            a[0]
        ]
        profiles = c[k]
        if a[1] == "delete" or a[2] == "delete":
            del profiles[a[-1]]
            return
        labels = a[2:]
        explicit = labels[0] == "profile-id"
        nm = (
            name(labels[labels.index("profile-name") + 1])
            if "profile-name" in labels
            else None
        )
        exists = next((i for i, d in profiles.items() if d["name"] == nm), None)
        i = num(labels[1], 0, 1023) if explicit else exists or free(profiles, 1024, 1)
        check(exists in (None, i), "Profile name in use")
        nm = nm or profiles.get(i, {}).get("name", k + "_" + i)
        check(all(j == i or d["name"] != nm for j, d in profiles.items()))
        if k == "dba":
            spec = labels[
                next(
                    j
                    for j, x in enumerate(labels)
                    if x in ("type1", "type2", "type3", "type4", "type5") and j % 2 == 0
                ) :
            ]
            rates = [int(num(x, 64, 10000000)) for x in spec[2::2]]
            check(sum(rates[:-1]) <= rates[-1])
            add(profiles, i, dict(name=nm, spec=" ".join(spec)))
            return "  Profile-ID : " + i
        self.mode, self.ctx = k, i
        self.original = deepcopy(profiles.get(i))
        self.draft = (
            deepcopy(self.original)
            if self.original
            else (dict(t={}, gem={}, map={}) if k == "line" else dict(trans={}))
        )
        self.draft["name"] = nm

    def edit(self, c, a):
        d = deepcopy(self.draft)
        match a:
            case ["commit"]:
                check(
                    c[self.mode].get(self.ctx) == self.original,
                    "Profile changed, reopen it",
                )
                check(
                    all(
                        i == self.ctx or x["name"] != d["name"]
                        for i, x in c[self.mode].items()
                    )
                )
                c[self.mode][self.ctx] = d
                validate(c)
                self.original = deepcopy(d)
            case ["tcont", t, kind, b]:
                if kind == "dba-profile-name":
                    b = next((i for i, x in c["dba"].items() if x["name"] == b), None)
                check(b in c["dba"], "DBA profile missing")
                d["t"][num(t, 1, 7)] = b
            case ["gem", "add", g, _, _, t]:
                check(t in d["t"], "T-CONT missing")
                add(d["gem"], num(g, 0, 31), t)
            case ["gem", "mapping", g, m, _, v]:
                check(g in d["gem"], "GEM missing")
                add(d["map"], g + " " + num(m, 0, 7), vid(v))
            case ["undo", "gem", "mapping", g, m]:
                del d["map"][g + " " + m]
            case ["undo", "gem", "add", g]:
                check(not any(j.startswith(g + " ") for j in d["map"]))
                del d["gem"][g]
            case ["undo", "tcont", t]:
                check(t not in d["gem"].values())
                del d["t"][t]
            case ["ont-port", "eth", n]:
                d["eth"] = n if n == "adaptive" else num(n, 1, 24)
                check(n == "adaptive" or all(int(u) <= int(n) for u in d["trans"]))
            case ["port", "vlan", "eth", u, _, v, _, a]:
                d["trans"][
                    num(u, 1, 24 if d["eth"] == "adaptive" else int(d["eth"]))
                ] = [vid(v), vid(a)]
            case _:
                raise ValueError("Not implemented")
        self.draft = d

    def gpon(self, s, c, a):
        check(ready(s, self.ctx[2]), "Board offline")
        if a[0] == "port":
            if a[1] == "flex-mode":
                num(a[2], 0, 15)
                raise ValueError(
                    "H901GPSF é GPON: combo-pon exige uma placa XGS/GPON compatível, ausente nesta bancada X7"
                )
            p = port(self.ctx + "/" + a[1])
            target = c["fec" if a[2] == "fec" else "auto"]
            if a[-1] == "enable":
                target[p] = True
            else:
                target.pop(p, None)
            return
        if a[1] == "add":
            p = port(self.ctx + "/" + a[2])
            j = a.index("sn-auth")
            i = (
                free({k.split()[1] for k in c["ont"] if k.startswith(p + " ")}, 128)
                if j == 3
                else num(a[j - 1], 0, 127)
            )
            sn = serial(a[j + 1])
            check(
                not any(o["sn"] == sn for o in c["ont"].values()),
                "SN already registered",
            )
            add(
                c["ont"],
                p + " " + i,
                dict(
                    port=p,
                    sn=sn,
                    line=a[j + 4],
                    srv=a[j + 6],
                    desc=a[j + 8] if len(a) > j + 7 else "",
                ),
            )
            return "  ONTID : " + i
        j = 3 if a[1] == "port" else 2
        key = port(self.ctx + "/" + a[j]) + " " + num(a[j + 1], 0, 127)
        o = c["ont"][key]
        if a[1] == "delete":
            del c["ont"][key]
            c["native"] = {
                k: v for k, v in c["native"].items() if not k.startswith(key + " ")
            }
        elif a[1] == "modify":
            o[
                {
                    "desc": "desc",
                    "ont-lineprofile-id": "line",
                    "ont-srvprofile-id": "srv",
                }[a[4]]
            ] = a[5]
        elif a[1] == "ipconfig":
            idx = num(a[5], 0, 3)
            vid(a[8])
            num(a[10], 0, 7)
            if a[6] == "pppoe":
                name(a[13])
                check(a[15] == "lab", "Simulation only: use password lab")
            o.setdefault("wan", {})[idx] = " ".join(a[6:])
        elif a[1] == "internet-config":
            check(a[5] in o.get("wan", {}), "Configure WAN first")
            o["internet"] = a[5]
        elif a[2] == "route":
            check(re.fullmatch("[1-9][0-9]?(-[1-9][0-9]?)?", a[6]))
            bounds = list(map(int, a[6].split("-")))
            check(bounds[0] <= bounds[-1] <= 24)
            if a[7] == "enable":
                o["route"] = a[6]
            else:
                check(o.get("route") == a[6])
                del o["route"]
        else:
            c["native"][key + " " + num(a[6], 1, 24)] = vid(a[8]) + (
                " priority " + num(a[10], 0, 7) if len(a) > 9 else ""
            )

    def show(self, s, c, a):
        h = a[0]
        if h == "version":
            return VERSION
        if h == "time":
            return time.strftime(
                "%Y-%m-%d %H:%M:%S", time.localtime(time.time() + s["offset"])
            )
        if h == "board":
            rows = []
            check(a[1] == "0" or a[1] in ["0/" + str(i) for i in range(12)])
            for i in map(str, range(12)):
                if a[1] not in ("0", "0/" + i):
                    continue
                st = ""
                if i in s["slots"]:
                    st = (
                        "Normal"
                        if ready(s, i)
                        else (
                            "Auto_find"
                            if int(i) < 8 and i not in c["boards"]
                            else "Offline"
                        )
                    )
                    if st == "Normal" and i in "89":
                        st = (
                            "Active_normal"
                            if i == "8" or "8" not in s["slots"]
                            else "Standby_normal"
                        )
                elif i in c["boards"]:
                    st = "Offline"
                rows.append((i, BOARDS[i] if st else "", st))
            return table("SlotID BoardName Status", rows)
        if h == "current-configuration" and self.mode in ("line", "srv"):
            return "\n".join(profile(self.mode, self.ctx, self.draft))
        if h in ("current-configuration", "saved-configuration"):
            return "\n".join(
                ["#", *render(c if h.startswith("current") else s["saved"]), "#"]
            )
        if h == "vlan":
            return table(
                "VLAN-ID Type Ports",
                [
                    (v, d["type"], ",".join(d["ports"]) or "-")
                    for v, d in (
                        c["vlan"].items()
                        if a[1] == "all"
                        else [(a[1], c["vlan"][a[1]])]
                    )
                ],
            )
        if h == "terminal":
            names = ["root", *c["users"]] if a[-1] == "all" else [a[-1]]
            rows = []
            for username in names:
                check(
                    username == "root" or username in c["users"], "Usuário inexistente"
                )
                value = auth.attributes(s, username)
                label = {1: "Common", 2: "Operator", 3: "Administrator"}[value["level"]]
                rows.append(
                    (
                        username,
                        label,
                        value["profile"],
                        value["reenter"],
                        value["info"] or "-",
                    )
                )
            return table("Name Level Profile Reenter Append", rows)
        if h == "ip":
            if a[1] == "routing-table":
                return table(
                    "Destination Mask NextHop", [k.split() for k in c["route"]]
                )
            return table("Interface Address", c["ip"].items())
        if h == "link-aggregation":
            return table(
                "Master Members Direction",
                [
                    (k, ",".join(g["members"]), g["direction"])
                    for k, g in c["lag"].items()
                ],
            )
        if h == "alarm":
            return (
                "\n".join(sorted(alarms(s)) if a[1] == "active" else s["events"])
                or "  No alarms"
            )
        if h == "mac-address":
            if len(a) > 1:
                check(a[-1] in c["sp"], "Service port missing")
            return table(
                "VLAN MAC Service-port",
                [
                    (c["sp"][i]["vlan"], mac, i)
                    for mac, i in c["mac"].items()
                    if len(a) == 1 or i == a[-1]
                ],
            )
        for k, title in PROFILES.items():
            if h == title.split()[0]:
                if a[-1] == "all":
                    return table(
                        "ID Profile-name", [(i, d["name"]) for i, d in c[k].items()]
                    )
                return "\n".join(profile(k, a[-1], c[k][a[-1]]))
        if h == "port":
            if self.mode == "mpu":
                ports = [
                    port(self.ctx + "/" + i, True)
                    for i in ("0123" if a[-1] == "all" else [a[-1]])
                ]
                return table(
                    "F/S/P State Auto-neg",
                    [
                        (
                            p,
                            "up" if p in s["links"] and ready(s, p[2]) else "down",
                            c["eth"].get(p, "-"),
                        )
                        for p in ports
                    ],
                )
            p = port(self.ctx + "/" + a[-1])
            return table(
                "F/S/P State Auto-find FEC Upstream(Mbit/s)",
                [
                    (
                        p,
                        "Normal" if ready(s, p[2]) else "Offline",
                        "enable" if p in c["auto"] else "disable",
                        "enable" if p in c["fec"] else "disable",
                        load(s, p),
                    )
                ],
            )
        if h == "ont":
            if a[1] == "autofind":
                p = None if a[-1] == "all" else port(self.ctx + "/" + a[-1])
                return table(
                    "F/S/P Ont-SN Model",
                    [
                        (u["port"], sn, u["model"])
                        for sn, u in s["onus"].items()
                        if u["port"] in c["auto"]
                        and p in (None, u["port"])
                        and status(s, u["port"], sn) == "online"
                        and not any(
                            o["sn"] == sn and o["port"] == u["port"]
                            for o in c["ont"].values()
                        )
                    ],
                )
            if a[2] == "by-sn":
                sn = serial(a[-1])
                rows = [(k, o) for k, o in c["ont"].items() if o["sn"] == sn]
            else:
                p = port(self.ctx + "/" + a[2])
                key = p + " " + a[3]
                rows = (
                    [(k, o) for k, o in c["ont"].items() if o["port"] == p]
                    if a[3] == "all"
                    else [(key, c["ont"][key])]
                )
            if a[1] == "optical-info":
                sn = rows[0][1]["sn"]
                check(status(s, p, sn) == "online", "ONT offline")
                u = s["onus"][sn]
                return table(
                    "Rx(dBm) Tx(dBm) Temp(C) Distance(m)",
                    [(u["rx"] - u["loss"], u["tx"], u["temp"], u["meters"])],
                )
            return table(
                "F/S/P-ID SN Run-state Match Line Srv Description",
                [
                    (
                        k,
                        o["sn"],
                        status(s, o["port"], o["sn"]),
                        "match" if match(s, o) else "mismatch",
                        o["line"],
                        o["srv"],
                        o["desc"],
                    )
                    for k, o in rows
                ],
            )
        if h == "service-port":
            rows = []
            for i, b in (
                c["sp"].items() if a[1] in ("all", "port") else [(a[1], c["sp"][a[1]])]
            ):
                o = c["ont"][b["key"]]
                if a[1] == "port" and o["port"] != port(a[2]):
                    continue
                st = status(s, o["port"], o["sn"])
                if st == "online":
                    if not match(s, o):
                        st = "mismatch"
                    elif not any(
                        p in s["links"] and ready(s, p[2])
                        for p in c["vlan"][b["vlan"]]["ports"]
                    ):
                        st = "no uplink"
                    else:
                        st = "up"
                mode = "bridge"
                native = {
                    value.split()[0]
                    for key, value in c["native"].items()
                    if key.startswith(b["key"] + " ")
                }
                translations = c["srv"][o["srv"]]["trans"]
                if (
                    native
                    and b["user"] not in native
                    and not any(
                        v == b["user"] and u in native for v, u in translations.values()
                    )
                ):
                    mode = "bridge/check-VLAN"
                if "route" in o:
                    wan = o.get("wan", {}).get(o.get("internet"), "").split()
                    mode = (
                        "router/" + wan[0]
                        if wan and wan[2] == b["user"]
                        else "router/no-WAN"
                    )
                rows.append((i, b["vlan"], b["key"], b["gem"], b["user"], mode, st))
            return table("INDEX VLAN F/S/P-ID GEM User-VLAN Mode State", rows)
        raise ValueError("Not implemented")
