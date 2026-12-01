"""Tests des parseurs et des contrôles de vérification (hors réseau)."""

from __future__ import annotations

from src.verify import (
    config_stanzas,
    parse_eigrp_neighbors,
    parse_interface_brief,
    parse_ping_success,
    parse_vlan_brief,
    stanza_has_portfast,
    stanza_mode,
)

INTERFACE_BRIEF = """\
Interface              IP-Address      OK? Method Status                Protocol
GigabitEthernet0/0     192.168.10.1    YES NVRAM  up                    up
GigabitEthernet0/1     unassigned      YES unset  administratively down down
GigabitEthernet0/2.10  10.10.10.1      YES NVRAM  up                    up
"""

VLAN_BRIEF = """\
VLAN Name                             Status    Ports
---- -------------------------------- --------- -------------------------------
1    default                          active    Gi0/1
10   DAKAR-ADMIN                      active    Gi0/1, Gi0/2
20   ABIDJAN-ADMIN                    active
"""

RUNNING_CONFIG = """\
hostname SW1-CORE
!
interface GigabitEthernet1/0
 description Trunk vers R1-DKR
 switchport mode trunk
!
interface GigabitEthernet1/1
 switchport mode trunk
 spanning-tree portfast
!
interface GigabitEthernet0/1
 switchport mode access
 switchport access vlan 10
 spanning-tree portfast
 spanning-tree bpduguard enable
!
"""


def test_parse_interface_brief() -> None:
    interfaces = parse_interface_brief(INTERFACE_BRIEF)
    assert interfaces["gigabitethernet0/0"]["ip"] == "192.168.10.1"
    assert interfaces["gigabitethernet0/1"]["status"] == "administratively down"
    assert interfaces["gigabitethernet0/2.10"]["protocol"] == "up"


def test_parse_vlan_brief() -> None:
    vlans = parse_vlan_brief(VLAN_BRIEF)
    assert vlans[10]["name"] == "DAKAR-ADMIN"
    assert "Gi0/1" in vlans[10]["ports"]
    assert vlans[20]["ports"] == []


def test_parse_eigrp_neighbors() -> None:
    output = """\
IP-EIGRP neighbors for process 100
H   Address                 Interface       Hold Uptime    SRTT   RTO  Q  Seq
                                        (sec)              (ms)      Cnt Num
0   192.168.20.2            Gi0/1             12 00:01:03   40  1000 0  3
"""
    neighbors = parse_eigrp_neighbors(output)
    assert len(neighbors) == 1
    assert neighbors[0]["address"] == "192.168.20.2"


def test_parse_ping_success_and_failure() -> None:
    assert parse_ping_success("!!!!!\nSuccess rate is 100 percent (5/5)")
    assert parse_ping_success("Success rate is 100 percent (5/5)")
    assert not parse_ping_success(".....\nSuccess rate is 0 percent (0/5)")


def test_config_stanzas_and_portfast_rules() -> None:
    stanzas = config_stanzas(RUNNING_CONFIG)
    assert stanza_mode(stanzas["gigabitethernet1/0"]) == "trunk"
    assert not stanza_has_portfast(stanzas["gigabitethernet1/0"])
    assert stanza_has_portfast(stanzas["gigabitethernet1/1"])
    assert stanza_mode(stanzas["gigabitethernet0/1"]) == "access"
    assert stanza_has_portfast(stanzas["gigabitethernet0/1"])
