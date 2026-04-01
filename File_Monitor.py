#!/usr/bin/env python3
"""Continuously mirror new or changed files from source folder A to destination folder B.

This script is designed to work with local or network-shared folders.
It performs periodic scans and copies files that are new or whose content likely changed
(based on file size and modification time).
"""

from __future__ import annotations

import argparse
import hashlib
import logging
import shutil
import time
from pathlib import Path
from typing import Dict, Tuple

Fingerprint = Tuple[int, float]


def configure_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def file_fingerprint(path: Path) -> Fingerprint:
    stat = path.stat()
    return stat.st_size, stat.st_mtime


def sha256(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def safe_copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    temp_dst = dst.with_suffix(dst.suffix + ".tmp")
    shutil.copy2(src, temp_dst)
    temp_dst.replace(dst)


def scan_files(base_dir: Path) -> Dict[Path, Fingerprint]:
    found: Dict[Path, Fingerprint] = {}
    for p in base_dir.rglob("*"):
        if p.is_file():
            rel = p.relative_to(base_dir)
            try:
                found[rel] = file_fingerprint(p)
            except OSError as exc:
                logging.warning("Skipping unreadable file %s: %s", p, exc)
    return found


def sync_once(
    src_dir: Path,
    dst_dir: Path,
    state: Dict[Path, Fingerprint],
    verify_hash: bool,
) -> Dict[Path, Fingerprint]:
    current = scan_files(src_dir)

    for rel_path, fp in current.items():
        src_file = src_dir / rel_path
        dst_file = dst_dir / rel_path

        should_copy = rel_path not in state or state[rel_path] != fp

        if should_copy and verify_hash and dst_file.exists():
            try:
                if sha256(src_file) == sha256(dst_file):
                    should_copy = False
            except OSError as exc:
                logging.warning("Hash check failed for %s: %s", rel_path, exc)

        if should_copy:
            try:
                safe_copy(src_file, dst_file)
                logging.info("Copied: %s -> %s", src_file, dst_file)
            except OSError as exc:
                logging.error("Failed to copy %s: %s", src_file, exc)

    removed = set(state) - set(current)
    if removed:
        logging.debug("%d files removed from source (not deleting from destination)", len(removed))

    return current


def run(src: Path, dst: Path, interval: float, verify_hash: bool) -> None:
    if not src.exists() or not src.is_dir():
        raise ValueError(f"Source path does not exist or is not a directory: {src}")

    dst.mkdir(parents=True, exist_ok=True)

    logging.info("Monitoring source: %s", src)
    logging.info("Copying to destination: %s", dst)
    logging.info("Scan interval: %.1f seconds", interval)

    state: Dict[Path, Fingerprint] = {}
    while True:
        try:
            state = sync_once(src, dst, state, verify_hash)
        except Exception as exc:  # keep monitor alive if unexpected scan errors occur
            logging.exception("Unexpected error during sync loop: %s", exc)
        time.sleep(interval)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Continuously copy new or changed files from folder A to folder B.",
    )
    parser.add_argument("source", type=Path, help="Folder A (network share or local path)")
    parser.add_argument("destination", type=Path, help="Folder B (target path)")
    parser.add_argument(
        "--interval",
        type=float,
        default=5.0,
        help="Seconds between scans (default: 5.0)",
    )
    parser.add_argument(
        "--verify-hash",
        action="store_true",
        help="Compute SHA256 before copy if destination file exists",
    )
    parser.add_argument("--verbose", action="store_true", help="Enable debug logs")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    configure_logging(args.verbose)
    run(args.source, args.destination, args.interval, args.verify_hash)


if __name__ == "__main__":
    main()
