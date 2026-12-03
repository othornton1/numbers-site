"""python -m numbers_site : production-style runner (uvicorn, optional worker processes)."""
import logging
import sys

import uvicorn

from .config import load_settings


def main() -> None:
    s = load_settings()
    problems = s.problems()
    if problems:
        print("Configuration problems:\n - " + "\n - ".join(problems), file=sys.stderr)
        sys.exit(1)
    logging.basicConfig(level=s.log_level.upper(), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    print(f"numbers-site on http://{s.host}:{s.port} | data={s.data_source} auth={s.auth_mode} workers={s.workers} debug={s.debug}")
    if s.auth_mode == "debug":
        print("WARNING: debug auth: anyone who can reach this port can sign in as any template user.")
    uvicorn.run("numbers_site.main:create_app", factory=True, host=s.host, port=s.port, workers=s.workers, log_level=s.log_level.lower(),
                proxy_headers=True, forwarded_allow_ips=s.forwarded_allow_ips, server_header=False, access_log=s.debug)


if __name__ == "__main__":
    main()
