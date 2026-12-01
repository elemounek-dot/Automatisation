# Résultats de la démonstration hors-ligne

Exécution de référence du 1er décembre 2026, sur le lab jumeau (`--simulate`),
sans aucun équipement physique.

```text
python -m pytest -q
51 passed

python -m src.main run --simulate
Déploiement : 6/6 OK
Vérification : SUCCÈS — contrôles 50/50 OK
```

## Déploiement

| Équipement | IP | Rôle détecté | Type SSH | Résultat |
|---|---|---|---|---|
| R1-DKR | 192.168.10.1 | router | cisco_ios [simulé] | OK |
| SW1-CORE | 192.168.10.11 | switch_core | cisco_ios [simulé] | OK |
| SW3-ACC | 192.168.10.13 | switch_access | cisco_ios [simulé] | OK |
| R2-ABJ | 192.168.10.2 | router | cisco_ios [simulé] | OK |
| SW2-CORE | 192.168.10.12 | switch_core | cisco_ios [simulé] | OK |
| SW4-ACC | 192.168.10.14 | switch_access | cisco_ios [simulé] | OK |

Sauvegardes produites : `backups/20261201-215240/<HOSTNAME>.cfg` (six fichiers).

## Vérification (extraits)

| Équipement | Contrôle | Résultat |
|---|---|---|
| R1-DKR | OSPF désactivé | OK — aucun processus OSPF |
| R1-DKR | EIGRP configuré (AS 100) | OK |
| R1-DKR | voisin EIGRP 192.168.20.2 | OK |
| R1-DKR | route 10.20.10.0/24 apprise | OK |
| R1-DKR | ping PC1 → PC2 (source 10.10.10.1) | OK — 100 % |
| R2-ABJ | voisin EIGRP 192.168.20.1 | OK |
| R2-ABJ | route 10.10.10.0/24 apprise | OK |
| R2-ABJ | ping PC2 → PC1 (source 10.20.10.1) | OK — 100 % |
| SW1-CORE | VLAN 10 présent | OK |
| SW1-CORE | trunks Gi1/0 et Gi1/1 sans PortFast | OK |
| SW1-CORE | accès Gi0/1, VLAN 10, PortFast | OK |
| SW3-ACC | trunk Gi1/0 sans PortFast | OK |
| SW3-ACC | accès Gi0/1 (PC1), VLAN 10, PortFast | OK |
| SW2-CORE / SW4-ACC | contrôles VLAN 20 et PortFast | OK |

## Test de robustesse

```text
python -m src.main run --simulate --simulate-fail SW3-ACC
Déploiement : 5/6 OK
ÉCHEC SW3-ACC [connexion] : équipement injoignable (simulation)
```

Les cinq autres équipements sont traités et vérifiés ; le code de sortie vaut
`1`, conformément à la stratégie d'isolation par équipement.

## Rapport complet

Les fichiers complets de cette exécution sont générés dans `reports/` :

- `deploiement_20261201-215240.json` / `.md` ;
- `verification_20261201-215240.json` / `.md`.

Ils sont volontairement ignorés par Git (artefacts d'exécution) ; ce document
en conserve la synthèse versionnée.
