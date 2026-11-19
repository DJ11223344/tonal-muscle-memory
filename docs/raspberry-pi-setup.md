# Running Muscle Memory on a Raspberry Pi

This installs Muscle Memory on a Raspberry Pi as two systemd services: one
syncs your Tonal data every morning, the other serves the dashboard on your
home network at `http://<your-pi>.local:8081`.

**You need:** a Raspberry Pi already running Raspberry Pi OS (64-bit), on your
network, that you can SSH into with a `sudo` user. Throughout this guide,
`<your-pi>` is your Pi's hostname (or use its IP address).

Muscle Memory is reachable from your home network only (use your own VPN to
reach it from outside). Nothing is exposed to the internet.

## 1. Clone the repo to /opt/muscle-memory

On the Pi:

```bash
sudo apt install -y git
sudo install -d -o $USER /opt/muscle-memory
git clone https://github.com/DJ11223344/tonal-muscle-memory.git /opt/muscle-memory
```

> **Cloning a private fork?** Create a key on the Pi
> (`ssh-keygen -t ed25519 -C "muscle-memory-pi" -f ~/.ssh/id_ed25519 -N ""`),
> add `~/.ssh/id_ed25519.pub` to your repo under **Settings → Deploy keys**
> with **Allow write access unticked**, check it with `ssh -T git@github.com`,
> then clone with `git clone git@github.com:<you>/<your-repo>.git /opt/muscle-memory`.

## 2. Run the installer

```bash
sudo /opt/muscle-memory/deploy/install.sh
```

That's it. If port 8081 is taken on your Pi, add `--port 8082` (or any free port).

### What the script asks

- **Tonal email and password**, once. The password isn't shown as you type.
  The script saves both to `/etc/muscle-memory/credentials.env`, which only `root`
  and the `muscle-memory` service account can read. They are never stored in the
  repo, printed or logged, and the web dashboard never sees them.
- **Your LAN subnet for the firewall.** The script detects it (for example
  `192.168.1.0/24`) and asks you to confirm.
- **Any extra subnets to allow, such as your VPN subnet.** If your VPN gives
  remote devices their own addresses (a WireGuard server on your router often
  uses something like `10.6.0.0/24`; Tailscale uses `100.64.0.0/10`), enter it
  here, or you won't be able to reach the Pi over the VPN. Press Enter for
  none. Your answers are saved in `/etc/muscle-memory/firewall.env`; to change them
  later, delete that file and re-run the script. If the SSH session you're
  running the script from isn't in an allowed subnet, the script warns you
  before turning the firewall on.
- **Other apps' ports**, only if the firewall (`ufw`) wasn't on yet. Turning it
  on would block any other web apps on this Pi (for example one on port 8080),
  so the script lists the ports it finds listening and asks whether to keep
  each one open to your LAN. If `ufw` was already on, the script only adds
  its own rule and asks nothing.

### What the script does

| Step | What happens |
|---|---|
| 1 | Checks it's running as root, on Raspberry Pi OS, from `/opt/muscle-memory` |
| 2 | Installs `python3-venv`, `python3-pip`, `sqlite3`, `ufw` |
| 3 | Creates the `muscle-memory` system user (no login) |
| 4 | Creates `/var/lib/muscle-memory` for the database |
| 5 | Creates or updates the Python environment in `/opt/muscle-memory/.venv` |
| 6 | Saves your Tonal login (first run only) |
| 6b | Saves the dashboard port in `/etc/muscle-memory/web.env`, and stops if another program already uses it |
| 7 | Installs the systemd units (`muscle-memory-sync.service`, `muscle-memory-sync.timer`, `muscle-memory-web.service`) |
| 8 | Allows SSH and the dashboard from your LAN only |
| 9 | Starts the dashboard and the daily timer (05:00, plus up to 30 min random delay) |
| 10 | Runs the first sync and shows its log. It can take a few minutes. |
| 11 | Prints the dashboard URL, next sync time and useful commands |

Open the URL it prints, for example **http://&lt;your-pi&gt;.local:8081**, from
any device on your home network.

> **Time zone:** workouts are grouped by the Pi's local date. The summary
> shows the Pi's time zone; if it's wrong, run
> `sudo timedatectl set-timezone Europe/London` (your own `Area/City`).

## Day to day

**Sync now** (instead of waiting for 05:00):

```bash
sudo systemctl start muscle-memory-sync
```

**Check logs:**

```bash
journalctl -u muscle-memory-sync -n 50       # last sync runs
systemctl status muscle-memory-web            # is the dashboard up?
journalctl -u muscle-memory-web -n 50         # dashboard errors
systemctl list-timers muscle-memory-sync.timer  # when the next sync runs
```

The dashboard also shows a warning banner if the last successful sync is
more than 36 hours old.

**Change the port:**

```bash
sudo /opt/muscle-memory/deploy/install.sh --port 8090
```

The new port is remembered for later runs. The firewall rule moves with it.

**Change your Tonal password** (after changing it in the Tonal app):

```bash
sudo /opt/muscle-memory/deploy/install.sh --reset-credentials
```

**Update to the latest code:**

```bash
cd /opt/muscle-memory && git pull && sudo deploy/install.sh
```

Re-running the script doesn't ask anything again; it just updates and restarts.
Database changes are applied automatically.

**Edits and deletions in Tonal:** weekday syncs fetch only your newest
workouts. Every Sunday (and on the first run) the sync refetches the whole
list, so edits to older workouts and deleted workouts show up by the next
Sunday. To pick them up now:

```bash
sudo systemd-run --pipe --wait --uid=muscle-memory --working-directory=/opt/muscle-memory \
  -p EnvironmentFile=/etc/muscle-memory/credentials.env -E TONEGET_DB=/var/lib/muscle-memory/muscle-memory.db \
  /opt/muscle-memory/.venv/bin/python -m toneget.sync --full-refresh
```

Deleted workouts are kept in the database but left out of every chart and total.

**Data start:** nothing dated before the data start (16 Aug 2026 by default,
the day after calibration) appears anywhere, including "All time". Change or
clear it on the Markers page; the data itself is kept.

## Reaching it away from home

Muscle Memory listens only on your LAN, and the firewall only allows the
subnets you chose during install. Connect to your home network with your VPN,
then open `http://<your-pi>.local:8081`. If `.local` names don't resolve
over your VPN, use the Pi's IP address instead.

If that times out, your VPN probably gives clients addresses outside your LAN
(a separate VPN subnet). Add it: `sudo rm /etc/muscle-memory/firewall.env` and
re-run `sudo /opt/muscle-memory/deploy/install.sh`, then enter the VPN subnet when
asked.

## Backups

Backups aren't automated yet. SD cards do fail, and the **per-muscle score
history can't be re-downloaded from Tonal**: Tonal only reports today's
per-muscle scores, so Muscle Memory's daily snapshots are the only copy.
Workouts and overall/upper/lower/core history can be re-synced.

To copy the database safely while everything is running (it needs `sudo`,
because only the `muscle-memory` account can read its data folder):

```bash
sudo sqlite3 /var/lib/muscle-memory/muscle-memory.db ".backup /home/$USER/muscle-memory-backup.db"
sudo chown $USER: /home/$USER/muscle-memory-backup.db
```

## Acceptance checklist (first install)

- [ ] `install.sh` completes without errors
- [ ] `sudo apt install -y shellcheck && shellcheck /opt/muscle-memory/deploy/install.sh` reports nothing
- [ ] `systemd-analyze verify /etc/systemd/system/muscle-memory-*.service /etc/systemd/system/muscle-memory-*.timer` reports no errors
- [ ] The first sync succeeds in the journal (`journalctl -u muscle-memory-sync -n 30`)
- [ ] `http://<your-pi>.local:8081` loads from another device on the LAN
- [ ] Your other app on port 8080 is still reachable from the LAN
- [ ] Running `sudo /opt/muscle-memory/deploy/install.sh` again asks nothing and changes nothing
- [ ] `systemctl list-timers muscle-memory-sync.timer` shows the next run around 05:00
- [ ] `sudo -u muscle-memory cat /etc/muscle-memory/credentials.env` works, and `cat /etc/muscle-memory/credentials.env` as your own user is denied
- [ ] `systemctl show muscle-memory-web -p EnvironmentFiles` lists only `/etc/muscle-memory/web.env`
- [ ] `timedatectl` shows your time zone
- [ ] From a device on your VPN (away from home), SSH and the dashboard both connect
- [ ] The backup command above produces a file you can open: `sqlite3 ~/muscle-memory-backup.db "select count(*) from workouts"`
- [ ] Optional: set a test password containing `$ \ " '` and a space with `--reset-credentials`, confirm the sync logs in, then set your real one back
