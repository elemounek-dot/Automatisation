# Topologie et plan de déploiement

![Topologie du campus](topologie.png)

## 1. Hypothèses

Le sujet ne fournissait pas le document d'atelier détaillé. La topologie retenue
reprend celle du recueil de TP et respecte les contraintes du cahier des
charges :

- deux agences distantes, un routeur de bordure et deux switches par agence ;
- un VLAN utilisateur par agence, un lien routé inter-agences ;
- le management (192.168.10.0/24), les comptes et SSH sont déjà configurés et
  **ne sont jamais poussés** par l'outil.

## 2. Plan d'adressage

| Élément | Interface | Adresse | Remarque |
|---|---|---|---|
| R1-DKR management | Gi0/0 | 192.168.10.1/24 | hors périmètre |
| R2-ABJ management | Gi0/0 | 192.168.10.2/24 | hors périmètre |
| SW1-CORE management | Gi0/0 | 192.168.10.11/24 | VLAN 1 |
| SW2-CORE management | Gi0/0 | 192.168.10.12/24 | VLAN 1 |
| SW3-ACC management | Gi0/0 | 192.168.10.13/24 | VLAN 1 |
| SW4-ACC management | Gi0/0 | 192.168.10.14/24 | VLAN 1 |
| R1-DKR WAN | Gi0/1 | 192.168.20.1/24 | vers R2 |
| R2-ABJ WAN | Gi0/1 | 192.168.20.2/24 | vers R1 |
| R1-DKR LAN | Gi0/2.10 | 10.10.10.1/24 | VLAN 10 |
| R2-ABJ LAN | Gi0/2.20 | 10.20.10.1/24 | VLAN 20 |
| PC1 | — | 10.10.10.100/24 | GW 10.10.10.1 |
| PC2 | — | 10.20.10.100/24 | GW 10.20.10.1 |

## 3. Plan de ports

| Équipement | Port | Mode | VLAN | PortFast |
|---|---|---|---|---|
| SW1-CORE | Gi1/0 | trunk | 10 | non |
| SW1-CORE | Gi1/1 | trunk | 10 | non |
| SW1-CORE | Gi0/1 | access | 10 | oui (+ BPDU Guard) |
| SW2-CORE | Gi1/0 | trunk | 20 | non |
| SW2-CORE | Gi1/1 | trunk | 20 | non |
| SW2-CORE | Gi0/1 | access | 20 | oui (+ BPDU Guard) |
| SW3-ACC | Gi1/0 | trunk | 10 | non |
| SW3-ACC | Gi0/1 | access | 10 | oui (+ BPDU Guard) — PC1 |
| SW4-ACC | Gi1/0 | trunk | 20 | non |
| SW4-ACC | Gi0/1 | access | 20 | oui (+ BPDU Guard) — PC2 |

Règle appliquée et contrôlée : **PortFast n'est jamais activé sur un trunk ou
un uplink**. Le vérificateur relit les stanzas du running-config et échoue si un
trunk porte `spanning-tree portfast`.

## 4. Plan de routage

- EIGRP AS **100**, `no auto-summary`.
- Réseaux annoncés : 10.10.10.0/24 et 192.168.20.0/24 sur R1 ;
  10.20.10.0/24 et 192.168.20.0/24 sur R2.
- `passive-interface` sur les sous-interfaces LAN (pas de voisin inutile).
- OSPF est supprimé dynamiquement : l'outil lit les processus présents dans le
  running-config puis envoie `no router ospf <id>` avant d'appliquer EIGRP.

## 5. Procédure de recette sur équipement réel

1. Réinitialiser le lab à son état initial (OSPF actif, management configuré).
2. Renseigner `.env` avec un compte disposant du privilège 15.
3. `python -m src.main deploy --dry-run` : vérifier la liste et les fichiers.
4. `python -m src.main backup` : contrôler les fichiers dans `backups/`.
5. `python -m src.main run` : suivre les logs, vérifier le code de sortie 0.
6. Depuis PC1 : `ping 10.20.10.100` (et inversement).
7. `python -m src.main verify` : 50 contrôles attendus au vert.
8. En cas de problème : `python -m src.main restore --from backups/<run> --yes`.

## 6. Lab jumeau hors-ligne

`src/simulate.py` reproduit l'état initial (OSPF, ports non configurés) et
applique réellement les commandes poussées. Il permet de démontrer le pipeline
et de rejouer les tests d'intégration sans matériel. Ce n'est pas un fallback
silencieux : il faut expliciter `--simulate`.
