"""Lab jumeau hors-ligne.

Ce module permet de rejouer tout le pipeline (backup, migration, vérification)
sans équipement physique. Il sert à la démonstration, aux tests d'intégration
et à la CI. Le chemin réel reste Netmiko (``src/net.py``) : la simulation est
un backend explicite, jamais un fallback silencieux.
"""

from __future__ import annotations

import ipaddress
import logging
from dataclasses import dataclass, field
from typing import Any

from .net import DeviceConnectionError

__all__ = ["SimulatedDriver", "SimulatedLab", "SimulatedDevice"]

log = logging.getLogger(__name__)


@dataclass
class SimInterface:
    name: str
    mode: str = "routed"  # routed | access | trunk | unused
    vlan: int | None = None
    ip: str | None = None
    mask: str | None = None
    portfast: bool = False
    status: str = "up"
    protocol: str = "up"
    description: str = ""


@dataclass
class SimulatedDevice:
    hostname: str
    role: str
    site: str
    lab: "SimulatedLab"
    interfaces: dict[str, SimInterface] = field(default_factory=dict)
    vlans: dict[int, str] = field(default_factory=lambda: {1: "default"})
    ospf_ids: list[int] = field(default_factory=list)
    eigrp_as: int | None = None
    eigrp_networks: list[str] = field(default_factory=list)
    saved: bool = False
    device_type: str = "cisco_ios [simulé]"

    # ------------------------------------------------------------------ #
    # Contrat « connexion Netmiko »
    # ------------------------------------------------------------------ #
    def find_prompt(self, *args: Any, **kwargs: Any) -> str:
        return f"{self.hostname}#"

    def disconnect(self) -> None:
        return None

    def save_config(self, *args: Any, **kwargs: Any) -> str:
        self.saved = True
        return "Building configuration...\n[OK]"

    def send_config_set(
        self, config_commands: Any = None, *args: Any, **kwargs: Any
    ) -> str:
        commands = list(config_commands or [])
        log.debug("%s [SIMU] %d commandes reçues", self.hostname, len(commands))
        self._apply_commands(commands)
        return "\n".join(f"line {i}: {c}" for i, c in enumerate(commands, 1))

    def send_command(self, command_string: str, *args: Any, **kwargs: Any) -> str:
        command = command_string.strip()
        lowered = command.lower()
        if lowered == "show running-config":
            return self._running_config()
        if lowered.startswith("show running-config | include ^hostname"):
            return f"hostname {self.hostname}"
        if lowered.startswith("show running-config | include ^router ospf"):
            return "\n".join(f"router ospf {pid}" for pid in self.ospf_ids)
        if lowered.startswith("show ip interface brief"):
            return self._interface_brief()
        if lowered.startswith("show vlan brief"):
            return self._vlan_brief()
        if lowered.startswith("show ip eigrp neighbors"):
            return self._eigrp_neighbors()
        if lowered.startswith("show ip route eigrp"):
            return self._eigrp_routes()
        if lowered.startswith("ping "):
            return self._ping(command)
        return ""

    # ------------------------------------------------------------------ #
    # Application des commandes
    # ------------------------------------------------------------------ #
    def _apply_commands(self, commands: list[str]) -> None:
        current_interface: str | None = None
        current_vlan: int | None = None
        router_mode: tuple[str, int] | None = None

        for raw in commands:
            command = raw.strip()
            if not command or command.startswith(("!", "#")):
                continue
            lowered = command.lower()

            if lowered.startswith("interface "):
                current_interface = command.split(None, 1)[1]
                current_vlan = None
                router_mode = None
                self._ensure_interface(current_interface)
                continue

            if lowered.startswith("vlan ") and lowered[5:].strip().isdigit():
                current_vlan = int(lowered.split()[1])
                self.vlans.setdefault(current_vlan, f"VLAN{current_vlan:04d}")
                current_interface = None
                router_mode = None
                continue

            if lowered.startswith("router ospf "):
                pid = int(command.split()[-1])
                if pid not in self.ospf_ids:
                    self.ospf_ids.append(pid)
                router_mode = ("ospf", pid)
                current_interface = None
                current_vlan = None
                continue

            if lowered.startswith("router eigrp "):
                asn = int(command.split()[-1])
                self.eigrp_as = asn
                router_mode = ("eigrp", asn)
                current_interface = None
                current_vlan = None
                continue

            if lowered.startswith("no router ospf "):
                pid = int(command.split()[-1])
                if pid in self.ospf_ids:
                    self.ospf_ids.remove(pid)
                continue

            if lowered.startswith("no router eigrp"):
                self.eigrp_as = None
                self.eigrp_networks.clear()
                continue

            if lowered == "end":
                current_interface = None
                current_vlan = None
                router_mode = None
                continue

            if current_vlan is not None:
                if lowered.startswith("name "):
                    self.vlans[current_vlan] = command.split(None, 1)[1].strip()
                continue

            if current_interface is not None:
                self._apply_interface_command(current_interface, command)
                continue

            if router_mode and router_mode[0] == "eigrp":
                if lowered.startswith("network "):
                    self.eigrp_networks.append(command)
                continue

    def _apply_interface_command(self, name: str, command: str) -> None:
        interface = self._ensure_interface(name)
        lowered = command.lower()

        if lowered.startswith("description "):
            interface.description = command.split(None, 1)[1]
        elif lowered.startswith("switchport mode "):
            interface.mode = command.split()[-1].lower()
        elif lowered.startswith("switchport access vlan "):
            interface.vlan = int(command.split()[-1])
        elif lowered.startswith("no switchport"):
            interface.mode = "routed"
        elif lowered.startswith("ip address "):
            parts = command.split()
            if len(parts) >= 4:
                interface.ip = parts[2]
                interface.mask = parts[3]
                interface.mode = "routed"
        elif lowered.startswith("no ip address"):
            interface.ip = None
            interface.mask = None
        elif lowered.startswith("encapsulation dot1q "):
            vlan = command.split()[-1]
            if vlan.isdigit():
                interface.vlan = int(vlan)
            interface.mode = "routed"
        elif lowered.startswith("spanning-tree portfast"):
            interface.portfast = True
        elif lowered.startswith("no spanning-tree portfast"):
            interface.portfast = False
        elif lowered == "shutdown":
            interface.status = "administratively down"
            interface.protocol = "down"
        elif lowered == "no shutdown":
            interface.status = "up"
            interface.protocol = "up"

    def _ensure_interface(self, name: str) -> SimInterface:
        if name not in self.interfaces:
            is_switch_port = self.role != "router"
            self.interfaces[name] = SimInterface(
                name=name, mode="unused" if is_switch_port else "routed"
            )
        return self.interfaces[name]

    # ------------------------------------------------------------------ #
    # Génération des sorties IOS
    # ------------------------------------------------------------------ #
    def _running_config(self) -> str:
        lines = [
            "Building configuration...",
            "",
            "Current configuration : 4096 bytes",
            "!",
            "version 15.2",
            "service timestamps debug datetime msec",
            "service timestamps log datetime msec",
            "!",
            f"hostname {self.hostname}",
            "!",
        ]
        if self.role != "router":
            lines.extend(
                ["vtp mode transparent", "spanning-tree mode rapid-pvst", "!"]
            )

        for vlan_id, name in sorted(self.vlans.items()):
            if vlan_id == 1:
                continue
            lines.extend([f"vlan {vlan_id}", f" name {name}", "!"])

        for interface in self.interfaces.values():
            lines.append(f"interface {interface.name}")
            if interface.description:
                lines.append(f" description {interface.description}")
            if interface.mode == "trunk":
                lines.extend(
                    [
                        " switchport trunk allowed vlan 10,20,30",
                        " switchport mode trunk",
                    ]
                )
                if interface.portfast:
                    lines.append(" spanning-tree portfast")
            elif interface.mode == "access":
                lines.extend(
                    [
                        " switchport mode access",
                        f" switchport access vlan {interface.vlan or 1}",
                    ]
                )
                if interface.portfast:
                    lines.extend(
                        [
                            " spanning-tree portfast",
                            " spanning-tree bpduguard enable",
                        ]
                    )
            elif interface.mode == "routed" and interface.ip:
                lines.append(f" ip address {interface.ip} {interface.mask}")
            if interface.status == "administratively down":
                lines.append(" shutdown")
            else:
                lines.append(" no shutdown")
            lines.append("!")

        for pid in self.ospf_ids:
            lines.extend(
                [
                    f"router ospf {pid}",
                    " network 10.0.0.0 0.255.255.255 area 0",
                    "!",
                ]
            )

        if self.eigrp_as:
            lines.append(f"router eigrp {self.eigrp_as}")
            for network in self.eigrp_networks:
                lines.append(f" {network}")
            lines.extend([" no auto-summary", "!"])

        lines.extend(["end", ""])
        return "\n".join(lines)

    def _interface_brief(self) -> str:
        lines = [
            "Interface              IP-Address      OK? Method Status                "
            "Protocol",
        ]
        for interface in self.interfaces.values():
            ip = interface.ip or "unassigned"
            method = "NVRAM" if interface.ip else "unset"
            lines.append(
                f"{interface.name:<22} {ip:<15} YES {method:<6} "
                f"{interface.status:<21} {interface.protocol}"
            )
        return "\n".join(lines)

    def _vlan_brief(self) -> str:
        lines = [
            "VLAN Name                             Status    Ports",
            "---- -------------------------------- --------- "
            "-------------------------------",
        ]
        ports_by_vlan: dict[int, list[str]] = {}
        for interface in self.interfaces.values():
            if interface.mode == "access" and interface.vlan:
                ports_by_vlan.setdefault(interface.vlan, []).append(interface.name)
        for vlan_id, name in sorted(self.vlans.items()):
            ports = ", ".join(ports_by_vlan.get(vlan_id, []))
            lines.append(f"{vlan_id:<4} {name:<32} active    {ports}")
        return "\n".join(lines)

    def _peer_routers(self) -> list["SimulatedDevice"]:
        return [
            device
            for device in self.lab.devices.values()
            if device.role == "router" and device.hostname != self.hostname
        ]

    def _eigrp_neighbors(self) -> str:
        lines = [f"IP-EIGRP neighbors for process {self.eigrp_as or '?'}"]
        if (
            self.role != "router"
            or not self.eigrp_as
            or not self.lab.eigrp_converged()
        ):
            return "\n".join(lines)
        lines.append(
            "H   Address                 Interface       Hold Uptime    SRTT   RTO  Q  Seq"
        )
        lines.append(
            "                                        (sec)              (ms)      Cnt Num"
        )
        for index, peer in enumerate(self._peer_routers()):
            lines.append(
                f"{index}   {self.lab.wan_ip(peer.hostname):<23} "
                f"{'Gi0/1':<15} 12 00:01:03   40  1000 0  {index + 3}"
            )
        return "\n".join(lines)

    def _eigrp_routes(self) -> str:
        lines = [
            "Codes: L - local, C - connected, S - static, R - RIP, M - mobile, B - BGP",
            "       D - EIGRP, EX - EIGRP external, O - OSPF, IA - OSPF inter area",
        ]
        if (
            self.role != "router"
            or not self.eigrp_as
            or not self.lab.eigrp_converged()
        ):
            return "\n".join(lines)
        for peer in self._peer_routers():
            for network in self.lab.lan_networks(peer.hostname):
                lines.append(
                    f"D        {network} [90/33280] via "
                    f"{self.lab.wan_ip(peer.hostname)}, 00:01:03, "
                    "GigabitEthernet0/1"
                )
        return "\n".join(lines)

    def _ping(self, command: str) -> str:
        parts = command.split()
        target = parts[1]
        source = None
        if "source" in parts:
            source = parts[parts.index("source") + 1]
        header = (
            "Type escape sequence to abort.\n"
            f"Sending 5, 100-byte ICMP Echos to {target}, timeout is 2 seconds:"
        )
        if source:
            header += f"\nPacket sent with a source address of {source}"

        if self.lab.ping_works(self.hostname, target, source):
            return (
                header
                + "\n!!!!!\nSuccess rate is 100 percent (5/5), "
                "round-trip min/avg/max = 1/2/4 ms"
            )
        return header + "\n.....\nSuccess rate is 0 percent (0/5)"


class SimulatedLab:
    """État cohérent d'un lab Groupe-ISI mis en mémoire."""

    def __init__(self) -> None:
        self.devices: dict[str, SimulatedDevice] = {}

    def add(self, device: SimulatedDevice) -> SimulatedDevice:
        self.devices[device.hostname] = device
        return device

    def get(self, hostname: str) -> SimulatedDevice:
        try:
            return self.devices[hostname.upper()]
        except KeyError as exc:
            raise DeviceConnectionError(
                f"{hostname} absent du lab simulé "
                "(ajoutez-le à SimulatedLab.default())"
            ) from exc

    def routers(self) -> list[SimulatedDevice]:
        return [device for device in self.devices.values() if device.role == "router"]

    def eigrp_converged(self) -> bool:
        routers = self.routers()
        if len(routers) < 2:
            return False
        as_numbers = {router.eigrp_as for router in routers}
        return (
            len(as_numbers) == 1
            and None not in as_numbers
            and all(not router.ospf_ids for router in routers)
        )

    def wan_ip(self, hostname: str) -> str:
        device = self.get(hostname)
        for interface in device.interfaces.values():
            if interface.ip and interface.ip.startswith("192.168.20."):
                return interface.ip
        return "192.168.20.1"

    def lan_networks(self, hostname: str) -> list[str]:
        device = self.get(hostname)
        networks: list[str] = []
        for interface in device.interfaces.values():
            if not interface.ip or interface.ip.startswith(
                ("192.168.10.", "192.168.20.")
            ):
                continue
            try:
                interface_obj = ipaddress.IPv4Interface(
                    f"{interface.ip}/{interface.mask}"
                )
            except ValueError:
                continue
            networks.append(str(interface_obj.network))
        return networks

    def ping_works(self, source_host: str, target: str, source: str | None) -> bool:
        if not self.eigrp_converged():
            return False
        try:
            target_ip = ipaddress.ip_address(target)
        except ValueError:
            return False
        for device in self.routers():
            for network in self.lan_networks(device.hostname):
                if target_ip in ipaddress.ip_network(network):
                    return True
        # Cible dans le LAN local : le routeur répond directement
        source_device = self.get(source_host)
        for network in self.lan_networks(source_device.hostname):
            if target_ip in ipaddress.ip_network(network):
                return True
        return False

    @classmethod
    def default(cls) -> "SimulatedLab":
        """Lab initial : management seul + OSPF encore actif (état chapitre 0)."""

        lab = cls()

        for hostname, site, index in (("R1-DKR", "DKR", 1), ("R2-ABJ", "ABJ", 2)):
            router = lab.add(
                SimulatedDevice(hostname=hostname, role="router", site=site, lab=lab)
            )
            router.ospf_ids = [1]
            router.interfaces = {
                "GigabitEthernet0/0": SimInterface(
                    "GigabitEthernet0/0",
                    mode="routed",
                    ip=f"192.168.10.{index}",
                    mask="255.255.255.0",
                    description="MANAGEMENT",
                ),
                "GigabitEthernet0/1": SimInterface(
                    "GigabitEthernet0/1", mode="routed"
                ),
                "GigabitEthernet0/2": SimInterface(
                    "GigabitEthernet0/2", mode="routed"
                ),
            }
            if hostname == "R1-DKR":
                router.interfaces["GigabitEthernet0/2.10"] = SimInterface(
                    "GigabitEthernet0/2.10",
                    mode="routed",
                    ip="10.10.10.1",
                    mask="255.255.255.0",
                    vlan=10,
                )
            else:
                router.interfaces["GigabitEthernet0/2.20"] = SimInterface(
                    "GigabitEthernet0/2.20",
                    mode="routed",
                    ip="10.20.10.1",
                    mask="255.255.255.0",
                    vlan=20,
                )

        switches = (
            (
                "SW1-CORE",
                "DKR",
                "switch_core",
                ["GigabitEthernet1/0", "GigabitEthernet1/1"],
            ),
            (
                "SW2-CORE",
                "ABJ",
                "switch_core",
                ["GigabitEthernet1/0", "GigabitEthernet1/1"],
            ),
            ("SW3-ACC", "DKR", "switch_access", ["GigabitEthernet1/0"]),
            ("SW4-ACC", "ABJ", "switch_access", ["GigabitEthernet1/0"]),
        )
        for hostname, site, role, uplinks in switches:
            switch = lab.add(
                SimulatedDevice(hostname=hostname, role=role, site=site, lab=lab)
            )
            switch.vlans = {
                1: "default",
                1002: "fddi-default",
                1003: "trnet-default",
            }
            switch.interfaces["GigabitEthernet0/0"] = SimInterface(
                "GigabitEthernet0/0", mode="access", vlan=1, description="MANAGEMENT"
            )
            switch.interfaces["GigabitEthernet0/1"] = SimInterface(
                "GigabitEthernet0/1",
                mode="access",
                vlan=1,
                status="down",
                protocol="down",
            )
            for uplink in uplinks:
                switch.interfaces[uplink] = SimInterface(
                    uplink, mode="unused", status="down", protocol="down"
                )

        return lab


class SimulatedDriver:
    """Driver de connexion pour le lab jumeau (même contrat que Netmiko)."""

    def __init__(
        self,
        lab: SimulatedLab | None = None,
        fail_names: list[str] | None = None,
    ) -> None:
        self.lab = lab or SimulatedLab.default()
        self.fail_names = {name.upper() for name in (fail_names or [])}

    def connect(self, device: Any) -> SimulatedDevice:
        if device.name.upper() in self.fail_names:
            raise DeviceConnectionError(
                f"{device.name} ({device.host}) : équipement injoignable (simulation)"
            )
        return self.lab.get(device.name)
