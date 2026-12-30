import argparse
import os
import shlex
import subprocess


HOST = "repo@repo.msys2.org"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Connect to the MSYS2 repository server and forward the GPG agent.",
        allow_abbrev=False,
    )
    parser.add_argument("command", nargs="?", metavar="COMMAND", help="remote shell command as a single argument")
    command = parser.parse_args().command

    # https://wiki.gnupg.org/AgentForwarding
    local_socket = subprocess.check_output(["gpgconf", "--list-dirs", "agent-extra-socket"])
    remote_socket = subprocess.check_output(["ssh", HOST, "--", "gpgconf", "--list-dirs", "agent-socket"])
    remote_path = os.fsdecode(remote_socket.rstrip(b"\n"))
    local_path = os.fsdecode(local_socket.rstrip(b"\n"))

    ssh_args = ["ssh", "-tt", "-R", f"{remote_path}:{local_path}", HOST, "--"]
    if command is not None:
        ssh_args.append(shlex.join(["bash", "-lc", command]))
    os.execvp("ssh", ssh_args)
