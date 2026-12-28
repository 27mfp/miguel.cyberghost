# Changelog

## 2.0.1 — 2026-12-28

- **VPN switching:** Keep the current tunnel while preparing the next destination. Cancel during preparation or, after an eligible failure, choose whether to disconnect and retry once. The retry is tied to the original NetworkManager activation. **There is no kill switch:** traffic may leave the VPN during an interrupted retry and after failure or cancellation. Thanks to @GeorgeRodgers for investigating #11 in #18. Implemented in #22.
- **Exit IP privacy:** Stop automatic off-tunnel lookups. Bind exit IP checks to the VPN interface and ask before checking outside the tunnel when that route cannot be enforced.
- **DNS checks:** Distinguish VPN link DNS from system-wide DNS and check whether global resolvers are routed through the tunnel. This checks routes, not every application's DNS behavior.
- **Account linking:** Fix a duplicate response field that could prevent the daemon from reporting successful registration. Thanks to @GeorgeRodgers for #21.
- **Saved preferences:** Write favourites, privacy, routing, DNS, profile and appearance choices to the bar entry. They were announced but never written, so a shell restart lost them. The default routing is now labelled Fast Local, which is what it does. An intentionally empty favourites list is kept. Thanks to @GeorgeRodgers for #20.
- **Opening the panel:** Open from the bar icon and `summon` even when Omarchy publishes the service after the widget (#9), without starting a second daemon. Thanks to @GeorgeRodgers for #10.
- **Server selection:** With neither a live server list nor an answer from the optional CLI, try the last server that worked, then up to three separate samples of the cached list, then guessed names (#12, #13, #17). Retry once with another server, if there is one, when the only automatic candidate fails key exchange. A server that refuses the account no longer stops the attempt: the others are tried first, and the account is blamed only when none of them accepts it. Thanks to @GeorgeRodgers for #19.
- **Connecting from the panel:** Server probes always timed out inside the daemon, because its worker processes waited for the standard input the daemon was reading. Connecting without a server list, IP rotation and retries reported "No reachable servers" (#12, #13, #17).
- **Switching with the VPN on:** Try CyberGhost's IPv4 addresses before IPv6, which the tunnel blocks, and drop API connections opened before the tunnel changed. Each cost several seconds and could fail the switch.
- **Reconnecting to the same server:** Keep the tunnel's key when changing options or country with the VPN on. A second key made CyberGhost drop the first, which cut the connection for up to 45 seconds.
- **VPN DNS with LAN bypass:** Route CyberGhost's DNS servers through the tunnel. The rules that kept them there pointed at an empty table, so their queries left by the local network and got no answer. The DNS check now verifies that route.
- **DNS presets:** Remove Mullvad, which closed its public DNS in November 2026. A saved choice falls back to CyberGhost DNS.
- **After a shell restart:** Show the country and server the tunnel really uses, not the selected country.
- **Revoked session:** When no server can be reached because CyberGhost revoked the session (error 2101), say so and offer to relink (#16, #25).
- **Speed:** Answer status and readiness checks in parallel and reuse a recent CLI inventory instead of starting the CLI again. Ask the account's server list first, and start the CLI only when that list has no answer or for torrent and streaming servers.
- **Destination and Wi-Fi:** Keep the country picker in step with favourites, IPC and the map, and read the Wi-Fi name from the active access point rather than the connection profile.
- **Bar icon:** Show the state in a tooltip, give press feedback, and keep a steady width while the throughput changes.
- **Panel polish:** Explain the header buttons, power switch and favourite chips in tooltips. Cancelling no longer moves the panel, destinations are inactive while the VPN is busy, and "Not protected" replaces "Ready". Transfer figures follow Omarchy's language, and controls have names for screen readers.
- **Panel:** Show the requested country while switching, clear previous audit indicators at activation, and improve keyboard navigation, privacy masking and compact layouts.

## 2.0.0 — 2026-12-07

- **100% Python stdlib & Zero Marketplace Capabilities**: Replaced `requests`/`urllib3` with a thread-safe keep-alive `http.client` pool and `PinnedHTTPSConnection` (`cyberghost/http_pool.py`), renamed `cyberghost/setup.py` to `cyberghost/onboarding.py`, removed all legacy scripts and `sudo`/`pkexec`/package-manager paths (`allowed-capabilities.json` is now `[]`).
- **Persistent Zero-Poll NDJSON Daemon (`cyberghost_daemon.py`)**: Long-lived read-only `gdbus monitor` for NetworkManager events + direct `/sys/class/net/cyberghost` telemetry (1 Hz while open & connected, 0.1 Hz closed & connected, 0 Hz disconnected) with triple orphan protection (`PR_SET_PDEATHSIG` + `stdin` EOF + graceful `shutdown`).
- **True Singleton Service & Stateless Bar Widget**: Updated `manifest.json` to `kinds: ["service", "bar-widget"]`, supporting 4 bar styles (`icon`, `pill`, `throughput`, `ping`) plus stacked vertical bars, lazy `DropGuardOverlay`, and fuzzy `CommandPalette`.
- **Theme-Adaptive Tunnel Instrument UI (`420px × ~510px`, zero scroll)**: GPU `Shape.CurveRenderer` Natural Earth world map (`WorldMapHero.qml`), 94 geometric vector flags (`FlagBadge.qml`), `OddEvenFill` transparent-bar-safe `GhostIcon.qml`, 1 Hz dual-channel `ThroughputSparkline.qml`, and 4-pill `LeakVerifierBar.qml`.
- **Routing & Reliability**: Preserved server load %, NoSpy flags, multi-city inventory, and TCP:1337 RTT ms; added hedged 2-way `/addKey`, Quick-Hop IP rotation, unprivileged NM split-tunneling (LAN with mandatory priority-5255 exception for `10.0.0.242/243`, Tailscale table 52, Docker, validated custom CIDRs), DNS presets, Named Profiles, opt-in persistent NM auto-connect, and untrusted Wi-Fi auto-connect.

## 1.8.2 — 2026-11-26

- Update the development tools and run the CI test matrix with the declared dependencies. Keep the Python 3.9 mypy target and use compatible pytest and Requests versions on Python 3.9.

## 1.8.1 — 2026-11-24

- `install.sh --fresh` now always reinstalls the checkout it runs from and never clones from GitHub. The removed path shallow-cloned a moving branch and then ran its legacy-helper cleanup, which the Omarchy marketplace security baseline flags as unpinned remote execution (`remote-git-execution-unpinned`). Run `git pull` before `--fresh` to reinstall a newer release. `--local` is still accepted as a no-op; `--github` now fails with guidance instead of being ignored.
- Add a `Marketplace` CI workflow that runs the marketplace's update validation and security baseline on every push, pull request and release tag; releases now depend on it. Any finding, or a capability missing from `.github/marketplace/allowed-capabilities.json`, fails the check.

## 1.8.0 — 2026-11-24

- Keep the primary action readable on keyboard focus and hover; move favorites beside the country picker and populated shortcuts below the main action.
- Add a working display-privacy preference to Settings, retain copy/privacy controls in Details, and label credential fields persistently.
- Simplify Account headings and wrap server-list guidance; offer explicit account relinking without logging out or forgetting saved credentials.
- Refresh the synthetic real-shell visual fixture and smoke test for the current dashboard navigation and bounded panel height.
- Split the 2,600-line backend into the `cyberghost/` package (constants, system, validation, transport, wireguard, credentials, vendor, server_data, server_selection, networkmanager, setup, cli). `cyberghost_runner.py` remains the stable CLI entry point and compatibility facade: it re-exports the historical surface and forwards attribute patches to the owning submodule, so QML and the existing suite keep their contract.
- Move pure status sampling, GeoIP parsing, connect-result normalization and the bar tooltip into `ServiceUtils.js`; cover them directly in Qt tests. `Service.qml` is ~120 lines smaller and no longer carries rate-sampling math.
- Enforce the `Countries.js` ↔ backend city-table relationship in `tests/test_contracts.py`, with `UK → GB` as the only documented alias. Keep the QML components at the plugin root: the Qt tests and visual fixture import the root as a module, so a `components/` move would be a breaking change without runtime benefit.
- Replace `fresh-install.sh` with a deprecated wrapper for the unified `install.sh` (`--fresh`, `--uninstall`, `--dry-run`, `-y`, `--purge-deps`). Both prompts fail closed on EOF; reset still stages and validates the replacement before teardown and preserves the vendor CLI config.
- Add `ruff` format/lint gates, `mypy` over the package and scripts, `shfmt -i 2 -ci` and ShellCheck for every shell script, pytest coverage reporting, and a tag-driven `release.yml` that verifies tag/manifest/changelog consistency, runs both suites, packages a zip and publishes `SHA256SUMS`.
- Add `SECURITY.md`, `CONTRIBUTING.md`, Dependabot for GitHub Actions and pip tooling, issue/PR templates, and `scripts/sync-preview.py` to keep `preview.png` identical to the documented connected screenshot. Rename the screenshot to kebab-case and move dated audits to `docs/audits/`.
- Resolve Omarchy palette colors explicitly through `Commons.Color`, avoiding the Qt 6.12 `Color` type collision and restoring setup error/status colors.
- Rename the password-field id so it no longer shadows the host control’s password property; retain masked input, focus navigation and password clearing.
- Type the loaded panel before injecting its host properties and use block-scoped declarations where Qt 6.12 diagnoses hoisting.
- Fix the real-shell panel anchor on Qt 6.12: cast the dynamically loaded item to `Ui.Panel` so late host-bar injection works, instead of opening the popup at the screen's top-left fallback.
- Match the Omarchy 4.5 bar icon sizing and global reduced-motion setting, make the VPN switch keyboard-focusable, and show legacy-tunnel notices as warnings.
- Rebuild the popup layout around a new `VpnDashboard.qml` and `ConnectionStage.qml`: one central verified-state display, one prominent connect/disconnect action, country selection, a compact public-IP utility row, and an on-demand details/account/settings menu. Selecting a country never connects by itself.
- Treat connecting/disconnecting/unknown/legacy/stale as distinct UI states; show progress on the primary action and a single recovery action for unverified status. Respect both global and plugin-specific reduced-motion preferences.
- Build the visual panel on first open using Omarchy 4.5 `KeyboardPanel.content`, retain service/IPC while closed and limit the panel height for shorter screens.
- Add plugin-owned English and Portuguese (Portugal) interface strings tied to the live Omarchy language setting; preserve raw backend errors when no safe translation exists.
- Preserve ordinary Tab navigation through controls and offer Ctrl+Tab/Ctrl+Shift+Tab to switch adjacent Omarchy popouts while the viewport has focus.
- Make the main action context-aware: connect when disconnected, switch to the newly selected country when an observed VPN tunnel is active, or disconnect when no switch is pending. Retain a separate disconnect button during pending switches.
- Compress the connection hero and move Account and Settings into an overflow menu, with a dedicated details view and Back/Escape navigation.
- Replace the overflow menu with two direct, keyboard-accessible Account and Settings icons in the panel header. Highlight the active subview, keep Details as the dedicated main-page action, and use one contextual heading with a back icon on subpages.
- Add locally persisted, validated country favorites (up to 8) and recent verified NetworkManager destinations (up to 5). Selecting a shortcut never starts a VPN connection; recent destinations are based on observed tunnel state.
- Guide initial setup one requirement at a time; surface only the current step and summarize completed checks. The details screen shows the last successful status observation rather than the panel-open time.
- Hide the public IP by default for fresh installations; existing saved visibility preferences continue to apply.
- Prepare the Omarchy 4.5 follow-up plan with explicit acceptance criteria for a shared service, lazy UI and native integration. This patch retains the current per-widget architecture.

## 1.7.1

- Preserve cancellation through server fallback and roll back interrupted connection publication.
- Bound DNS/TCP probes with killable workers; validate malformed caches, serialize cache writers, and remove failed-write temporary files.
- Serialize account linking with lifecycle operations, refuse relinking active or unverified tunnels, and save device credentials before optional metadata lookup.
- Make developer reset recognize legacy files before plugin teardown and preserve customized configurations and advisory locks.
- Add visible status recovery during setup, clearer next-location labeling, and traffic sampling feedback using Omarchy controls.
- Prioritize unknown status over operation errors and stale-tunnel warnings over progress; offer status checks for connection-state problems and dismissal for operation errors.
- Explain blocked account linking inline and keep linking successful when optional metadata cannot be saved after device credentials are stored.
- Correct native recovery and cached-QML update guidance; refresh screenshots with clearly labeled synthetic data.
- Add offline regressions and expand synthetic real-shell interaction coverage. Live routing, DHCP DNS and legacy migration remain separate integration checks.

## 1.7.0

- Run the tunnel as an in-memory NetworkManager WireGuard connection created by the desktop user, the same way Omarchy's network panel manages connections. NetworkManager's Polkit policy authorizes it. The root helper, optional passwordless Polkit rule, `pkexec` connect/disconnect, `wg-quick`, root lifecycle lock, and the `wireguard-tools`/`resolvconf` dependencies are gone.
- Generate WireGuard keys in pure Python (RFC 7748 X25519, verified against the RFC test vectors). The private key reaches NetworkManager on stdin through `nmcli connection edit`, never argv, and the profile is never saved to disk.
- Route IPv4 and IPv6 into the tunnel (link-local IPv6 lets NetworkManager install `::/0`). Set VPN DNS exclusively on the tunnel with the `~.` routing domain and a negative priority. Omarchy's `omarchy dns` global choice is respected.
- Detect a tunnel created by the pre-1.7 helper: show it as connected, disconnect it through that installed helper, and refuse to stack a new connection on it.
- Add `scripts/remove-legacy-helper.sh`, offered under Advanced settings in Omarchy's floating terminal. It removes the old helper, its Polkit rule, and pre-1.5 rules that let `python3` run the user-writable runner as root.
- Replace the unreachable handshake-age watchdog (it needs `CAP_NET_ADMIN`) with a receive-counter liveness check from `/sys/class/net`.
- Install `python-requests` through `omarchy pkg add` in Omarchy's floating terminal instead of a hidden `pkexec pacman --noconfirm`.
- Fix server selection without the vendor CLI. The old fallback guessed 12 fixed hostnames (racks 401/405/406/407), which reached only 60 of 94 countries. A DNS and certificate-verified scan of every country found the rest on racks 402–404 and 408–418, and five under a different city name (Ukraine `kiev`, Italy `milano`, Israel `jerusalem`, Kazakhstan `astana`, Morocco `rabat`). Connect now probes a pool of racks 401–420 in parallel (DNS plus TCP to port 1337, no credentials) and tries only reachable hosts, fastest first, usually in well under a second, so dead racks such as Paris `s405` no longer stall it. 93 of 94 countries are reachable; CyberGhost currently has no Bosnia servers.
- Use CyberGhost's own server list when available. The official CLI 1.5.0 (inspected, not run) lists servers through `v2-api.cyberghostvpn.com/v2/my/servers/filters/74` with the login session token, and caches that token because it stores the password. The plugin now keeps the session token from **Link account** (never the password) and asks the same endpoint for the country's servers, lowest load first. Names are validated like every other endpoint. When the token is missing, expired (checked locally), rejected or the response is unusable, connect silently falls back to probing. The vendor CLI's inventory still wins when installed. The Account section shows whether the live list is active. Verified live: the filter needs the account's IP-based coordinates (fetched per request, never stored), counts arrive as strings, `full` servers are skipped, and big countries return up to ~560 KB (Germany: 1,135 servers). The live list found servers the guesses could not: Bosnia (24 in Travnik), Romania's s492 rack, 30 in Ukraine. The session token lasts one day and the API rate-limits bursts (HTTP 429); both fall back to probing. Tests now cannot read the developer's real `~/.cyberghost` (suite-wide guard).
- Build each user's server list on their own machine from their own account; nothing is bundled or maintained by hand. While the login session is valid, a background sync (`cyberghost_runner.py sync-servers`) fetches every country into `~/.cache/cyberghost/servers.json`. It runs at one country every 5 s under a lock, stops at HTTP 429/401 and resumes on the next panel open. Without a session, connect probes a random, rack-spread sample of these cached real names. Countries CyberGhost lists without WireGuard servers are recorded so they fail fast. The guessed rack pool remains only for countries not yet synced.
- Corrections from the real list: Bosnia is served from Travnik and China from Shenzhen (picking China previously guessed Hong Kong). Some display names drop the rack's `s` (Kenya's `Nairobi-401-i01` is `nairobi-s401-i01.cg-dialup.net`); names are normalized before the strict validation, which initially dropped Kenya entirely. A country the API genuinely lists as empty fails immediately with that reason, and a response the parser cannot read is never mistaken for "no servers". NoSpy servers (a paid add-on) are only used when a country has nothing else.
- Review fixes: connect, disconnect and logout are serialized by a per-user lock, and a cancel (SIGTERM) now fails normally so the running `nmcli` is killed and the profile rolled back. `status`/`disconnect` still see a legacy tunnel when NetworkManager is unreachable. The legacy cleanup script decides whether a tunnel is the old helper's through the runner (by profile UUID), because NetworkManager also lists externally created interfaces as active connections. The server sync backs off after 401/429 from any request, never reuses a session CyberGhost rejected, and does not start while an action runs.
- Add `cyberghost_runner.py probe --country XX` / `probe --all` to check server reachability without an account or tunnel.
- Overhaul the panel in Omarchy's own panel style. The on/off switch moves into the header, as in the Tailscale panel, with an uppercase status line ("CONNECTED · PORTUGAL"). Sections are LOCATION, VPN CONNECTION / YOUR CONNECTION and ACCOUNT. Details use the network panel's grid, units and "--" placeholders, with live Receiving/Sending rates and Downloaded/Uploaded totals while connected. Click the IP to copy it. **Switch to …** appears when a different country is selected while connected. Keyboard shortcuts: `t`/Enter, `c`, `h`, `r`.
- Add logout: `cyberghost_runner.py logout` disconnects the plugin's tunnel if needed and removes only `~/.cyberghost/native.ini`. The Account section shows the signed-in identity (masked in privacy mode) and asks for a second click. Accounts read from the vendor CLI's `config.ini` are shown but never deleted.
- Details layout from live testing: IP, location, provider and server get full-width rows (the IP was being cut off in half-width cells), and only the transfer stats share rows. Server shows the connected server's name. The picker drops flag emoji, which the bar font drew as colored blobs. The account caption is shortened so it fits, and the connect notification states the country instead of claiming protection.
- Redesign first-run setup to match Omarchy's panels: the brand hero stays visible, a SETUP checklist shows completed and current steps with the only action inline, and fields use placeholders and host password mode. Link account is a full-width primary action that waits for complete input and spins while linking. The privacy note sits under it, and errors turn red only once an action has finished.
- Open the credential file non-blocking so a FIFO at `~/.cyberghost/native.ini` is rejected instead of blocking.
- Terminate `notify-send` option parsing so notification text that begins with `-` is still delivered.

## 1.6.3

- Resolve automatic WireGuard endpoints from CyberGhost's live, unprivileged server inventory before entering the privileged helper, avoiding stale per-country rack and city names.
- Correct Ukraine's displayed `Kyiv` / endpoint `kiev` naming mismatch in the static fallback inventory.
- Treat an absent iproute2 policy table as verified-clean state so stale WireGuard configuration can be replaced safely.
- Cancel pending server lookup on disconnect, fall back when CLI readiness changes, and reject partial inventory output from a failed lookup.
- Enforce subprocess deadlines after output streams close, verify both IPv4 and IPv6 cleanup against the WireGuard-selected policy table, and retain recovery state after a failed active-tunnel teardown.
- Add regression coverage for live endpoint handoff, Ukraine fallback names, and absent policy-route cleanup.

## 1.6.2

- Restrict release connections to native WireGuard traffic mode. Remove vendor-dependent controls from the panel and manifest, and migrate saved experimental selections to automatic WireGuard.
- Reject unsupported IPC/helper connection requests. Native status/disconnect no longer manage separately started vendor VPNs.
- Remove vendor CLI installation prompts. Target Omarchy while retaining prerequisite checks for differing versions and resolver/network setups.
- Require helper capability 8. Experimental vendor compatibility work below is retained for development, not advertised as a supported release feature.
- Fail closed on explicit empty/invalid API DNS, validate root-owned WireGuard directories/configs before lifecycle commands, and atomically write mode-0600 config files.
- Serialize native connect/disconnect with a persistent root lifecycle lock; verify interface, policy-route/rule and resolver cleanup and retain recovery config when cleanup is inconclusive.
- Keep trusted helper presence separate from exact-version readiness so existing tunnels remain disconnectable during helper updates; skip vendor CLI execution from the privileged helper.
- Reject stale QML status/action completions, distinguish unknown probe state from disconnected, cancel/timeout actions conservatively, and clean panels on every close path.
- Preserve Polkit rules during helper-only updates; scope optional passwordless authorization to the installing wheel user, add digest-checked explicit revocation, fail-closed installer confirmations, and staged `fresh-install.sh` replacement.
- Add a repository icon and refresh the native WireGuard marketplace preview and documentation screenshots.

### Earlier experimental 1.6.1 work

- Use the vendor's supported `--connection udp|tcp` option for OpenVPN.
- Reject CLI exit-zero results unless a subsequent vendor status probe observes an active connection. Attempt bounded cleanup on failures/timeouts and report cleanup failures.
- Do not report successful CLI disconnection when stop fails or its result cannot be verified. That experimental candidate used helper capability 7; the native-only candidate supersedes it.

- Add an optional terminal wrapper for vendor setup: Enter now means Yes at its two misleading `[Y/n]` confirmations, while explicit No and password input remain unchanged. Add confirmation-filter and real-PTY regression tests; correct CLI setup documentation.

- Keep Connect directly below Country when Advanced expands. Use compact native dropdowns for mode/protocol and shrink filtered search popups to their results.
- Simplify public connection details, wrap long providers, and report clipboard success only after the copy process succeeds.
- Close dropdowns when hiding the panel. Use themed setup fields and discard unsubmitted passwords on close.
- Reject GeoIP responses from earlier tunnel states and explicitly select IPv4 transport for the IPv4 lookup.
- Elect one IPC handler across monitor widgets instead of registering the same target on every output.
- Add real-shell synthetic-data visual smoke captures and keyboard/clipboard assertions; retain explicit limits on what mocked Qt tests establish. Verify native connect, VPN DNS and route selection, then disconnect cleanup with user authorization.

## 1.6.0

- Split the bar entry point, popup, setup UI, connection preferences/details, setup processes and inventory into focused components following the installed Omarchy clock lifecycle contract.
- Simplify daily use to country → Connect; place server/mode/protocol and optional passwordless authorization under Advanced settings. Remove duplicate quick-connect tiles, the second power button and recurring optional-setup reminders.
- Preserve exact-server selection when connecting, restore late-arriving shell settings without writing defaults, and persist user changes through the host's inline settings API.
- Separate native credentials from vendor CLI state, distinguish installed/configured CLI readiness, and identify incompatible helpers as updates. Keep private legacy credentials readable without rewriting them.
- Require VPN DNS setup; remove the unsafe DNS-less retry. Attempt rollback on activation errors, timeouts and bounded-output failures. Detect a missing resolvconf provider during onboarding.
- Keep background status/inventory work from blocking Disconnect. Reject stale inventory callbacks; preserve in-flight streaming output and selected service profiles on refresh.
- Use observed tunnel/backend state instead of labeling the connection with next-connect preferences. Mask geolocation mismatch details in privacy mode and remove blanket protection claims.
- Make passwordless installation explicit in GUI and terminal flows. Preserve vendor credentials during removal/developer reset.
- Replace brittle layout text checks with Qt behavior tests; organize backend tests by domain. Add real installed-import lint tooling with explicit host metadata limits, CI component tests and updated architecture/testing/install documentation.

**Upgrade:** run the bundled `install-helper.sh` explicitly after updating the plugin. No kill switch is provided; live VPN routing still needs integration validation.

## 1.5.4

- Native registration now uses private `~/.cyberghost/native.ini`, with read-only legacy credential compatibility, instead of overwriting vendor CLI configuration. Helper capability updated; reinstall the helper.
- Optional CLI modes check account configuration separately from executable availability. Server inventory errors retain the useful cause and filter duplicate/invalid entries.
- Passwordless Polkit installation is explicitly opt-in (`--with-polkit-rule`); the panel's Enable action passes that option. Helper-only updates preserve existing rules.
- Development docs use real plugin directories and hot reload; removal preserves vendor credentials. Security documentation distinguishes routing and handshake monitoring from leak protection.

- **Tidied the FIRST-RUN SETUP card.** Field labels sit above inputs with clear vertical hierarchy (`Style.space(8)` between fields vs `Style.space(4)` label margins). Status dots are vertically centered with text cap-height (`anchors.verticalCenterOffset: -Style.space(1)`) so they no longer sag below the text baseline. Buttons have comfortable vertical padding (`Style.space(4)`) and balanced horizontal padding, "Link account" dims gracefully when empty/disabled, and a subtle divider separates the Account and Helper steps when both are active. Both primary actions cleanly align to the right edge.

## 1.5.3

- **Fixed the FIRST-RUN SETUP / PLUGIN UPDATE card height.** Vertically anchoring the inner Column while the Rectangle's `implicitHeight` depended on that Column created a Qt Quick binding loop (~90 px of empty space). `anchors.fill` on the Column was worse: it collapses the card to 0 height. The card now sizes from content with `x`/`y`/`width` padding, matching the official Omarchy panel pattern. The IP card uses the same layout so Copy IP no longer sits above an empty bar.
- **Restored the Refresh control as a real Button** with an explicit 28 px width. The previous `Text` + `MouseArea` box fixed the gap next to Connect but dropped Tab focus, the focus ring, and the tooltip. Pinning `width`/`implicitWidth` keeps the icon box tight without abandoning Button.
- **Helper install row no longer nags when the helper is already installed.** First-run for a missing account or package no longer shows "Required: install the root helper".
- **Persistence failures show in the status banner** (`lastError`) instead of `setupMsg`, which is hidden once setup is done.
- **Keyboard focus lands on a visible control.** Polkit-optional focuses Enable; a finished setup focuses Connect; first-run still focuses the account field or Install helper.
- **Hardened `install-helper.sh` staging.** `mkdir -p` would reuse a pre-created `/tmp/cyberghost-install-root-$$` directory. The installer now refuses an existing path and creates the directory without `-p`.
- **`polkitRuleDismissed` is a real plugin setting** so dismissing the optional Polkit prompt survives a restart and can be undone from Omarchy plugin settings.
- **First-run panel no longer stays as tall as the hidden connected UI.** Hero, IP card, and connection controls reported their full `implicitHeight` while `visible` was false, so the wizard sat above a large empty region. Hidden sections now report 0 height. A one-line "account · linked" row remains when the helper is the only missing step.

## 1.5.2

- **Fixed the Refresh button's bounding box** — the actions row's Refresh icon button used to be a `Button { iconText: "..." }`, but the Button component's implicit width is much wider than the visible icon glyph (it includes default content padding even when `text: ""`). Anchoring the Connect button to the Refresh button's right edge then produced a ~130 px unexplained gap. Replaced the Refresh `Button` with a plain `Text` + `MouseArea` inside a fixed-size `Item` (24×28 px), so the anchor lands on the actual visible icon edge. Also added a `PanelToolTip` and `Accessible.name` to preserve the original affordances.

## 1.5.1

- **Fixed the unexplained gap in the actions row** — the bottom action row (Refresh icon + Connect button) was rendering with a large empty space between the Refresh icon and the Connect button. The Connect button was only about 60% of the row width instead of filling the remaining space. Root cause: the Connect button's `width: parent.width - refreshStatusButton.width - 8` arithmetic was producing an unexpectedly small value, likely because the Refresh button's implicit width was being measured larger than the visible icon (the Button component's padding or default sizing). Replaced the Row + width-arithmetic with an `Item` + explicit `anchors.left: refreshStatusButton.right; anchors.right: parent.right` so the Connect button stretches predictably from the right edge of Refresh to the right edge of the panel.

## 1.5.0

- **Fixed button order in the FIRST-RUN SETUP / PLUGIN UPDATE card** — the primary action ("Install helper" / "Update helper") is now on the **right** edge of the action row, and the secondary "Recheck" button is on the **left**. Previously the order was reversed. Right-aligning the primary action matches the convention used by the bottom Connect button and by every other primary action in the Omarchy shell.
- **Renamed "Open installer" → "Install helper"** for the FIRST-RUN state. The button's actual effect is to open a terminal that runs the installer; "Install helper" matches the user's intent more directly. The update-available state keeps "Update helper".
- **Added small "Mode" and "Protocol" labels** to the CONNECTION PREFERENCES section. The two 3-up button rows (Mode: Traffic/Torrent/Streaming, Protocol: WireGuard/OpenVPN UDP/TCP) were visually almost identical, so the user had to read every label to figure out which was which. Now each row is preceded by a dim, bold caption that names it. No other behaviour change.

## 1.4.9

- **Added bottom breathing room to the panel** — the Connect button was kissing the bottom edge of the panel with no padding. Added a `Style.space(16)` transparent spacer at the end of the main column so the last interactive element is followed by ~16 px of quiet space before the panel border.

## 1.4.8

- **GeoIP lookup now requests IPv4 explicitly** (`https://ipwho.is/?type=ipv4`). Without the query param, the API returns whichever address it picks first — which is IPv6 on most hosts today. The widget now shows the IPv4 (the address a typical service uses for geolocation / blocking), which is what users actually want to verify against the VPN. If the host is IPv6-only, the request fails and the panel renders the existing "Unavailable" fallback.
- **Fixed the IP card layout** — the section used absolute `y:` positioning for the Copy IP row, and the geo-mismatch note had no positioning at all (it overlapped the detail grid at y=0 when visible). Replaced with a proper `Column` with consistent `Style.space(8)` spacing. The Copy IP button now sits naturally under the Provider row, and the geo-mismatch note renders in the right place when the user is connected and the exit IP geolocates to a different country.
- **Added a regression test** asserting that the QML uses `?type=ipv4` and not the plain `https://ipwho.is/` URL, so this preference is locked in.

## 1.4.7

- **Mode buttons (Traffic / Torrent / Streaming) now show a ✓ + brand yellow when active** — same visual treatment as the country grid, so the active state is unmissable at a glance. Previously the `selected` prop only changed the background subtly.
- **Protocol buttons (WireGuard / OpenVPN UDP / OpenVPN TCP) match** — same `✓` + brand-yellow active treatment.
- **Removed redundant internal labels** from the Country and Server `SearchableDropdown` widgets. The "COUNTRY" and "SERVER SELECTION" section headers above each row already provide the label, and the dropdown's own `placeholderText` carries the helper text. Result: a slightly tighter, less shouty layout.
- **Switched the dropped label's `Accessible.name`** to the section name ("Country" / "Server") so screen readers still announce the field correctly even without a visible label.

## 1.4.6

- **Fixed the FIRST-RUN SETUP card layout** — the helper section used to put the message and the buttons side-by-side. With two bordered buttons on the right, the message was squeezed into a narrow column and wrapped into 6 ugly lines ("Required: install / the root helper (a / small, fixed Python / program that this / widget never / edits)."). Now the message gets the full width on top, and the action row sits right-aligned underneath, with no awkward word breaks.
- **Shortened the helper-install copy** — the headline is now "Required: install the root helper to enable connect and disconnect." The technical detail ("A small, fixed Python program at /usr/local/bin/cyberghost-runner that this widget never edits") is preserved in the hover tooltip and the `Accessible.description`, so curious / a11y users still get the context.
- **Tightened the helper action row** — the buttons are now caption-sized with reduced padding so they read as a secondary action row, not competing with the message. "Recheck" sits to the left of "Open installer" / "Update helper" in a right-to-left Row layout.

## 1.4.5

- **Custom `PowerButton` in the hero card** — replaced the generic `ToggleSwitch` with a circular power button using the ⏻ glyph. Active = brand yellow on a translucent yellow disc; inactive = dim glyph on a subtle outline. Smooth color/opacity transitions on toggle.
- **Slim inline notice for the optional Polkit rule** — the polkit-optional state no longer renders as a full bordered card. A single-line dismissable notice sits at the top of the panel with a key icon, copy ("Skip the password prompt on every connect (optional)."), an **Enable** button, and a × dismiss button.
- **IP card status row cleaned up** — the cramped 3-column grid (badge + protocol pill + hide button) is now a single row: dot + badge + protocol subtitle on the left, an icon-only hide/show button on the right. The protocol is a quiet subtitle, no longer a competing rectangle.
- **Country grid selected state is now obvious** — the active country tile shows a leading ✓ check mark and renders in brand yellow. Inactive tiles stay in `barForeground`.
- **Connect is the primary action** — the bottom actions row is now a single full-width Connect/Disconnect button (yellow when off, urgent red when on, with live Connecting…/Disconnecting… labels) with a small ghost icon-only Refresh button tucked to its right. No more "Refresh Status" eating half the row.
- **Cleaned dead code in the helper section** — the polkit / readyPolkit branches in `helperLabel` and the `skipBtn` are removed (the compact notice owns that case now). Simplified the `openInstallerBtn` visibility and the inner `Item.show` property.
- **Bug fix in `install-helper.sh`** — the original `$(sudo mktemp -d …)` captured sudo's fingerprint-reader auth prompt into the variable, corrupting the staging directory path. Replaced with a PID-based predictable path (`/tmp/cyberghost-install-root-$$`) created by an explicit `sudo mkdir`, which lets the auth prompt go to `/dev/tty` cleanly.

## 1.4.4

- **Setup card is now a four-state machine** (`first-run` / `update-available` / `polkit-optional` / `ready`). A version-bump no longer renders as "FIRST-RUN SETUP" in urgent red. Card title, color, and visible rows all derive from `cyberghost.setupCardState`.
- **Hero card no longer hidden by the optional Polkit rule.** Once the four required checks pass (WireGuard, Python requests, account, helper), the connect toggle, IP, and country picker appear immediately. The Polkit prompt lives in the setup card or — when dismissed — in a single clickable line in the status banner.
- **Setup card hides passing dependency rows.** "WireGuard tools" and "Python requests" only appear while one is actually missing. Once both are green, the card collapses that section.
- **Helper version numbers removed from the headline.** The drift case now reads "Root helper needs an update to match this plugin version." Version numbers live in the button's `tooltipText` and `Accessible.description` for curious / a11y users.
- **Co-located action buttons.** "Update helper / Open installer" and "Recheck" now sit next to each other so the natural fix → verify flow is one glance.
- **Auto-recheck after the installer terminal closes.** No more remembering to come back and click Recheck.
- **"Remind me later" for the optional Polkit rule.** Stored as a user setting (`polkitRuleDismissed`); a single click in the status banner re-enables the prompt.
- **Helper "Never installed" and "Update needed" are visually distinct.** Never-installed uses urgent red (the hero is blocked); update-needed uses accent (hero still works, only the helper is stale).
- **Left-click always opens the panel** (including before setup, so the wizard is reachable). Middle- and right-click silently toggle the VPN without showing the panel — matches the documented tray behaviour.
- **Added `barWidget.description`** so the plugin settings UI shows a one-line summary next to the display name.
- **Surfaced persistence failures**: if a setting cannot be written (read-only disk, full quota, etc.) the panel now shows a one-line message instead of silently forgetting the choice on restart.
- **Added `INSTALLER.md`** distinguishing `install.sh` (first-time setup), `install-helper.sh` (helper-only re-install after plugin updates), and `fresh-install.sh` (dev-only full reset).
- **Promoted `docs/screenshots/screenshot-connected.png` to `preview.png`** at the plugin root for the marketplace thumbnail.

## 1.4.3

- Hardened helper installation with pre-authentication snapshots and root-side SHA-256 verification to prevent checkout replacement races.
- Hardened the native connection lifecycle with bounded input, output, and total operation time.
- Added structured JSON results for helper connect/disconnect actions.
- Fixed persisted manual server selections being reset during startup.
- Improved streaming-service and server-inventory error reporting.
- Added root-helper version drift detection; rerun `install-helper.sh` after plugin updates.
- Added strict TLS endpoint pinning, safer privileged CLI environment handling, and rollback-aware disconnect cleanup.
- Added Python, shell, and QML validation to CI.

## 1.4.2

- Release notes for 1.4.2 were not captured at release time. See the git
  history between v1.3.0 and 1.4.3 for the changes shipped in this version.
