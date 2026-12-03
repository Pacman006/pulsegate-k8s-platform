#!/usr/bin/env python3
"""Loopback Flask worker with an opt-in, bounded cgroup OOM fixture."""

from concurrent.futures import ThreadPoolExecutor
import logging
import mmap
import os
import signal
import time

from flask import Flask, jsonify, request
from werkzeug.serving import make_server

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("linuxguard-worker")
app = Flask(__name__)
LEAK_STORE = []
MIB = 1024 * 1024
START_TIME = time.monotonic()


@app.get("/health")
def health():
    return jsonify(
        status="healthy",
        pid=os.getpid(),
        uptime_seconds=round(time.monotonic() - START_TIME, 2),
        allocated_mb=sum(len(chunk) for chunk in LEAK_STORE) // MIB,
    )


@app.get("/work")
def work():
    logger.info("Processed standard background job")
    return jsonify(result="ok", message="Job completed")


def allocate_touched_pages(mb):
    pages = mmap.mmap(-1, mb * MIB, flags=mmap.MAP_PRIVATE)
    # readinto writes to the mapping from the kernel, faulting in every page.
    with open("/dev/zero", "rb", buffering=0) as zero, memoryview(pages) as buffer:
        offset = 0
        while offset < len(buffer):
            with buffer[offset:] as remaining:
                written = zero.readinto(remaining)
            if not written:
                raise OSError("Could not fill memory mapping")
            offset += written
    return pages


@app.post("/leak")
def leak():
    if os.environ.get("LINUXGUARD_ENABLE_LEAK") != "1":
        return jsonify(error="OOM simulation is disabled"), 403

    try:
        mb = int(request.args.get("mb", "150"))
    except ValueError:
        mb = 0
    if not 1 <= mb <= 150:
        return jsonify(error="mb must be an integer between 1 and 150"), 400
    allocated_mb = sum(len(chunk) for chunk in LEAK_STORE) // MIB
    # A full-size request still reaches the cap after smaller allocations.
    mb = min(mb, 150 - allocated_mb)
    if not mb:
        return jsonify(error="total allocation already reached 150 MiB"), 409

    logger.warning("Allocating %d MiB to exercise the cgroup memory limit", mb)
    # Concurrent writers keep applying pressure when MemoryHigh throttles individual tasks.
    chunks = [min(5, mb - offset) for offset in range(0, mb, 5)]
    with ThreadPoolExecutor(max_workers=len(chunks)) as pool:
        LEAK_STORE.extend(list(pool.map(allocate_touched_pages, chunks)))
    return jsonify(status="allocated", total_mb=allocated_mb + mb)


def main():
    port = int(os.environ.get("PORT", "8080"))
    stopping = False

    def handle_sigterm(signum, _frame):
        nonlocal stopping
        stopping = True
        logger.info("Received signal %s; shutting down gracefully", signum)

    signal.signal(signal.SIGTERM, handle_sigterm)
    with make_server("127.0.0.1", port, app) as server:
        server.timeout = 0.25
        logger.info("Listening on 127.0.0.1:%d (PID %d)", port, os.getpid())
        while not stopping:
            server.handle_request()


if __name__ == "__main__":
    main()
