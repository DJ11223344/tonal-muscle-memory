"""Static checks on the Pi deployment files (they can't run on Windows)."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEPLOY = ROOT / "deploy"
HARDENING = ["NoNewPrivileges=yes", "ProtectSystem=strict", "ReadWritePaths=/var/lib/muscle-memory",
             "ProtectHome=yes", "PrivateTmp=yes"]


def unit(name):
    return (DEPLOY / name).read_text(encoding="utf-8")


def test_sync_service():
    u = unit("muscle-memory-sync.service")
    for line in ["Type=oneshot", "User=muscle-memory", "Group=muscle-memory", "WorkingDirectory=/opt/muscle-memory",
                 "EnvironmentFile=/etc/muscle-memory/credentials.env",
                 "Environment=TONEGET_DB=/var/lib/muscle-memory/muscle-memory.db",
                 "ExecStart=/opt/muscle-memory/.venv/bin/python -m toneget.sync", *HARDENING]:
        assert line in u.splitlines(), line


def test_timer():
    u = unit("muscle-memory-sync.timer")
    for line in ["OnCalendar=*-*-* 05:00:00", "RandomizedDelaySec=30m", "Persistent=true",
                 "WantedBy=timers.target"]:
        assert line in u.splitlines(), line


def test_web_service_never_loads_credentials():
    u = unit("muscle-memory-web.service")
    assert "credentials.env" not in u
    assert "TONAL_" not in u
    for line in ["User=muscle-memory", "WorkingDirectory=/opt/muscle-memory", "EnvironmentFile=/etc/muscle-memory/web.env",
                 "Environment=TONEGET_DB=/var/lib/muscle-memory/muscle-memory.db", "Restart=on-failure",
                 "WantedBy=multi-user.target", *HARDENING]:
        assert line in u.splitlines(), line
    assert re.search(r'^ExecStart=/opt/muscle-memory/\.venv/bin/gunicorn -w 2 -b 0\.0\.0\.0:\$\{TONEGET_PORT\} '
                     r'"toneget\.web\.app:create_app\(\)"$', u, re.M)


def test_examples_are_placeholders():
    cred = (DEPLOY / "credentials.env.example").read_text(encoding="utf-8")
    assert "TONAL_EMAIL=you@example.com" in cred and "TONAL_PASSWORD=change-me" in cred
    assert (DEPLOY / "web.env.example").read_text(encoding="utf-8").strip().endswith("TONEGET_PORT=8081")


def test_install_script_basics():
    s = (DEPLOY / "install.sh").read_text(encoding="utf-8")
    assert s.startswith("#!/usr/bin/env bash\n")
    assert "\nset -euo pipefail\n" in s
    assert "\r" not in s
    for flag in ("--port", "--reset-credentials", "--no-firewall", "-h"):
        assert flag in s
    assert "set -x" not in s


def test_install_script_never_prints_password():
    s = (DEPLOY / "install.sh").read_text(encoding="utf-8")
    hits = [ln.strip() for ln in s.splitlines() if "PASSWORD" in ln and not ln.strip().startswith("#")]
    assert hits, "expected the credential prompt"
    for ln in hits:
        allowed = (ln.startswith("IFS= read -r -s -p") or ln.startswith("unset ")
                   or re.match(r'^[a-z_]+=\$\{[A-Z_]*PASSWORD[A-Z_]*//', ln)  # escaping into a local
                   or re.match(r"^\[\[ -n \"\$[A-Z_]*PASSWORD[A-Z_]*\" \]\]", ln)
                   or ("printf" in ln and '> "$tmp"' in ln))
        assert allowed, f"suspicious PASSWORD use: {ln}"
        assert not re.search(r"\becho\b", ln), ln


def test_install_firewall_supports_vpn_subnets():
    s = (DEPLOY / "install.sh").read_text(encoding="utf-8")
    assert "MUSCLE_MEMORY_EXTRA_SUBNETS" in s            # saved so re-runs don't prompt
    assert 'for net in "${ALLOWED[@]}"' in s        # every rule applied per allowed subnet
    assert "who -m" in s                            # warns if this SSH session would be cut off


def test_guide_mentions_vpn_subnet_and_sudo_backup():
    g = (ROOT / "docs" / "raspberry-pi-setup.md").read_text(encoding="utf-8")
    assert "VPN subnet" in g
    assert 'sudo sqlite3 /var/lib/muscle-memory/muscle-memory.db ".backup' in g
    assert "\nsqlite3 /var/lib/muscle-memory" not in g


def test_install_rough_edges():
    s = (DEPLOY / "install.sh").read_text(encoding="utf-8")
    # credentials are read verbatim (no whitespace trimming)
    assert 'IFS= read -r -p "    Tonal email: " TONAL_EMAIL_IN' in s
    assert "IFS= read -r -s -p" in s
    # the default-route interface is the token after "dev", and a missing route is a clear error
    assert '$i == "dev"' in s and "awk '{print $5; exit}'" not in s
    assert "no default network route" in s
    # confirming the detected subnet is the default; typed subnets are normalised
    assert "(your LAN on $iface)? [Y/n]" in s and "[[ $ans =~ ^[Nn] ]]" in s
    assert "normal_network" in s


def test_gitattributes_forces_lf():
    ga = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "*.sh text eol=lf" in ga and "deploy/* text eol=lf" in ga
