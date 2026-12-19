#!/usr/bin/env python3
"""Replace duplicate regular files under a directory with hard links."""

import argparse
import hashlib
import os
import stat
import sys


def parse_args():
    parser = argparse.ArgumentParser(
        description="Replace duplicate regular files with hard links."
    )
    parser.add_argument("directory", help="directory tree to deduplicate")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="report duplicate files without changing them",
    )
    return parser.parse_args()


def file_digest(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.digest()


def collect_candidates(root):
    groups = {}
    for current, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = [
            name
            for name in dirs
            if not os.path.islink(os.path.join(current, name))
        ]
        for name in files:
            path = os.path.join(current, name)
            try:
                info = os.lstat(path)
            except OSError:
                continue
            if not stat.S_ISREG(info.st_mode) or info.st_size == 0:
                continue
            key = (
                info.st_size,
                stat.S_IMODE(info.st_mode),
                info.st_uid,
                info.st_gid,
            )
            groups.setdefault(key, []).append(path)
    return groups


def replace_with_link(source, target):
    temp = "{}.dedup-{}".format(target, os.getpid())
    try:
        os.link(source, temp)
        os.replace(temp, target)
    except OSError:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise


def main():
    args = parse_args()
    root = os.path.abspath(args.directory)
    if not os.path.isdir(root):
        print("dedup: not a directory: {}".format(root), file=sys.stderr)
        return 1

    linked = 0
    saved = 0
    failed = 0

    for paths in collect_candidates(root).values():
        if len(paths) < 2:
            continue
        by_digest = {}
        for path in sorted(paths):
            try:
                size = os.path.getsize(path)
                digest = file_digest(path)
            except OSError as error:
                print(
                    "dedup: cannot read {}: {}".format(path, error),
                    file=sys.stderr,
                )
                failed += 1
                continue

            canonical = by_digest.get(digest)
            if canonical is None:
                by_digest[digest] = path
                continue
            try:
                if os.path.samefile(canonical, path):
                    continue
            except OSError:
                pass

            if args.dry_run:
                linked += 1
                saved += size
                continue

            try:
                replace_with_link(canonical, path)
            except OSError as error:
                print(
                    "dedup: cannot link {} -> {}: {}".format(
                        path, canonical, error
                    ),
                    file=sys.stderr,
                )
                failed += 1
                continue
            linked += 1
            saved += size

    action = "would link" if args.dry_run else "linked"
    print(
        "dedup: {} {} duplicate file(s), {:.2f} MiB saved under {}".format(
            action, linked, saved / (1024.0 * 1024.0), root
        )
    )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
