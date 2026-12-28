# CyberGhost VPN for Omarchy

<p align="center"><img src="preview.png" alt="CyberGhost VPN v2.0 for Omarchy — Live World Map, Throughput Sparkline, and 4-Pill Leak Integrity" width="760"></p>

**The Theme-Adaptive Tunnel Instrument** for the Omarchy bar. Native WireGuard through NetworkManager with an interactive GPU world map, 1 Hz throughput sparkline, 4-pill leak verifier, unprivileged split-tunneling, and zero third-party Python dependencies.

- **Zero external dependencies (100% Python stdlib)** — no third-party Python packages, no installer, no root helper.
- **No sudo or pkexec is required.** NetworkManager and Omarchy's standard desktop policy authorize your WireGuard tunnel cleanly.
- **Zero-poll persistent daemon** — event-driven `gdbus monitor` + direct `/sys/class/net/cyberghost` telemetry (1 Hz only while the panel is open and connected, 0 Hz when disconnected).
- **Theme-adaptive instrument** — `Shape.CurveRenderer` Natural Earth world map, geometric vector flags, `OddEvenFill` Ghost icon, and automatic light/dark adaptation across Catppuccin Latte, Gruvbox, and Tokyo Night.

## Screenshots

<p align="center">
  <img src="docs/screenshots/screenshot-connected.png" alt="CyberGhost VPN v2.0 connected in dark theme" width="380">
  <img src="docs/screenshots/screenshot-connected-light.png" alt="CyberGhost VPN v2.0 connected in Catppuccin Latte light theme" width="380">
</p>
<p align="center">
  <img src="docs/screenshots/screenshot-disconnected.png" alt="CyberGhost VPN v2.0 disconnected" width="380">
  <img src="docs/screenshots/screenshot-settings.png" alt="CyberGhost VPN v2.0 Routing and Settings sub-view" width="380">
</p>

## Install

```bash
omarchy plugin add https://github.com/27mfp/miguel.cyberghost.git --enable
```

Open the Ghost icon in the Omarchy bar and link your CyberGhost account. Device credentials are stored privately in `~/.cyberghost/native.ini` (mode `0600`); your account password is sent to CyberGhost once and never saved.

### Requirements

- Omarchy 4.5 or later, with NetworkManager (Omarchy's default).
- Python 3.10 or later. Nothing else to install.
- An active CyberGhost subscription.

## Bar icon

| Click | Action |
| --- | --- |
| Left | Open or close the panel |
| Right or middle | Connect or disconnect |

Hover the icon to see the state and, once known, the exit IP. The exit IP is left out while details are hidden.

## Features

- **Interactive World Map & Quick-Hop**: Click any hub on the vector map to connect, hover to preview city and measured TCP:1337 latency, or press `n` / `[↻]` to move to another server in the same country.
- **4-Pill Leak Integrity Bar**: Unprivileged audit verifying IPv4 tunnel route (`ip -j route get 1.1.1.1`), IPv6 trap (`::/0` + `link-local`), VPN DNS routing domain (`~.`) or routes to global default resolvers (`DNS global`), and observed exit country.
- **Unprivileged Split-Tunneling & DNS Presets**: Bypass local LAN (RFC1918, with mandatory priority-5255 rules keeping CyberGhost DNS `10.0.0.242`/`10.0.0.243` inside the tunnel), Tailscale (`100.64.0.0/10` → table 52), Docker (`172.17.0.0/16`), or custom IPv4 CIDRs while keeping IPv6 trapped. Choose CyberGhost, Quad9, or Cloudflare tunnel DNS.
- **Named Profiles & Drop Guard**: Switch between *Dev / Tailscale*, *Cafe Strict*, and *Fast Local* in one click. Optional Drop Guard overlay (`WlrLayer.Overlay`, non-focus-stealing) alerts immediately on unexpected drops or failed audits.
- **Keyboard & IPC**: `t` toggle · `/` country search · `n` hop IP · `c` copy IP · `h` mask details · `r` audit/recheck · `esc` close. IPC via `omarchy-shell miguel.cyberghost <toggle|connect|disconnect|hop|audit|palette|refresh>`.

## Network and files

The plugin contacts only these hosts:

- `v2-api.cyberghostvpn.com`: account linking and the server list.
- `*.cg-dialup.net:1337`: latency checks and WireGuard key exchange with the VPN servers.
- `ipwho.is`, then `api.ipify.org` if it does not answer: your exit IP, asked through the tunnel. Outside the tunnel they are contacted only after you agree.

If CyberGhost's own `cyberghostvpn` CLI is installed, the plugin may also ask it for servers, and it makes its own connections.

It writes `~/.cyberghost/native.ini` (device credentials) and `~/.cache/cyberghost/` (server list, last working server and locks). Options are kept in the bar entry of Omarchy's `shell.json`. NetworkManager holds the tunnel profile and its key in memory, or on disk when auto-connect on boot is on. Removing the plugin leaves `~/.cyberghost/` and `~/.cache/cyberghost/`, so delete them if you no longer need them. Disconnect before removing the plugin: the tunnel belongs to NetworkManager and would stay up.

There is no kill switch. See [SECURITY.md](SECURITY.md) for the limits.

## Update & Remove

```bash
omarchy plugin update miguel.cyberghost
omarchy plugin remove miguel.cyberghost
```

## Development

```bash
pytest -q
python3 scripts/check_manifest.py
python3 scripts/check_qml.py
```

See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for architecture notes, security reporting, and asset attributions (Natural Earth public-domain map geometry, geometric vector flags, and `backgrounds.supply/freebies` *Horizon* preview styling).
