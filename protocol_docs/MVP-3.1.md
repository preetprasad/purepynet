# MVP 3.1 — Deployment scripts (Tier 7.5)

Linux/systemd deployment. No wire changes or new Python dependencies.
Install the Python source under `/opt/purepynet`, copy `server.example.json`
to `/etc/purepynet/server.json`, and install `purepynet.service` under
`/etc/systemd/system`. Use root-owned, non-user-writable installation files.
Run `systemctl daemon-reload` before using `deployment/manage.sh start`.
The script supports start, stop, restart, status, logs and rotate; run with
appropriate OS permissions. It propagates the underlying command exit status.
The default logs go to journald (retention controlled by system policy).
For optional file logging, install `deployment/server.file-log.json` instead
of the example configuration and install `deployment/purepynet.logrotate`
as `/etc/logrotate.d/purepynet`. The systemd LogsDirectory directive creates
the writable directory for the dynamic service user. Logrotate uses copytruncate
so the existing Python file handler need not reopen its file; a small race can
lose records during copying/truncation. Prefer journald for loss-sensitive logs.
The rotate command requires logrotate and appropriate privileges. The standard
system logrotate timer can run the installed policy daily. No global journal
rotation or deletion is performed by the script. Actual systemd/logrotate
operation requires a Linux host and is not covered by mocked command tests.
