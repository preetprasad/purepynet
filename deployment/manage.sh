#!/bin/sh
# Manage the installed systemd service; no PID files or process-name matching.
set -eu
case "${1:-}" in
  start|stop|restart|status) [ "$#" -eq 1 ] || exit 2; exec systemctl "$1" purepynet.service ;;
  logs) [ "$#" -eq 1 ] || exit 2; exec journalctl -u purepynet.service -n 100 --no-pager ;;
  rotate) [ "$#" -eq 1 ] || exit 2; exec logrotate /etc/logrotate.d/purepynet ;;
  *) echo 'Usage: manage.sh {start|stop|restart|status|logs|rotate}' >&2; exit 2 ;;
esac
