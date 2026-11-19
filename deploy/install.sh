#!/usr/bin/env bash
# Muscle Memory installer and updater for Raspberry Pi OS (Debian-based).
#
#   sudo /opt/muscle-memory/deploy/install.sh [--port N] [--reset-credentials] [--no-firewall]
#
# Safe to re-run: re-running is also how you apply updates
# (cd /opt/muscle-memory && git pull && sudo deploy/install.sh).
# It never prints or logs your Tonal password.
set -euo pipefail

APP_DIR=/opt/muscle-memory
CONF_DIR=/etc/muscle-memory
DATA_DIR=/var/lib/muscle-memory
CRED_FILE=$CONF_DIR/credentials.env
WEB_ENV=$CONF_DIR/web.env
FW_ENV=$CONF_DIR/firewall.env
SERVICE_USER=muscle-memory
DEFAULT_PORT=8081
UNITS=(muscle-memory-sync.service muscle-memory-sync.timer muscle-memory-web.service)

PORT_ARG=""
RESET_CREDS=0
FIREWALL=1

usage() {
  cat <<'EOF'
Usage: sudo /opt/muscle-memory/deploy/install.sh [options]

Installs or updates Muscle Memory: system user, Python venv, credentials file,
systemd units (daily sync timer + web dashboard) and LAN-only firewall rules.

Options:
  --port N              Web dashboard port (default 8081, or the port saved last time)
  --reset-credentials   Ask for your Tonal email and password again
  --no-firewall         Don't touch ufw
  -h, --help            Show this help
EOF
}

step() { printf '\n==> %s\n' "$*"; }
info() { printf '    %s\n' "$*"; }
warn() { printf '    WARNING: %s\n' "$*" >&2; }
die() { printf '\nERROR: %s\n' "$*" >&2; exit 1; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    --port) [[ $# -ge 2 ]] || die "--port needs a number"; PORT_ARG=$2; shift 2 ;;
    --port=*) PORT_ARG=${1#--port=}; shift ;;
    --reset-credentials) RESET_CREDS=1; shift ;;
    --no-firewall) FIREWALL=0; shift ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; die "unknown option: $1" ;;
  esac
done

# ---------------------------------------------------------------------------
step "1/11 Checking the system"
[[ $EUID -eq 0 ]] || die "run this script with sudo"
[[ -r /etc/debian_version ]] || die "this script supports Debian-based systems (Raspberry Pi OS) only"
SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
[[ $SCRIPT_DIR == "$APP_DIR/deploy" ]] || die "clone the repo to $APP_DIR and run $APP_DIR/deploy/install.sh (running from $SCRIPT_DIR)"
CODE_OWNER=$(stat -c %U "$APP_DIR")
info "Code in $APP_DIR (owned by $CODE_OWNER)"

PREV_PORT=""
if [[ -f $WEB_ENV ]]; then
  PREV_PORT=$(sed -n 's/^TONEGET_PORT=\([0-9][0-9]*\)$/\1/p' "$WEB_ENV" | head -n 1)
fi
PORT=${PORT_ARG:-${PREV_PORT:-$DEFAULT_PORT}}
[[ $PORT =~ ^[0-9]+$ ]] && (( PORT >= 1 && PORT <= 65535 )) || die "port must be a number from 1 to 65535 (got '$PORT')"
FIRST_INSTALL=0
[[ -f $DATA_DIR/muscle-memory.db ]] || FIRST_INSTALL=1

# ---------------------------------------------------------------------------
step "2/11 Installing system packages"
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3-venv python3-pip sqlite3 ufw iproute2 >/dev/null
info "python3-venv, python3-pip, sqlite3, ufw, iproute2"

# ---------------------------------------------------------------------------
step "3/11 Service account"
if id -u "$SERVICE_USER" >/dev/null 2>&1; then
  info "user '$SERVICE_USER' already exists"
else
  useradd --system --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin "$SERVICE_USER"
  info "created system user '$SERVICE_USER'"
fi

# ---------------------------------------------------------------------------
step "4/11 Data directory"
install -d -o "$SERVICE_USER" -g "$SERVICE_USER" -m 0750 "$DATA_DIR"
info "$DATA_DIR (owner $SERVICE_USER, 0750)"

# ---------------------------------------------------------------------------
step "5/11 Python environment"
as_owner() {
  if [[ $CODE_OWNER != root ]]; then runuser -u "$CODE_OWNER" -- "$@"; else "$@"; fi
}
[[ -x $APP_DIR/.venv/bin/python ]] || as_owner python3 -m venv "$APP_DIR/.venv"
as_owner "$APP_DIR/.venv/bin/pip" install --quiet --disable-pip-version-check -r "$APP_DIR/requirements.txt"
info "venv at $APP_DIR/.venv is up to date"

# ---------------------------------------------------------------------------
step "6/11 Tonal credentials"
install -d -o root -g "$SERVICE_USER" -m 0750 "$CONF_DIR"
CREDS_CHANGED=0
if [[ -f $CRED_FILE && $RESET_CREDS -eq 0 ]]; then
  info "$CRED_FILE exists; leaving it alone (use --reset-credentials to change it)"
else
  info "Your Tonal login is stored only in $CRED_FILE (readable by root and '$SERVICE_USER')."
  # IFS= keeps leading/trailing spaces: the password is stored exactly as typed.
  IFS= read -r -p "    Tonal email: " TONAL_EMAIL_IN
  IFS= read -r -s -p "    Tonal password (not shown): " TONAL_PASSWORD_IN
  printf '\n'
  [[ -n "$TONAL_EMAIL_IN" ]] || die "email is required"
  [[ -n "$TONAL_PASSWORD_IN" ]] || die "password is required"
  # systemd EnvironmentFile: double-quoted values, escape backslash and double quote.
  email_esc=${TONAL_EMAIL_IN//\\/\\\\}
  email_esc=${email_esc//\"/\\\"}
  pw_esc=${TONAL_PASSWORD_IN//\\/\\\\}
  pw_esc=${pw_esc//\"/\\\"}
  umask_old=$(umask)
  umask 077
  tmp=$(mktemp "$CONF_DIR/.credentials.XXXXXX")
  printf 'TONAL_EMAIL="%s"\nTONAL_PASSWORD="%s"\n' "$email_esc" "$pw_esc" > "$tmp"
  umask "$umask_old"
  unset TONAL_PASSWORD_IN pw_esc
  chown root:"$SERVICE_USER" "$tmp"
  chmod 0640 "$tmp"
  mv -f "$tmp" "$CRED_FILE"
  CREDS_CHANGED=1
  info "saved $CRED_FILE (root:$SERVICE_USER, 0640)"
fi

# ---------------------------------------------------------------------------
step "6b/11 Web port"
listener=$(ss -ltnpH "sport = :$PORT" || true)
if [[ -n $listener ]]; then
  procs=$(grep -o 'users:(("[^"]*"' <<<"$listener" | cut -d'"' -f2 | sort -u | paste -sd, - || true)
  if [[ $PORT == "$PREV_PORT" ]] && systemctl is-active --quiet muscle-memory-web && grep -q gunicorn <<<"$listener"; then
    info "port $PORT is in use by muscle-memory-web itself; fine"
  else
    die "port $PORT is already in use by: ${procs:-another process}. Pick a free one with --port N (e.g. --port 8082)."
  fi
fi
printf 'TONEGET_PORT=%s\n' "$PORT" > "$WEB_ENV"
chown root:root "$WEB_ENV"
chmod 0644 "$WEB_ENV"
info "dashboard port $PORT (saved in $WEB_ENV)"

# ---------------------------------------------------------------------------
step "7/11 systemd units"
for u in "${UNITS[@]}"; do
  install -m 0644 "$APP_DIR/deploy/$u" "/etc/systemd/system/$u"
done
systemctl daemon-reload
info "installed ${UNITS[*]}"

# ---------------------------------------------------------------------------
step "8/11 Firewall (LAN only)"
lan_network() {  # "192.168.1.23/24" -> "192.168.1.0/24"
  python3 -c 'import ipaddress, sys; print(ipaddress.ip_interface(sys.argv[1]).network)' "$1"
}
normal_network() {  # "192.168.1.5/24" typed by hand -> "192.168.1.0/24"
  python3 -c 'import ipaddress, sys; print(ipaddress.ip_network(sys.argv[1], strict=False))' "$1"
}
valid_network() {
  python3 -c 'import ipaddress, sys; ipaddress.ip_network(sys.argv[1], strict=False)' "$1" 2>/dev/null
}
if [[ $FIREWALL -eq 0 ]]; then
  info "skipped (--no-firewall)"
else
  SUBNET=""
  EXTRA_SUBNETS=""
  if [[ -f $FW_ENV ]]; then
    SUBNET=$(sed -n 's/^MUSCLE_MEMORY_LAN=\(.*\)$/\1/p' "$FW_ENV" | head -n 1)
    EXTRA_SUBNETS=$(sed -n 's/^MUSCLE_MEMORY_EXTRA_SUBNETS=\(.*\)$/\1/p' "$FW_ENV" | head -n 1)
  fi
  if [[ -z $SUBNET ]]; then
    # The interface is the token after "dev" (works for "default via X dev eth0"
    # and "default dev wg0 scope link").
    iface=$(ip route show default | awk '{for (i = 1; i < NF; i++) if ($i == "dev") { print $(i + 1); exit }}' || true)
    [[ -n $iface ]] || die "no default network route found; connect the Pi to your network, or re-run with --no-firewall"
    cidr=$(ip -o -f inet addr show "$iface" 2>/dev/null | awk '{print $4; exit}' || true)
    [[ -n $cidr ]] || die "couldn't find an IPv4 address on $iface; re-run with --no-firewall and set up ufw yourself"
    SUBNET=$(lan_network "$cidr")
    read -r -p "    Allow Muscle Memory and SSH only from $SUBNET (your LAN on $iface)? [Y/n] " ans
    if [[ $ans =~ ^[Nn] ]]; then
      read -r -p "    Enter your LAN subnet (e.g. 192.168.1.0/24): " SUBNET
    fi
    valid_network "$SUBNET" || die "'$SUBNET' isn't a valid subnet"
    SUBNET=$(normal_network "$SUBNET")
    info "If your VPN gives remote devices their own addresses (e.g. WireGuard 10.6.0.0/24,"
    info "Tailscale 100.64.0.0/10), allow that VPN subnet too, or you can't reach the Pi over it."
    read -r -p "    Extra subnets to allow, space-separated (Enter for none): " extra_in
    EXTRA_SUBNETS=""
    for net in $extra_in; do
      valid_network "$net" || die "'$net' isn't a valid subnet"
      EXTRA_SUBNETS+="${EXTRA_SUBNETS:+ }$(normal_network "$net")"
    done
    printf 'MUSCLE_MEMORY_LAN=%s\nMUSCLE_MEMORY_EXTRA_SUBNETS=%s\n' "$SUBNET" "$EXTRA_SUBNETS" > "$FW_ENV"
    chmod 0644 "$FW_ENV"
  fi
  read -r -a extra_list <<<"$EXTRA_SUBNETS"
  ALLOWED=("$SUBNET" "${extra_list[@]}")
  info "allowed subnets: ${ALLOWED[*]} (saved in $FW_ENV)"

  if ufw status | grep -q '^Status: active'; then
    info "ufw is already active; only Muscle Memory's own rule is changed"
    for net in "${ALLOWED[@]}"; do
      if [[ -n $PREV_PORT && $PREV_PORT != "$PORT" ]]; then
        ufw delete allow from "$net" to any port "$PREV_PORT" proto tcp >/dev/null || true
      fi
      ufw allow from "$net" to any port "$PORT" proto tcp comment 'muscle-memory-web' >/dev/null
    done
    [[ -z $PREV_PORT || $PREV_PORT == "$PORT" ]] || info "removed old rule for port $PREV_PORT"
  else
    # Warn before cutting off the SSH session this script is running in.
    ssh_from=$(who -m 2>/dev/null | sed -n 's/.*(\([^)]*\)).*/\1/p' | head -n 1)
    if [[ -n $ssh_from ]] && ! python3 - "$ssh_from" "${ALLOWED[@]}" <<'PY'
import ipaddress, sys
try:
    ip = ipaddress.ip_address(sys.argv[1].split("%")[0])
except ValueError:
    sys.exit(0)  # a hostname, not an address: can't tell, don't warn
sys.exit(0 if any(ip in ipaddress.ip_network(n, strict=False) for n in sys.argv[2:]) else 1)
PY
    then
      warn "you're connected from $ssh_from, which isn't in ${ALLOWED[*]}."
      warn "This session stays up, but NEW SSH connections from there will be blocked."
      read -r -p "    Enable the firewall anyway? [y/N] " ans
      [[ $ans =~ ^[Yy] ]] || die "stopped before enabling ufw. Re-run with --no-firewall, or delete $FW_ENV and re-run to add that subnet."
    fi
    # Turning ufw on blocks everything not allowed, including other apps on this Pi.
    mapfile -t other_ports < <(ss -ltnH | awk '{print $4}' \
      | grep -Ev '^(127\.|\[::1\]|::1)' | sed 's/.*://' | grep -E '^[0-9]+$' \
      | grep -Evx "22|$PORT" | sort -un)
    allow_ports=()
    if [[ ${#other_ports[@]} -gt 0 ]]; then
      warn "ufw is off. Enabling it will block other apps listening on: ${other_ports[*]}"
      for p in "${other_ports[@]}"; do
        read -r -p "    Allow port $p from ${ALLOWED[*]}? [Y/n] " ans
        [[ $ans =~ ^[Nn] ]] || allow_ports+=("$p")
      done
    fi
    for net in "${ALLOWED[@]}"; do
      ufw allow from "$net" to any port 22 proto tcp comment 'ssh (lan)' >/dev/null
      ufw allow from "$net" to any port "$PORT" proto tcp comment 'muscle-memory-web' >/dev/null
      for p in "${allow_ports[@]}"; do
        ufw allow from "$net" to any port "$p" proto tcp >/dev/null
      done
    done
    ufw --force enable >/dev/null
    info "ufw enabled: SSH (22), Muscle Memory ($PORT)${allow_ports[*]:+ and ${allow_ports[*]}} allowed from ${ALLOWED[*]}"
  fi
fi

# ---------------------------------------------------------------------------
step "9/11 Starting services"
systemctl enable --now muscle-memory-sync.timer >/dev/null
systemctl enable muscle-memory-web >/dev/null
systemctl restart muscle-memory-web
sleep 2
if systemctl is-active --quiet muscle-memory-web; then
  info "muscle-memory-web is running"
else
  warn "muscle-memory-web didn't start; see: journalctl -u muscle-memory-web -n 50"
fi

# ---------------------------------------------------------------------------
step "10/11 First sync"
if [[ $FIRST_INSTALL -eq 1 || $CREDS_CHANGED -eq 1 ]]; then
  info "Running a sync now (the first one can take a few minutes)..."
  if systemctl start muscle-memory-sync; then
    info "sync succeeded"
  else
    warn "the sync failed. If your login was wrong, run: sudo deploy/install.sh --reset-credentials"
  fi
  journalctl -u muscle-memory-sync -n 30 --no-pager || true
else
  info "skipped (database already exists); the timer runs it daily"
fi

# ---------------------------------------------------------------------------
step "11/11 Done"
next_run=$(systemctl list-timers muscle-memory-sync.timer --no-pager --no-legend 2>/dev/null | head -n 1 || true)
tz=$(timedatectl show -p Timezone --value 2>/dev/null || echo unknown)
cat <<EOF

    Dashboard:   http://$(hostname).local:$PORT
    Next sync:   ${next_run:-see 'systemctl list-timers muscle-memory-sync.timer'}
    Timezone:    $tz  (workout days use this; change with: sudo timedatectl set-timezone <Area/City>)

    Logs:        journalctl -u muscle-memory-sync      (daily sync)
                 systemctl status muscle-memory-web     (dashboard)
    Sync now:    sudo systemctl start muscle-memory-sync
    Update:      cd $APP_DIR && git pull && sudo deploy/install.sh
EOF
