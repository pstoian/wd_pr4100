"""Constants for the WD My Cloud PR4100 integration."""

from __future__ import annotations

DOMAIN = "wd_pr4100"
VERSION = "0.1.0"

CONF_COMMUNITY = "snmp_community"
CONF_SNMP_PORT = "snmp_port"
CONF_SSH_PORT = "ssh_port"
CONF_SSH_USERNAME = "ssh_username"
CONF_SSH_PASSWORD = "ssh_password"
CONF_SSH_HOST_KEY = "ssh_host_key"
CONF_SNMP_INTERVAL = "snmp_interval"
CONF_SSH_INTERVAL = "ssh_interval"

DEFAULT_COMMUNITY = "public"
DEFAULT_SNMP_PORT = 161
DEFAULT_SSH_PORT = 22
DEFAULT_SSH_USERNAME = "sshd"
DEFAULT_SNMP_INTERVAL = 30
DEFAULT_SSH_INTERVAL = 120

BAYS = 4
WD_ENTERPRISE_PREFIX = "1.3.6.1.4.1.5127."

# --- Standard MIB-II / HOST-RESOURCES -----------------------------------------
OID_SYS_OBJECT_ID = "1.3.6.1.2.1.1.2.0"
OID_SYS_UPTIME = "1.3.6.1.2.1.1.3.0"
OID_SYS_NAME = "1.3.6.1.2.1.1.5.0"
OID_HR_UPTIME = "1.3.6.1.2.1.25.1.1.0"
OID_HR_STORAGE_DESCR = "1.3.6.1.2.1.25.2.3.1.3"
OID_HR_STORAGE_ALLOC = "1.3.6.1.2.1.25.2.3.1.4"
OID_HR_STORAGE_SIZE = "1.3.6.1.2.1.25.2.3.1.5"
OID_HR_STORAGE_USED = "1.3.6.1.2.1.25.2.3.1.6"

# --- WD enterprise MIB (.1.3.6.1.4.1.5127.1.1.1.10.1) --------------------------
_WD = "1.3.6.1.4.1.5127.1.1.1.10.1"
OID_WD_FIRMWARE = f"{_WD}.2.0"
OID_WD_SYSTEM_TEMP = f"{_WD}.7.0"
OID_WD_FAN = f"{_WD}.8.0"
OID_WD_VOLUME_RAID = f"{_WD}.9.1.4.1"


def oid_wd_bay_model(bay: int) -> str:
    """OID of the drive model string for a bay (1-based)."""
    return f"{_WD}.10.1.3.{bay}"


def oid_wd_bay_serial(bay: int) -> str:
    """OID of the drive serial number for a bay (1-based)."""
    return f"{_WD}.10.1.4.{bay}"


def oid_wd_bay_temp(bay: int) -> str:
    """OID of the drive temperature string for a bay (1-based)."""
    return f"{_WD}.10.1.5.{bay}"


# --- UCD-SNMP MIB (.1.3.6.1.4.1.2021) ------------------------------------------
OID_CPU_IDLE = "1.3.6.1.4.1.2021.11.11.0"
OID_LOAD_INT = ("1.3.6.1.4.1.2021.10.1.5.1", "1.3.6.1.4.1.2021.10.1.5.2", "1.3.6.1.4.1.2021.10.1.5.3")
OID_MEM_TOTAL = "1.3.6.1.4.1.2021.4.5.0"
OID_MEM_AVAIL = "1.3.6.1.4.1.2021.4.6.0"
OID_MEM_BUFFER = "1.3.6.1.4.1.2021.4.14.0"
OID_MEM_CACHED = "1.3.6.1.4.1.2021.4.15.0"
