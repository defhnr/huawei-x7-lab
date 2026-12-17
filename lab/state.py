import json
import re
import sqlite3
import time
from contextlib import closing, contextmanager
from copy import deepcopy
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"
BOARDS = {
    str(i): "H901GPSF" if i <= 7 else "H901MPLA" if i <= 9 else "H901PILA"
    for i in range(1, 12)
}
MODELS = {"HG8010H": 1, "HG8245H": 4, "EG8145V5": 4}


def config():
    return {
        k: {}
        for k in "boards vlan ip route lag auto fec services sources dba line srv ont sp native eth users mac".split()
    } | {"name": "huawei"}


def factory():
    return dict(
        run=config(),
        saved=config(),
        slots=list("12389") + ["10", "11"],
        onus={},
        links=[],
        events=[],
        offset=0,
        generation=0,
        access={"root": None, "bios": None},
    )


def check(ok, msg="Invalid parameter"):
    if not ok:
        raise ValueError(msg)


def num(v, lo, hi):
    check(re.fullmatch("[0-9]{1,10}", v) and lo <= int(v) <= hi, f"Expected {lo}..{hi}")
    return str(int(v))


def port(p, up=False):
    check(
        re.fullmatch(r"0/[89]/[0-3]" if up else r"0/[1-7]/(?:[0-9]|1[0-5])", p),
        "Uplink da X7: use 0/8/0..3 ou 0/9/0..3; 0/3 é GPON" if up else "Invalid F/S/P",
    )
    return p


def serial(v):
    v = v.upper()
    if re.fullmatch("[A-Z]{4}-?[0-9A-F]{8}", v):
        v = v[:4].encode().hex().upper() + v[-8:]
    check(re.fullmatch("[0-9A-F]{16}", v), "Invalid SN")
    return v


def ready(s, slot):
    return (
        slot in s["slots"]
        and any(x in s["slots"] for x in "89")
        and bool({"10", "11"} & set(s["slots"]))
        and (int(slot) > 7 or slot in s["run"]["boards"])
    )


def status(s, p, sn):
    u = s["onus"].get(sn)
    if not ready(s, p[2]):
        return "Board offline"
    if not u or u["port"] != p:
        return "LOS"
    if not u["power"]:
        return "Dying Gasp"
    if u["cut"] or u["rx"] - u["loss"] < -28:
        return "LOS"
    return "online"


def match(s, o):
    u = s["onus"].get(o["sn"])
    n = s["run"]["srv"][o["srv"]].get("eth")
    return not n or n == "adaptive" or not u or int(n) == MODELS[u["model"]]


def load(s, p):
    return sum(
        u["mbps"]
        for sn, u in s["onus"].items()
        if status(s, p, sn) == "online"
        and any(o["sn"] == sn and o["port"] == p for o in s["run"]["ont"].values())
    )


def alarms(s):
    a = set()
    for i in set(s["run"]["boards"]) | {"8", "9", "10", "11"}:
        if not ready(s, i):
            a.add("Board offline 0/" + i)
    for k, o in s["run"]["ont"].items():
        st = status(s, o["port"], o["sn"])
        if st != "online":
            a.add(st + " " + k)
        elif not match(s, o):
            a.add("Profile mismatch " + k)
    for p in {o["port"] for o in s["run"]["ont"].values()}:
        if load(s, p) >= 1244:
            a.add("Upstream saturation " + p)
    for p in {p for v in s["run"]["vlan"].values() for p in v["ports"]}:
        if p not in s["links"] or not ready(s, p[2]):
            a.add("Link down " + p)
    return a


def restart(s, c):
    s.update(run=deepcopy(c), generation=s["generation"] + 1)


def upgrade(s):
    """Migra cenários antigos sem apagar configuração ou checkpoints."""
    s.setdefault("access", {"root": None, "bios": None})
    for key in ("run", "saved"):
        c = s[key]
        for name in ("fec", "services", "sources"):
            c.setdefault(name, {})
        for f, value in list(c["lag"].items()):
            if isinstance(value, str):
                first, last = map(int, value.split("-"))
                del c["lag"][f]
                c["lag"][f + "/" + str(first)] = {
                    "members": [f + "/" + str(i) for i in range(first, last + 1)],
                    "direction": "ingress",
                }
    return s


@contextmanager
def state():
    DATA.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DATA / "lab.db")) as db, db:
        db.execute(
            "create table if not exists states(name text primary key, body text)"
        )
        db.execute("begin immediate")
        row = db.execute("select body from states where name=''").fetchone()
        s = upgrade(json.loads(row[0])) if row else factory()
        before = alarms(s)
        gen = s["generation"]
        yield s, db
        if gen == s["generation"]:
            after = alarms(s)
            for a in sorted(before ^ after):
                s["events"].append(
                    time.strftime(
                        "%Y-%m-%d %H:%M:%S", time.localtime(time.time() + s["offset"])
                    )
                    + (" CLEAR " if a in before else " RAISE ")
                    + a
                )
            s["events"] = s["events"][-300:]
        body = json.dumps(s, allow_nan=False)
        if not row or body != row[0]:
            db.execute("insert or replace into states values('',?)", (body,))


def physical(s, args):
    match args:
        case ["slot", i, v] | ["link", i, v]:
            if args[0] == "slot":
                check(i in BOARDS)
                items = s["slots"]
            else:
                port(i, True)
                items = s["links"]
            check(v in ("on", "off"))
            if v == "on" and i not in items:
                items.append(i)
            if v == "off" and i in items:
                items.remove(i)
        case ["connect", p, sn, model]:
            sn = serial(sn)
            check(
                model in MODELS and sn not in s["onus"],
                "Modelo desconhecido ou SN existente",
            )
            check(
                p[2:3] in s["slots"]
                and sum(u["port"] == p for u in s["onus"].values()) < 128
            )
            s["onus"][sn] = dict(
                port=port(p),
                model=model,
                power=True,
                cut=False,
                rx=-18.0,
                loss=0.0,
                tx=2.0,
                temp=36.0,
                meters=1500.0,
                mbps=0.0,
            )
        case ["disconnect", sn]:
            del s["onus"][serial(sn)]
        case ["set", sn, k, v]:
            u = s["onus"][serial(sn)]
            if k in ("power", "cut"):
                check(v in ("on", "off"))
                u[k] = v == "on"
            else:
                lo, hi = {
                    "rx": (-80, 5),
                    "loss": (0, 80),
                    "tx": (-20, 10),
                    "temp": (-40, 110),
                    "meters": (0, 60000),
                    "mbps": (0, 2500),
                }[k]
                check(lo <= float(v) <= hi)
                u[k] = float(v)
        case _:
            raise ValueError("Uso incorreto. Consulte README.md")
