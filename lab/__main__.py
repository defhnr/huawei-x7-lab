import asyncio
import json
import os
import sqlite3
import sys
import warnings
from pathlib import Path

with warnings.catch_warnings():
    warnings.filterwarnings(
        "ignore", message="DSA is deprecated.*", module="asyncssh.crypto.misc"
    )
    import asyncssh

from . import state as storage
from .cli import CLI, options, render
from .state import check, factory, physical, restart, state


class Server(asyncssh.SSHServer):
    def password_auth_supported(self):
        return True

    def validate_password(self, username, password):
        return username == "lab" and password == "lab"


def execute(cli, line):
    try:
        with state() as (s, _):
            return cli.run(s, line)
    except (ValueError, KeyError, IndexError) as e:
        return "  Failure: " + (
            str(e)
            if isinstance(e, ValueError)
            else "Object does not exist or invalid parameter"
        )


async def shell(proc):
    write = proc.stdout.write

    async def read(n):
        while True:
            try:
                return await proc.stdin.read(n)
            except asyncssh.TerminalSizeChanged:
                continue

    with state() as (s, _):
        cli = CLI(s["generation"])
        prompt = cli.prompt(s["run"])
    if proc.command:
        write("Interactive shell only\r\n")
        proc.exit(1)
        return
    write("\r\n  SmartAX MA5800-X7 | Simulador local\r\n\r\n" + prompt)
    buf = ""
    pos = 0
    history = []
    index = 0
    escape = ""
    cr = False

    def redraw():
        visible = "" if getattr(cli, "creating", False) else buf
        write(
            "\r\x1b[2K"
            + prompt
            + visible
            + (f"\x1b[{len(visible) - pos}D" if len(visible) > pos else "")
        )

    try:
        while ch := await read(1):
            if cr and ch == "\n":
                cr = False
                continue
            cr = ch == "\r"
            hidden = getattr(cli, "creating", False)
            if escape:
                escape += ch
                if escape in ("\x1b[", "\x1bO", "\x1b[3"):
                    continue
                escape = ""
                if ch in "AB" and cli.pending is None:
                    index = max(0, min(len(history), index + (-1 if ch == "A" else 1)))
                    buf = history[index] if index < len(history) else ""
                    pos = len(buf)
                elif ch == "D":
                    pos = max(0, pos - 1)
                elif ch == "C":
                    pos = min(len(buf), pos + 1)
                elif ch == "H":
                    pos = 0
                elif ch == "F":
                    pos = len(buf)
                elif ch == "~":
                    buf = buf[:pos] + buf[pos + 1 :]
                redraw()
            elif ch == "\x1b":
                escape = ch
            elif ch == "\x04":
                break
            elif ch in "\r\n\x03":
                write("\r\n")
                if ch == "\x03":
                    cli.pending = None
                    cli.creating = False
                    buf = ""
                if (
                    cli.pending is None
                    and buf.strip()
                    and "password" not in buf.lower()
                ):
                    history = (history + [buf])[-100:]
                out = execute(cli, buf)
                index = len(history)
                buf = ""
                pos = 0
                if cli.pending is not None:
                    prompt = out
                    write(prompt)
                    continue
                if out:
                    height = max(3, (proc.term_size[1] or 24) - 2)
                    for n, line in enumerate(out.splitlines()):
                        if n and n % height == 0:
                            write("  ---- More ( Press Q to break ) ----")
                            key = await read(1)
                            if key == "\n" and cr:
                                key = await read(1)
                            write("\r\x1b[2K")
                            if not key or key.lower() == "q":
                                break
                        write(line + "\r\n")
                if cli.closed:
                    break
                with state() as (s, _):
                    prompt = cli.prompt(s["run"])
                write(prompt)
            elif ch in "\b\x7f":
                if pos:
                    buf = buf[: pos - 1] + buf[pos:]
                    pos -= 1
                    redraw()
            elif ch in "?\t" and cli.pending is None:
                try:
                    opts = options(cli.mode, buf[:pos])
                except ValueError:
                    opts = []
                keys = [x for x in opts if not x.startswith("<")]
                if ch == "\t" and keys and pos == len(buf):
                    prefix = os.path.commonprefix(keys)
                    if prefix:
                        buf = (
                            buf[: buf.rfind(" ") + 1]
                            + prefix
                            + (" " if len(keys) == 1 else "")
                        )
                        pos = len(buf)
                else:
                    write("\r\n  " + "  ".join(opts or ["Unknown command"]) + "\r\n")
                redraw()
            elif ch.isprintable() and len(buf) < 512:
                buf = buf[:pos] + ch + buf[pos:]
                pos += 1
                if not hidden:
                    if pos == len(buf):
                        write(ch)
                    else:
                        redraw()
    except (asyncssh.BreakReceived, asyncssh.SignalReceived):
        pass
    finally:
        proc.exit(0)


async def listen():
    with state():
        pass
    key = storage.DATA / "host_key"
    if not key.exists():
        asyncssh.generate_private_key("ssh-ed25519").write_private_key(key)
    return await asyncssh.create_server(
        Server,
        "127.0.0.1",
        6001,
        server_host_keys=[str(key)],
        process_factory=shell,
        line_editor=False,
        allow_pty=True,
    )


async def serve():
    async with await listen() as server:
        print(
            "Simulador local | ssh -p 6001 lab@127.0.0.1 | Ctrl+C para encerrar",
            flush=True,
        )
        await server.wait_closed()


def control(args):
    with state() as (s, db):
        match args:
            case ["show"]:
                print(
                    json.dumps({k: s[k] for k in ("slots", "links", "onus")}, indent=2)
                )
            case ["list"]:
                for row in db.execute(
                    "select name from states where name<>'' order by name"
                ):
                    print(row[0])
            case ["checkpoint", key] if key.strip():
                db.execute("insert into states values(?,?)", (key, json.dumps(s)))
            case ["restore", key] if key.strip():
                row = db.execute(
                    "select body from states where name=?", (key,)
                ).fetchone()
                check(row, "Checkpoint inexistente")
                s.update(json.loads(row[0]) | {"generation": s["generation"] + 1})
            case ["factory", "--confirm"]:
                s.update(factory() | {"generation": s["generation"] + 1})
            case ["reboot"]:
                restart(s, s["saved"])
            case ["export", path]:
                with Path(path).open("x", encoding="utf8") as f:
                    json.dump(render(s["run"]), f, ensure_ascii=False, indent=2)
            case ["import", path]:
                lines = json.loads(Path(path).read_text(encoding="utf8"))
                check(
                    isinstance(lines, list) and all(isinstance(x, str) for x in lines)
                )
                tmp = factory()
                tmp["slots"] = list(map(str, range(1, 12)))
                cli = CLI()
                cli.mode = "config"
                for line in lines:
                    check(
                        len(line) <= 512
                        and line.isprintable()
                        and not line.startswith("terminal")
                    )
                    cli.run(tmp, line)
                check(
                    render(tmp["run"]) == lines,
                    "Use uma exportação íntegra do laboratório",
                )
                tmp["run"]["users"] = s["run"]["users"]
                restart(s, tmp["run"])
            case _:
                physical(s, args)


if __name__ == "__main__":
    try:
        if len(sys.argv) > 1:
            control(sys.argv[1:])
        else:
            asyncio.run(serve())
    except KeyboardInterrupt:
        pass
    except sqlite3.IntegrityError:
        sys.exit("Checkpoint já existente. Use outro nome.")
    except (ValueError, KeyError, IndexError, OSError) as exc:
        sys.exit(f"Erro: {exc}")
