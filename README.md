# WD My Cloud PR4100 for Home Assistant

Monitors a Western Digital **My Cloud PR4100** (WD OS 5) with one integration:

- **SNMP** (every 30 s): reachability, CPU, memory, load, uptime, system and per-bay drive temperatures, fan, data volume size/used/free, a bay that stops reporting its drive.
- **SSH** (every 2 min, read-only, optional): RAID state straight from `/proc/mdstat` (healthy / rebuilding / degraded) and SMART health and error counters for every drive, matched to bays by **serial number**.
- One device per NAS, so several NAS units work side by side.
- A dashboard card.

Status: v0.1.0, written against the data of a PR4100 on firmware 5.33.103 and tested with mocks, not yet on real hardware. Please report problems with the diagnostics download attached.

## Install (HACS)

1. Create a GitHub repository and upload the contents of this folder (keep `custom_components/` and `hacs.json` at the top level). Edit the two `YOUR-GITHUB-USER` URLs in `custom_components/wd_pr4100/manifest.json`.
2. HACS > three-dot menu > **Custom repositories** > add your repository URL, category **Integration**.
3. Install **WD My Cloud PR4100** from HACS and restart Home Assistant.
4. Settings > Devices & services > **Add integration** > *WD My Cloud PR4100*.

Manual install: copy `custom_components/wd_pr4100` into `/config/custom_components/` and restart.

## NAS settings

- **SNMP**: dashboard > Settings > Network > SNMP: enabled, SNMP v2c, note the community string (default `public`). UDP 161 must be reachable from Home Assistant (check VLAN/firewall rules).
- **SSH** (for RAID and SMART): dashboard > Settings > Network > SSH: enabled, note the login (normally user `sshd`) and password. Leave the password empty in the integration to run SNMP-only.
- Give the NAS a fixed IP or DHCP reservation.

On setup the integration remembers the NAS's SSH host key and refuses to send the password to anything else afterwards. If you reset the NAS and its key changes, remove and re-add the integration.

## Entities (per NAS; entity ids use the device name, e.g. `sensor.nas1_...`)

| Entity | Source | Notes |
|---|---|---|
| Online | SNMP | on while the NAS answers SNMP; never "unavailable" |
| Storage problem | both | on if anything is wrong; attribute `reasons` says what |
| RAID state | SSH | healthy / rebuilding / degraded across **all** arrays |
| Bay 1-4 health | SSH | passed / failed / standby / unknown, attributes hold the SMART counters |
| SMART error total | SSH | reallocated + pending + uncorrectable + CRC + ATA errors |
| Bay 1-4 temperature | SNMP | |
| Bay 1-4 drive missing | SNMP | on when a bay stops reporting a drive |
| Volume used / free / size / used percent | SNMP | data volume found automatically |
| CPU usage, Memory used, Load, System temperature, Fan, Uptime | SNMP | |
| Firmware, RAID type, SSH collector | | diagnostics |

Notes:

- RAID "degraded" is based on the live member map (`[UUUU]` vs `[UUU_]`). A leftover "(F)" entry from a drive that dropped out earlier does not count; it shows in the attribute `failed_members_listed`.
- The collector never wakes a sleeping drive. A drive in standby shows `standby`/`unknown` health until it spins up.
- SNMP cannot report RAID or SMART state on this NAS; that is why SSH is needed for them.

## Dashboard card

The card is served automatically. Add it from the dashboard editor ("WD PR4100 NAS") or in YAML:

```yaml
type: custom:wd-pr4100-card
entity_prefix: nas1     # device name in lowercase, as in sensor.nas1_raid_state
name: Media Room NAS
```

If the card is not found, hard-refresh the browser. (Settings > Dashboards > Resources should not need changes.)

## Alerts

```yaml
alias: NAS storage problem
triggers:
  - trigger: state
    entity_id: binary_sensor.nas1_storage_problem
    to: "on"
actions:
  - action: notify.notify
    data:
      title: "NAS1"
      message: "{{ state_attr('binary_sensor.nas1_storage_problem', 'reasons') }}"
```

```yaml
alias: NAS offline
triggers:
  - trigger: state
    entity_id: binary_sensor.nas1_online
    to: "off"
    for: "00:05:00"
actions:
  - action: notify.notify
    data: { title: "NAS1", message: "NAS1 has not answered SNMP for 5 minutes." }
```

Also useful: `sensor.nas1_smart_error_total` increasing, and `binary_sensor.nas1_ssh_collector` off for a while (RAID/SMART data stopped updating).

## Security

- The SSH password is stored in Home Assistant's config entry storage and is included in HA backups. `sshd` on WD OS 5 has full root rights on the NAS, so protect your backups.
- The script sent over SSH is read-only (`/proc/mdstat`, `smartctl -i -H -A -l error`). It is in `custom_components/wd_pr4100/collect.sh`.

## Troubleshooting

- *Cannot connect on setup*: SNMP is off, wrong community, or UDP 161 is blocked. From a PC: use an SNMP tool against the NAS IP.
- *SSH failed on setup*: confirm SSH is enabled and the login works in a terminal. The Home Assistant log shows the exact error. Key-exchange errors would mean the NAS only offers very old algorithms.
- *Volume entities unknown*: the data volume was not found in the SNMP storage table (looks for a mount like `/mnt/HD/HD_a2`). It is searched again automatically.
- Download diagnostics from the device page when reporting a bug (passwords and host keys are removed).

## Development

`python tests/test_collector.py` and `python tests/test_snmp.py` need only Python 3. `tests/test_entities.py` checks the entity logic against stubs of Home Assistant.
