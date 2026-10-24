"""Model-free owned group guardian. This entry is invoked explicitly by the worker."""

import math
import os
import select
import signal
import subprocess
import sys
import time


def main():
    leader, controller, end_at, grace, poll, done_fd = (
        int(sys.argv[1]),
        int(sys.argv[2]),
        float(sys.argv[3]),
        float(sys.argv[4]),
        float(sys.argv[5]),
        int(sys.argv[6]),
    )
    if (
        leader <= 0
        or controller <= 1
        or os.getpgrp() != leader
        or not all(math.isfinite(x) and x > 0 for x in (end_at, grace, poll))
    ):
        raise SystemExit(2)
    # The guard survives group TERM long enough to send bounded KILL itself.
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    os.write(sys.stdout.fileno(), b"READY\n")
    while time.monotonic() < end_at:
        if (
            select.select([done_fd], [], [], min(poll, max(0, end_at - time.monotonic())))[0]
            and os.read(done_fd, 1) == b""
        ):
            break
        try:
            answer = subprocess.run(
                ("/bin/ps", "-o", "ppid=", "-p", str(leader)),
                capture_output=True,
                text=True,
                timeout=poll,
                check=False,
            )
            if answer.returncode or int(answer.stdout.strip()) != controller:
                break
        except (OSError, ValueError, subprocess.TimeoutExpired):
            break
    if os.getpgrp() != leader:
        raise SystemExit(2)
    os.killpg(leader, signal.SIGTERM)
    time.sleep(grace)
    if os.getpgrp() == leader:
        os.killpg(leader, signal.SIGKILL)


if __name__ == "__main__":
    main()
