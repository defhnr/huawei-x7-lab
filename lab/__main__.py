import argparse
import asyncio
import errno
import getpass
import json
import os
import sqlite3
import sys
import warnings
from copy import deepcopy
from pathlib import Path

with warnings.catch_warnings():
    warnings.filterwarnings(
        "ignore", message="DSA is deprecated.*", module="asyncssh.crypto.misc"
    )
    import asyncssh

from . import state as storage
from . import auth
from .cli import CLI, options, render
from .state import check, factory, physical, restart, state, upgrade


class Server(asyncssh.SSHServer):
    def connection_made(self, conn):
        self.conn = conn

    def password_auth_supported(self):
        return True

    def validate_password(self, username, password):
        with state() as (s, _):
            accepted = auth.authenticate(s, username, password)
            if accepted:
                self.conn.set_extra_info(
                    lab_credential=deepcopy(auth.record(s, username)),
                    lab_generation=s["generation"],
                )
            return accepted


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


def console(input_fn=None, password_fn=None, output=None):
    """Prática local usando o mesmo estado e os mesmos comandos do SSH."""
    read_line = input_fn or input
    read_password = password_fn or getpass.getpass
    write = output or print
    write("SmartAX MA5800-X7 | Console local de estudo")
    write(
        "Primeiro acesso: usuário root, senha admin123. Use somente senhas fictícias."
    )
    for attempt in range(3):
        try:
            username = read_line("Login: ")
            password = read_password("Password: ")
        except (EOFError, KeyboardInterrupt):
            write("")
            return False
        with state() as (s, _):
            accepted = auth.authenticate(s, username, password)
            credential = deepcopy(auth.record(s, username))
            generation = s["generation"]
        password = None
        if accepted:
            break
        write("Login recusado.")
    else:
        return False
    with state() as (s, _):
        if s["generation"] != generation or auth.record(s, username) != credential:
            write("Credencial ou cenário alterado. Entre novamente.")
            return False
        cli = CLI(s["generation"], username)
        prompt = cli.begin(s)
    write(
        "Digite ? ou display ? e pressione Enter para ajuda. quit encerra no modo usuário."
    )
    while not cli.closed:
        with state() as (s, _):
            if cli.pending is None:
                prompt = cli.prompt(s["run"])
        try:
            reader = read_password if getattr(cli, "creating", False) else read_line
            line = reader(prompt)
        except EOFError:
            write("")
            break
        except KeyboardInterrupt:
            prompt = cli.cancel()
            write("\nEntrada cancelada.")
            continue
        if cli.pending is None and line.rstrip().endswith("?"):
            try:
                write("  " + "  ".join(options(cli.mode, line.rstrip()[:-1])))
            except ValueError as exc:
                write("  Failure: " + str(exc))
            continue
        out = execute(cli, line)
        if cli.pending is not None:
            if out.startswith("  Failure:"):
                write(out)
                prompt = cli.input_prompt()
            else:
                prompt = out
        elif out:
            write(out)
    return True


async def shell(proc):
    write = proc.stdout.write

    async def read(n):
        while True:
            try:
                return await proc.stdin.read(n)
            except asyncssh.TerminalSizeChanged:
                continue

    with state() as (s, _):
        username = proc.get_extra_info("username")
        if proc.get_extra_info("lab_generation") != s[
            "generation"
        ] or proc.get_extra_info("lab_credential") != auth.record(s, username):
            write("Credencial ou cenário alterado. Reconecte.\r\n")
            proc.exit(1)
            return
        cli = CLI(s["generation"], username)
        prompt = cli.begin(s)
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
                    pending = cli.cancel()
                    buf = ""
                    pos = 0
                    with state() as (s, _):
                        prompt = pending or cli.prompt(s["run"])
                    write(prompt)
                    continue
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
                    prompt = out + (
                        "\r\n" + cli.input_prompt()
                        if out.startswith("  Failure:")
                        else ""
                    )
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


async def listen(port=6001):
    with state():
        pass
    key = storage.DATA / "host_key"
    if not key.exists():
        asyncssh.generate_private_key("ssh-ed25519").write_private_key(key)
    return await asyncssh.create_server(
        Server,
        "127.0.0.1",
        port,
        server_host_keys=[str(key)],
        process_factory=shell,
        line_editor=False,
        allow_pty=True,
    )


async def serve(port=6001):
    async with await listen(port) as server:
        print(
            f"Simulador local | ssh -p {server.get_port()} root@127.0.0.1 | Ctrl+C para encerrar",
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
                restored = upgrade(json.loads(row[0]))
                generation = s["generation"] + 1
                s.clear()
                s.update(restored | {"generation": generation})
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
                lines = upgrade_export(lines)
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


def upgrade_export(lines):
    """Aceita o formato de agregação exportado pela versão 0.2."""
    result = []
    for line in lines:
        words = line.split()
        if (
            len(words) == 6
            and words[0] == "link-aggregation"
            and "-" in words[2]
            and words[3:] == ["ingress", "workmode", "lacp-static"]
        ):
            f, bounds = words[1], words[2].split("-")
            check(len(bounds) == 2)
            first, last = int(bounds[0]), int(bounds[1])
            check(0 <= first < last <= 3)
            result.append(f"link-aggregation {f} {first} ingress workmode lacp-static")
            result.extend(
                f"link-aggregation add-member {f}/{first} {f} {i}"
                for i in range(first + 1, last + 1)
            )
        else:
            result.append(line)
    return result


def port_number(value):
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            "a porta deve ser um número entre 1 e 65535"
        ) from exc
    if not 1 <= number <= 65535:
        raise argparse.ArgumentTypeError("a porta deve estar entre 1 e 65535")
    return number


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Laboratório educacional local da Huawei MA5800-X7; não é firmware oficial.",
        epilog=(
            "Sem comando: inicia SSH local. console: prática direta, sem servidor SSH. "
            "Bancada: show, slot, link, connect, disconnect, set. "
            "Aulas: checkpoint, list, restore, export, import, reboot. "
            "factory --confirm apaga o cenário ativo; consulte README.md."
        ),
    )
    parser.add_argument(
        "--port",
        type=port_number,
        default=6001,
        help="porta do SSH local (padrão: 6001)",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        help="pasta dos dados; padrão: data/ na pasta do projeto",
    )
    parser.add_argument(
        "command",
        nargs=argparse.REMAINDER,
        help="comando externo ou console; opções globais antes dele",
    )
    args = parser.parse_args(argv)
    if args.data_dir is not None:
        storage.DATA = args.data_dir.expanduser().resolve()
    try:
        if args.command == ["console"]:
            if not console():
                return 1
        elif args.command:
            control(args.command)
        else:
            asyncio.run(serve(args.port))
    except KeyboardInterrupt:
        return 0
    except sqlite3.IntegrityError:
        print("Erro: checkpoint já existente. Use outro nome.", file=sys.stderr)
        return 1
    except OSError as exc:
        if exc.errno == errno.EADDRINUSE or getattr(exc, "winerror", None) == 10048:
            print(
                f"Erro: porta {args.port} já está em uso. Feche apenas a outra sessão do laboratório "
                "ou inicie com: python -m lab --port 6002. Para praticar sem SSH: python -m lab console.",
                file=sys.stderr,
            )
        else:
            print(f"Erro: {exc}", file=sys.stderr)
        return 1
    except (ValueError, KeyError, IndexError, sqlite3.Error) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
