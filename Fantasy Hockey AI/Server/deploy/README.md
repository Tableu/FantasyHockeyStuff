# The plan server on the VPS (Podman)

Plan: `~/.claude/plans/vps-podman-move.md`. The live server leaves the PC for the cPanel VPS
(root/WHM), run rootless under Podman by systemd "quadlet" units. compose.yaml on the PC stays as
the PC's server until the cutover, then the PC keeps only the dev server (compose.dev.yaml).

## How it fits together

| Piece | Where |
|---|---|
| Code | baked into the image (`Dockerfile` target `prod`), built by GitHub Actions, `ghcr.io/tableu/fantasy-hockey-server:<sha>` |
| Data the server keeps | `/srv/fh/data` on the VPS, mounted at `/data` |
| Database login files | `/srv/fh/secrets` (read-only), mounted at `/secrets` |
| Database | SQL Server Express in `fh-db`, files in `/srv/fh/mssql` |
| Public access | `fh-tunnel` (Cloudflare Tunnel, same token): only after the cutover |

The image's data folders are links into `/data` and `/secrets`; the root file system is read-only,
so anything written elsewhere fails instead of vanishing at the next deploy.

| Repo path (in the image) | /srv/fh/... | Written by | Comes from |
|---|---|---|---|
| `Fantasy Hockey AI/ModelFeatures/data` | `data/modelfeatures` | server: nightly builds, tonight's build, build_players | seed |
| `Fantasy Hockey AI/Projections/reports` | `data/projections` | server: ros_predict; PC: holdout/dispersion files | seed; `push_data.ps1 projections -Files` |
| `Fantasy Hockey AI/Projections/models` | `data/models` | PC (training) | `push_data.ps1 models` |
| `Fantasy Hockey AI/Simulation/reports` | `data/simulation` | PC | `push_data.ps1 simulation` |
| `Fantasy Hockey AI/Season/reports` | `data/season` | PC (boom/bust runs) | `push_data.ps1 season` |
| `Fantasy Hockey AI/Settings` | `data/settings` | both: server detects league rules, cleans returns-*.json | seed; `push_data.ps1 settings` |
| `Fantasy Hockey AI/Server/reports` | `data/reports` | server: plans, reads, goal feed, settings checks | seed |
| `Fantasy Hockey AI/Server/state` | `data/state` | server: users, added leagues, scheduled jobs | seed |
| `pipeline/data`, `pipeline/logs` | `data/pipeline-data`, `data/logs` | server | seed / empty |
| `pipeline/databaseCredentials.txt` | `secrets/pipeline-credentials.txt` | -- | copied once by hand |
| `Fantasy Hockey AI/ModelFeatures/databaseCredentials.txt` | `secrets/modelfeatures-credentials.txt` | -- | copied once by hand |

`/srv/fh/secrets/.env` holds `MSSQL_SA_PASSWORD` and `TUNNEL_TOKEN` (as Server/.env does today).

## Updates

- **Code:** push to main -> server-tests builds and tests, pushes the image -> Actions -> **deploy**
  -> Run workflow (empty tag = latest). `deploy.sh` pulls, restarts, waits for `/health`, and puts
  the previous image back if the new one does not answer. Tag `rollback` goes back one deploy.
- **Models / Settings / boom-bust:** `push_data.ps1 models` (or settings, simulation, season) from
  the PC. Read on the next refresh; nothing restarts.
- **Database:** written only on the VPS. The PC pulls it nightly with `pull_db.ps1` (05:30).

## Setting up the VPS (Phase B; as root, then as fhockey)

```sh
# root: what the VPS is (needs x86_64, ~3.5 GB free RAM after cPanel, ~10 GB disk)
uname -m; free -h; cat /etc/os-release; df -h /srv
dnf install -y podman
useradd -m fhockey && loginctl enable-linger fhockey
mkdir -p /srv/fh/{data,secrets,mssql,dbseed} && chown -R fhockey: /srv/fh && chmod 700 /srv/fh/secrets
# add the PC's and GitHub's deploy public keys to ~fhockey/.ssh/authorized_keys

# the fetch test, from the VPS's own address: a 403, 429 or timeout means the site blocks it
# (ESPN may say 401 without cookies, which is fine)
for u in https://www.fleaflicker.com/api/FetchLeagueStandings?league_id=12090 \
         https://lm-api-reads.fantasy.espn.com/apis/v3/games/fhl/seasons/2027 \
         https://www.dailyfaceoff.com/starting-goalies \
         https://api-web.nhle.com/v1/schedule/now; do
  curl -s -o /dev/null -w "%{http_code} $u\n" -A "Mozilla/5.0" "$u"; done
```

As fhockey (`machinectl shell fhockey@` or SSH, so `systemctl --user` works):

```sh
mkdir -p ~/fh ~/.config/containers/systemd
# from the PC: scp deploy/deploy.sh fhockey@vps:fh/ ; scp deploy/quadlet/* fhockey@vps:.config/containers/systemd/
chmod +x ~/fh/deploy.sh
podman login ghcr.io -u tableu          # a GitHub token with read:packages (the image is private)
systemctl --user daemon-reload
systemctl --user start fh-db            # then seed the database (Phase C), then:
~/fh/deploy.sh <sha>                    # pulls the image, tags :live, starts fh-server, waits for /health
```

The tunnel unit has no `[Install]` section on purpose: it starts only at the cutover
(`systemctl --user start fh-tunnel`, then add `[Install]` / `WantedBy=default.target` and
`daemon-reload` so it survives a reboot), after the PC's tunnel is stopped. Never both at once.

## On the PC

```powershell
$env:FH_VPS = "fhockey@<vps>"            # or [Environment]::SetEnvironmentVariable("FH_VPS", ..., "User")
.\push_data.ps1 seed                     # the trial's and the cutover's full copy
.\pull_db.ps1 -DryRun                    # the nightly pull, checked
```

Schedule the pull (after the cutover; ssh must log in without a prompt):

```powershell
$a = New-ScheduledTaskAction -Execute powershell.exe -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$PWD\pull_db.ps1`""
$s = New-ScheduledTaskSettingsSet -StartWhenAvailable
Register-ScheduledTask FantasyHockey-PullDb -Action $a -Trigger (New-ScheduledTaskTrigger -Daily -At 5:30am) -Settings $s
```

## Checked on the PC (2026-12-12)

The prod image (4 MB of code on the base) ran read-only with a scratch copy of /data and the PC's
database: `/health` and `/app/` answer; run_daily --dry-run, the six nightly builds, ros_predict and
build_players all wrote only under /data; a beagles plan from the kept read saved; the nightly's
steps carry no copy-back (FH_COPY_BACK_TARGET empty); 132 MiB. `sync_back.py --dry-run` runs from
Windows against the container DB. Not checked: Podman itself, the quadlets, SELinux labels, GHCR,
the deploy workflow, the fetch test from the VPS's address.
