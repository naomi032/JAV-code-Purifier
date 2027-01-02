#!/usr/bin/env python3
"""Start the app, optionally dropping root to PUID:PGID first."""

import os
import sys


def _id_from_env(name, default):
    raw = os.environ.get(name, str(default)).strip() or str(default)
    try:
        value = int(raw)
    except ValueError:
        print(f"error: {name} must be a non-negative integer, got {raw!r}", file=sys.stderr)
        raise SystemExit(2)
    if value < 0:
        print(f"error: {name} must be a non-negative integer, got {raw!r}", file=sys.stderr)
        raise SystemExit(2)
    return value


def _chown_tree(path, uid, gid):
    os.makedirs(path, exist_ok=True)
    for root, dirs, files in os.walk(path):
        os.chown(root, uid, gid)
        for name in dirs + files:
            os.chown(os.path.join(root, name), uid, gid)


def main():
    if os.geteuid() == 0:
        uid = _id_from_env("PUID", 1000)
        gid = _id_from_env("PGID", 1000)
        if uid != 0:
            config = os.environ.get("JAVPURIFIER_HOME", "/config")
            try:
                _chown_tree(config, uid, gid)
            except OSError as error:
                print(f"warning: could not chown {config} to {uid}:{gid}: {error}", file=sys.stderr)
            try:
                os.setgroups([])
            except OSError:
                pass
            os.setgid(gid)
            os.setuid(uid)
    args = sys.argv[1:]
    if not args:
        print("error: no command supplied", file=sys.stderr)
        raise SystemExit(2)
    os.execvp(args[0], args)


if __name__ == "__main__":
    main()
