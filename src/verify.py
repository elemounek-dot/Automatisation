"""Vérifications post-déploiement et rapport de synthèse.

Chaque contrôle est converti en ``CheckResult`` : le rapport final reflète
l'état réel du lab, y compris les échecs partiels.
"""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Mapping

from .inventory import Device, Inventory
from .net import DeviceConnectionError, get_device_hostname, get_running_config
from .utils import HostnameError, parse_hostname, run_id

__all__ = [
    "CheckResult",
    "DeviceVerification",
    "VerificationReport",
    "Verifier",
    "parse_interface_brief",
    "parse_vlan_brief",
    "parse_eigrp_neighbors",
    "parse_ping_success",
    "config_stanzas",
    "get_stanza",
    "stanza_has_portfast",
    "stanza_mode",
]

log = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# Parseurs purs (testés unitairement)
# --------------------------------------------------------------------------- #
def parse_interface_brief(output: str) -> dict[str, dict[str, str]]:
    """Parse ``show ip interface brief`` -> {interface: {ip, status, protocol}}."""

    interfaces: dict[str, dict[str, str]] = {}
    for line in output.splitlines():
        line = line.strip()
        if not line or line.lower().startswith("interface "):
            continue
        parts = line.split()
        if len(parts) < 6:
            continue
        name = parts[0]
        if "administratively down" in line.lower():
            status = "administratively down"
        else:
            status = parts[-2].lower()
        interfaces[name.lower()] = {
            "name": name,
            "ip": parts[1],
            "status": status,
            "protocol": parts[-1].lower(),
        }
    return interfaces


def parse_vlan_brief(output: str) -> dict[int, dict[str, Any]]:
    """Parse ``show vlan brief`` -> {id: {name, status, ports}}."""

    vlans: dict[int, dict[str, Any]] = {}
    for line in output.splitlines():
        match = re.match(r"^(\d{1,4})\s+(\S+)\s+(\S+)(?:\s+(.*))?$", line.strip())
        if not match:
            continue
        vlan_id = int(match.group(1))
        ports = [p.strip() for p in (match.group(4) or "").split(",") if p.strip()]
        vlans[vlan_id] = {
            "name": match.group(2),
            "status": match.group(3),
            "ports": ports,
        }
    return vlans


def parse_eigrp_neighbors(output: str) -> list[dict[str, str]]:
    """Parse ``show ip eigrp neighbors`` -> liste de voisins."""

    neighbors: list[dict[str, str]] = []
    for line in output.splitlines():
        parts = line.split()
        if len(parts) >= 4 and re.fullmatch(r"\d+", parts[0]):
            if re.fullmatch(r"\d+\.\d+\.\d+\.\d+", parts[1]):
                neighbors.append(
                    {
                        "handle": parts[0],
                        "address": parts[1],
                        "interface": parts[2],
                        "uptime": parts[3],
                    }
                )
    return neighbors


def parse_ping_success(output: str) -> bool:
    """Interprète la sortie d'un ping IOS."""

    if re.search(r"Success rate is 100 percent", output, re.IGNORECASE):
        return True
    if re.search(r"^\s*!!!!!", output, re.MULTILINE):
        return True
    return False


def config_stanzas(running_config: str) -> dict[str, list[str]]:
    """Retourne {interface: [lignes de la stanza]} pour tout le running-config."""

    stanzas: dict[str, list[str]] = {}
    pattern = re.compile(
        r"^interface\s+(\S+)\s*\r?\n(.*?)"
        r"(?=^!|^interface\s|^router\s|^ip\s|^line\s|^vlan\s|\Z)",
        re.MULTILINE | re.DOTALL,
    )
    for match in pattern.finditer(running_config):
        interface = match.group(1)
        lines = [
            line.strip()
            for line in match.group(2).splitlines()
            if line.strip() and line.strip() != "!"
        ]
        stanzas[interface.lower()] = lines
    return stanzas


def get_stanza(running_config: str, interface: str) -> list[str] | None:
    """Retourne la stanza d'une interface (insensible à la casse)."""

    return config_stanzas(running_config).get(interface.lower())


def stanza_has_portfast(stanza: Iterable[str]) -> bool:
    """Vrai si ``spanning-tree portfast`` est activé sur l'interface."""

    return any(
        re.match(r"^spanning-tree\s+portfast\b", line.strip()) for line in stanza
    )


def stanza_mode(stanza: Iterable[str]) -> str | None:
    """Retourne 'trunk', 'access' ou None pour une stanza d'interface."""

    for line in stanza:
        match = re.match(r"^switchport\s+mode\s+(\S+)", line.strip())
        if match:
            return match.group(1).lower()
    return None


# --------------------------------------------------------------------------- #
# Résultats
# --------------------------------------------------------------------------- #
@dataclass
class CheckResult:
    name: str
    ok: bool
    detail: str = ""


@dataclass
class DeviceVerification:
    name: str
    host: str
    hostname: str | None = None
    role: str | None = None
    checks: list[CheckResult] = field(default_factory=list)
    error: str | None = None
    duration_s: float = 0.0

    @property
    def success(self) -> bool:
        return (
            self.error is None
            and bool(self.checks)
            and all(check.ok for check in self.checks)
        )

    @property
    def failed_checks(self) -> list[CheckResult]:
        return [check for check in self.checks if not check.ok]


@dataclass
class VerificationReport:
    run_id: str
    started_at: str
    devices: list[DeviceVerification] = field(default_factory=list)
    finished_at: str | None = None

    @property
    def success(self) -> bool:
        return bool(self.devices) and all(device.success for device in self.devices)

    @property
    def total_checks(self) -> int:
        return sum(len(device.checks) for device in self.devices)

    @property
    def failed_checks(self) -> int:
        return sum(len(device.failed_checks) for device in self.devices)

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "success": self.success,
            "devices_ok": sum(1 for d in self.devices if d.success),
            "devices_total": len(self.devices),
            "checks_total": self.total_checks,
            "checks_failed": self.failed_checks,
            "devices": [
                {
                    "name": device.name,
                    "host": device.host,
                    "hostname": device.hostname,
                    "role": device.role,
                    "success": device.success,
                    "error": device.error,
                    "duration_s": device.duration_s,
                    "checks": [asdict(check) for check in device.checks],
                }
                for device in self.devices
            ],
        }

    def write_json(self, path: str | Path) -> Path:
        destination = Path(path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(
            json.dumps(self.to_dict(), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        return destination

    def to_markdown(self) -> str:
        lines = [
            "# Rapport de vérification",
            "",
            f"- Exécution : `{self.run_id}`",
            f"- Début : {self.started_at}",
            f"- Fin : {self.finished_at or '-'}",
            f"- Résultat global : **{'SUCCÈS' if self.success else 'ÉCHEC'}**",
            f"- Contrôles : {self.total_checks - self.failed_checks}/{self.total_checks} OK",
            "",
        ]
        for device in self.devices:
            state = "OK" if device.success else "ÉCHEC"
            lines.append(f"## {device.name} ({device.host}) — {state}")
            lines.append("")
            if device.error:
                lines.append(f"> Erreur : {device.error}")
                lines.append("")
            lines.append("| Contrôle | Résultat | Détail |")
            lines.append("|---|---|---|")
            for check in device.checks:
                detail = (check.detail or "").replace("|", "/").replace("\n", " ")
                lines.append(
                    f"| {check.name} | {'OK' if check.ok else 'ÉCHEC'} | {detail} |"
                )
            lines.append("")
        return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Vérificateur
# --------------------------------------------------------------------------- #
class Verifier:
    """Exécute les contrôles de bout en bout sur chaque équipement."""

    def __init__(self, driver: Any, inventory: Inventory) -> None:
        self.driver = driver
        self.inventory = inventory
        self.global_checks = inventory.checks or {}
        self.report = VerificationReport(
            run_id=run_id(), started_at=datetime.now().isoformat(timespec="seconds")
        )

    def run(self, devices: Iterable[Device]) -> VerificationReport:
        for device in devices:
            self.report.devices.append(self.verify_device(device))
        self.report.finished_at = datetime.now().isoformat(timespec="seconds")
        return self.report

    def verify_device(self, device: Device) -> DeviceVerification:
        started = time.monotonic()
        result = DeviceVerification(name=device.name, host=device.host)
        conn = None
        try:
            conn = self.driver.connect(device)
            result.hostname = get_device_hostname(conn, device.name)
            info = parse_hostname(result.hostname)
            result.role = info.role

            self._check_identity(device, result)
            running_config = get_running_config(conn)
            self._check_ospf_removed(result, running_config)
            self._check_eigrp(device, result, conn, running_config)
            self._check_vlans(device, result, conn)
            self._check_switching(device, result, running_config)
            self._check_interfaces(device, result, conn)
            self._check_routes(device, result, conn)
            self._check_pings(device, result, conn)
        except (DeviceConnectionError, HostnameError) as exc:
            result.error = str(exc)
            log.error("%s : vérification impossible — %s", device.name, exc)
        except Exception as exc:  # noqa: BLE001 - isolation par équipement
            result.error = f"{type(exc).__name__}: {exc}"
            log.exception("%s : erreur inattendue pendant la vérification", device.name)
        finally:
            if conn is not None:
                try:
                    conn.disconnect()
                except Exception:  # noqa: BLE001
                    log.debug("%s : erreur à la fermeture de session", device.name)
            result.duration_s = round(time.monotonic() - started, 2)
            for check in result.checks:
                log.info(
                    "%s | %-30s | %s | %s",
                    device.name,
                    check.name,
                    "OK" if check.ok else "ÉCHEC",
                    check.detail,
                )
        return result

    # ------------------------------------------------------------------ #
    # Contrôles
    # ------------------------------------------------------------------ #
    def _add(
        self, result: DeviceVerification, name: str, ok: bool, detail: str = ""
    ) -> None:
        result.checks.append(CheckResult(name=name, ok=ok, detail=detail))

    def _check_identity(self, device: Device, result: DeviceVerification) -> None:
        same_name = (result.hostname or "").upper() == device.name.upper()
        self._add(
            result,
            "identité de l'équipement",
            same_name,
            f"attendu {device.name}, obtenu {result.hostname}",
        )
        if device.expected_role:
            self._add(
                result,
                "rôle détecté",
                result.role == device.expected_role,
                f"attendu {device.expected_role}, détecté {result.role}",
            )
        else:
            self._add(result, "rôle détecté", bool(result.role), f"rôle {result.role}")

    def _check_ospf_removed(
        self, result: DeviceVerification, running_config: str
    ) -> None:
        present = re.findall(r"^router\s+ospf\s+\d+", running_config, re.MULTILINE)
        self._add(
            result,
            "OSPF désactivé",
            not present,
            "aucun processus OSPF" if not present else f"présent : {present}",
        )

    def _check_eigrp(
        self,
        device: Device,
        result: DeviceVerification,
        conn: Any,
        running_config: str,
    ) -> None:
        if result.role != "router" and not device.verify.get("eigrp", False):
            return

        expected_as = int(
            device.verify.get(
                "eigrp_as",
                (self.global_checks.get("eigrp") or {}).get("as", 100),
            )
        )
        match = re.search(r"^router\s+eigrp\s+(\d+)", running_config, re.MULTILINE)
        as_ok = bool(match) and int(match.group(1)) == expected_as
        self._add(
            result,
            "EIGRP configuré",
            as_ok,
            f"processus attendu {expected_as}, "
            f"trouvé {match.group(1) if match else 'aucun'}",
        )

        expected_neighbors = int(
            device.verify.get(
                "eigrp_neighbors",
                (self.global_checks.get("eigrp") or {}).get("expected_neighbors", 1),
            )
        )
        output = conn.send_command("show ip eigrp neighbors", read_timeout=45)
        neighbors = parse_eigrp_neighbors(output)
        self._add(
            result,
            "voisins EIGRP",
            len(neighbors) >= expected_neighbors,
            f"{len(neighbors)} voisin(s), attendu >= {expected_neighbors}"
            + (
                " : " + ", ".join(n["address"] for n in neighbors)
                if neighbors
                else ""
            ),
        )

    def _check_vlans(
        self, device: Device, result: DeviceVerification, conn: Any
    ) -> None:
        expected = [int(vlan) for vlan in device.verify.get("vlans", [])]
        if not expected:
            return
        vlan_output = conn.send_command("show vlan brief", read_timeout=45)
        vlans = parse_vlan_brief(vlan_output)
        missing = [vlan for vlan in expected if vlan not in vlans]
        self._add(
            result,
            "VLAN présents",
            not missing,
            f"attendus {expected}, manquants {missing}"
            if missing
            else f"VLAN {expected} actifs",
        )

    def _check_switching(
        self, device: Device, result: DeviceVerification, running_config: str
    ) -> None:
        trunk_ports = [str(port) for port in device.verify.get("trunk_ports", [])]
        access_ports: Mapping[str, Any] = device.verify.get("access_ports", {}) or {}
        stanzas = config_stanzas(running_config)

        # Règle absolue : aucun trunk/uplink ne doit avoir portfast.
        trunks_in_config = [
            interface
            for interface, stanza in stanzas.items()
            if stanza_mode(stanza) == "trunk"
        ]
        offenders = [
            interface
            for interface in trunks_in_config
            if stanza_has_portfast(stanzas[interface])
        ]
        if trunks_in_config or trunk_ports:
            self._add(
                result,
                "portfast absent des trunks",
                not offenders,
                f"trunks vérifiés : {len(trunks_in_config)}, "
                f"avec portfast : {offenders or 'aucun'}",
            )

        for interface in trunk_ports:
            stanza = stanzas.get(interface.lower())
            if stanza is None:
                self._add(
                    result,
                    f"trunk {interface}",
                    False,
                    "interface absente du running-config",
                )
                continue
            self._add(
                result,
                f"trunk {interface}",
                stanza_mode(stanza) == "trunk" and not stanza_has_portfast(stanza),
                f"mode={stanza_mode(stanza)}, portfast={stanza_has_portfast(stanza)}",
            )

        for interface, vlan in access_ports.items():
            stanza = stanzas.get(str(interface).lower())
            if stanza is None:
                self._add(
                    result,
                    f"accès {interface}",
                    False,
                    "interface absente du running-config",
                )
                continue
            is_access = stanza_mode(stanza) == "access"
            has_vlan = any(
                re.match(rf"^switchport\s+access\s+vlan\s+{int(vlan)}\b", line.strip())
                for line in stanza
            )
            portfast = stanza_has_portfast(stanza)
            self._add(
                result,
                f"accès {interface}",
                is_access and has_vlan and portfast,
                f"mode={stanza_mode(stanza)}, vlan {vlan}={has_vlan}, "
                f"portfast={portfast}",
            )

    def _check_interfaces(
        self, device: Device, result: DeviceVerification, conn: Any
    ) -> None:
        expected = [str(interface) for interface in device.verify.get("interfaces", [])]
        if not expected:
            return
        output = conn.send_command("show ip interface brief", read_timeout=45)
        interfaces = parse_interface_brief(output)
        down: list[str] = []
        missing: list[str] = []
        for interface in expected:
            data = interfaces.get(interface.lower())
            if data is None:
                missing.append(interface)
            elif data["status"] != "up" or data["protocol"] != "up":
                down.append(f"{interface}={data['status']}/{data['protocol']}")
        detail = "toutes up/up"
        if missing:
            detail = f"absentes : {missing}"
        if down:
            detail = (detail + " ; " if missing else "") + f"down : {down}"
        self._add(
            result, "interfaces opérationnelles", not missing and not down, detail
        )

    def _check_routes(
        self, device: Device, result: DeviceVerification, conn: Any
    ) -> None:
        expected = [str(route) for route in device.verify.get("expected_routes", [])]
        if not expected:
            return
        output = conn.send_command("show ip route eigrp", read_timeout=45)
        missing = [route for route in expected if route not in output]
        self._add(
            result,
            "routes EIGRP apprises",
            not missing,
            f"routes attendues {expected}, manquantes {missing}"
            if missing
            else f"routes {expected} présentes",
        )

    def _check_pings(
        self, device: Device, result: DeviceVerification, conn: Any
    ) -> None:
        pings = self.global_checks.get("pings", []) or []
        for ping in pings:
            if str(ping.get("from", "")).upper() != device.name.upper():
                continue
            target = ping.get("target")
            source = ping.get("source")
            repeat = int(ping.get("repeat", 5))
            label = ping.get("label", f"{source} -> {target}")
            if not target or not source:
                self._add(result, f"ping {label}", False, "cible ou source absente")
                continue
            command = f"ping {target} source {source} repeat {repeat}"
            output = conn.send_command(command, read_timeout=60)
            rate = re.search(r"Success rate is ([\d]+) percent", output)
            self._add(
                result,
                f"ping {label}",
                parse_ping_success(output),
                f"{command} — {rate.group(0) if rate else 'aucun taux de succès'}",
            )
