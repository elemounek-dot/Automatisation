# Projet DevNet Campus — automatisation d'un réseau multi-sites

Projet de fin de cours **Cisco DevNet** : outil Python/Netmiko qui industrialise la
mise en service d'un campus Groupe-ISI réparti sur deux agences (Dakar et
Abidjan), avec migration d'OSPF vers EIGRP, durcissement Spanning Tree et
vérification automatique de l'état final.

Le dépôt contient le code, les configurations par équipement, les tests, le
rapport technique (`rapport/rapport_projet.pdf`) et l'historique Git.

---

## 1. Objectifs couverts

| Exigence du cahier des charges | Implémentation |
|---|---|
| Inventaire 100 % externalisé, aucune saisie interactive | `inventory.yaml` + `src/inventory.py` (validé, testé) |
| `device_type` déterminé par `SSHDetect` | `src/net.py::open_session` (aucun type codé en dur) |
| Rôle déduit du hostname réel, jamais de l'IP | `find_prompt()` → `src/utils.py::detect_role` |
| Sauvegarde du `running-config` avant modification | `backups/<horodatage>/<HOSTNAME>.cfg` |
| Fichier de configuration externe par équipement | `configs/<HOSTNAME>.txt` |
| Migration OSPF → EIGRP | suppression dynamique des processus OSPF puis EIGRP AS 100 |
| PortFast uniquement sur les ports d'accès | `configs/SW*.txt` + contrôle anti-régression |
| `save_config()` après application | `src/deploy.py` |
| Isolation des erreurs par équipement | `Deployer.process` + rapport par équipement |
| Logs console + fichier horodaté | `src/logging_setup.py` |
| Aucun secret versionné | variables d'environnement / `.env` ignoré |
| Tests automatisés | 51 tests `pytest` (dont intégration sur lab jumeau) |

---

## 2. Topologie et plan d'adressage

```text
        Agence de Dakar (DKR)                     Agence d'Abidjan (ABJ)
 ┌─────────────────────────────┐           ┌─────────────────────────────┐
 │  PC1 10.10.10.100/24        │           │  PC2 10.20.10.100/24        │
 │        │                    │           │        │                    │
 │   SW3-ACC (VLAN 10)         │           │   SW4-ACC (VLAN 20)         │
 │        │ Gi1/0 trunk        │           │        │ Gi1/0 trunk        │
 │   SW1-CORE                  │           │   SW2-CORE                  │
 │        │ Gi1/0 trunk        │           │        │ Gi1/0 trunk        │
 │   R1-DKR Gi0/2.10 ──────────┼── Gi0/1 ──┼── Gi0/1 ── Gi0/2.20 R2-ABJ  │
 │        10.10.10.1/24        │ 192.168.20.0/24 │       10.20.10.1/24   │
 └─────────────────────────────┘           └─────────────────────────────┘
   Management 192.168.10.0/24 (hors périmètre de l'outil)
```

| Équipement | Rôle | Adresse de management | Site |
|---|---|---|---|
| R1-DKR | routeur de bordure | 192.168.10.1 | DKR |
| R2-ABJ | routeur de bordure | 192.168.10.2 | ABJ |
| SW1-CORE | switch de cœur | 192.168.10.11 | DKR |
| SW2-CORE | switch de cœur | 192.168.10.12 | ABJ |
| SW3-ACC | switch d'accès | 192.168.10.13 | DKR |
| SW4-ACC | switch d'accès | 192.168.10.14 | ABJ |

**Plan VLAN / routage**

- VLAN 10 `DAKAR-ADMIN` : 10.10.10.0/24, passerelle R1-DKR `Gi0/2.10`.
- VLAN 20 `ABIDJAN-ADMIN` : 10.20.10.0/24, passerelle R2-ABJ `Gi0/2.20`.
- Lien inter-agences : 192.168.20.0/24 (R1 `Gi0/1` ↔ R2 `Gi0/1`).
- EIGRP AS 100, `no auto-summary`, interfaces LAN en `passive-interface`.
- Le management (192.168.10.0/24), les comptes locaux et SSH sont **déjà en
  place** dans le lab et volontairement absents des configurations poussées.

Un schéma exportable se trouve dans `docs/topologie.png` et le détail dans
`docs/topologie.md`.

---

## 3. Installation

Prérequis : Python 3.11+ (testé avec Python 3.14), accès SSH aux équipements.

```powershell
cd projet-devnet-campus
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
# éditer .env avec les identifiants du lab
```

`.env.example` contient les trois variables attendues :

```ini
NET_USERNAME=admin
NET_PASSWORD=CHANGEZ_MOI
NET_SECRET=CHANGEZ_MOI
```

En production, ces variables sont injectées par un coffre-fort de secrets ou
par la CI (jamais commitées). `src/inventory.py` refuse tout identifiant en
clair dans `inventory.yaml`.

---

## 4. Utilisation

Toutes les commandes s'exécutent depuis la racine du dépôt.

```powershell
# 1. Validation de l'inventaire sans connexion (aucune commande envoyée)
python -m src.main deploy --dry-run

# 2. Sauvegarde seule des running-config
python -m src.main backup

# 3. Déploiement complet : sauvegarde -> migration -> application -> save
python -m src.main deploy

# 4. Pipeline complet + vérifications et rapports
python -m src.main run

# 5. Vérifications seules (audit d'un lab existant)
python -m src.main verify

# 6. Restauration best-effort d'une sauvegarde (confirmation obligatoire)
python -m src.main restore --from backups/20261201-101500 --yes

# 7. Démonstration hors-ligne, sans équipement (lab jumeau)
python -m src.main run --simulate

# 8. Test de robustesse : un équipement injoignable, les autres continuent
python -m src.main run --simulate --simulate-fail SW3-ACC
```

Options utiles (communes aux sous-commandes) :

- `--only R1-DKR,SW3-ACC`, `--only DKR`, `--only router` : filtre par nom, site
  ou rôle attendu (répétable).
- `--inventory`, `--config-dir`, `--backup-dir`, `--log-dir`, `--report-dir` :
  chemins personnalisés.
- `--log-level DEBUG` : trace détaillée des commandes.
- `--simulate` : lab jumeau hors-ligne (aucun paquet réseau émis).

Codes de sortie : `0` succès, `1` échec partiel ou total, `2` inventaire/usage
invalide, `130` interruption.

### Ce que fait `run`

1. Charge et valide `inventory.yaml`, résout les identifiants depuis
   l'environnement.
2. Pour chaque équipement, **isolément** :
   - ouvre une session SSH après autodétection `SSHDetect` ;
   - lit le hostname réel (`find_prompt`) et en déduit le rôle ;
   - vérifie la cohérence identité/rôle avec l'inventaire (sinon abandon de cet
     équipement seulement) ;
   - sauvegarde le `running-config` dans `backups/<run>/<HOSTNAME>.cfg` ;
   - retire les processus OSPF détectés (`no router ospf <id>`) ;
   - pousse `configs/<HOSTNAME>.txt` et détecte toute erreur IOS (`% Invalid
     input`, etc.) ;
   - exécute `save_config()`.
3. Vérifie VLAN, trunks sans PortFast, ports d'accès avec PortFast, interfaces,
   voisins/routes EIGRP et pings inter-sites.
4. Écrit `reports/deploiement_<run>.{json,md}` et
   `reports/verification_<run>.{json,md}`, plus un log horodaté dans `logs/`.

---

## 5. Structure du dépôt

```text
projet-devnet-campus/
├── README.md
├── requirements.txt
├── .env.example            # modèle, sans secret réel
├── .gitignore
├── inventory.yaml          # source de vérité (équipements, attentes)
├── configs/                # une configuration par hostname réel
│   ├── R1-DKR.txt
│   ├── R2-ABJ.txt
│   ├── SW1-CORE.txt
│   ├── SW2-CORE.txt
│   ├── SW3-ACC.txt
│   └── SW4-ACC.txt
├── src/
│   ├── main.py             # CLI (run/deploy/backup/verify/restore)
│   ├── inventory.py        # chargement + validation de l'inventaire
│   ├── utils.py            # rôle, parsing, .env, horodatage (pur)
│   ├── net.py              # SSHDetect, connexion, backup, push, restore
│   ├── deploy.py           # orchestration isolée par équipement
│   ├── verify.py           # parseurs + contrôles post-déploiement
│   ├── simulate.py         # lab jumeau hors-ligne (démo/CI)
│   └── logging_setup.py    # logs console + fichier
├── tests/                  # 51 tests pytest
├── docs/                   # topologie, résultats de démonstration
├── examples/               # extension 3e site (Thiès)
├── scripts/                # démonstration PowerShell
├── rapport/                # rapport technique .docx + .pdf
├── backups/                # généré, ignoré par Git
├── logs/                   # généré, ignoré par Git
└── reports/                # généré, ignoré par Git
```

---

## 6. Inventaire

Extrait commenté :

```yaml
credentials:
  username_env: NET_USERNAME     # noms de variables, jamais les valeurs
  password_env: NET_PASSWORD
  secret_env: NET_SECRET

checks:
  eigrp:
    as: 100
    expected_neighbors: 1
  pings:
    - label: PC1 (Dakar) vers PC2 (Abidjan)
      from: R1-DKR
      source: 10.10.10.1
      target: 10.20.10.100
      repeat: 5

devices:
  - name: R1-DKR
    host: 192.168.10.1
    site: DKR
    expected_role: router        # garde-fou, comparé au rôle réel
    verify:
      eigrp: true
      eigrp_as: 100
      expected_routes: [10.20.10.0/24]
      interfaces: [GigabitEthernet0/1, GigabitEthernet0/2, GigabitEthernet0/2.10]
```

Le validateur refuse : doublons de nom/IP, IP invalide, rôle inconnu, secret en
clair, absence de `devices`, credentials manquants. Un troisième site
(Thiès) est fourni dans `examples/` : aucun site n'est codé en dur.

---

## 7. Tests et résultats

```powershell
python -m pytest -q
```

Résultat de référence (Python 3.14.6, Netmiko 4.7.0) :

```text
51 passed
```

Les tests couvrent notamment :

- détection de rôle depuis un hostname/prompt brut, y compris cas invalides ;
- validation de l'inventaire (secrets, doublons, rôles, filtre `--only`) ;
- parseurs IOS (`show ip interface brief`, `show vlan brief`, voisins EIGRP,
  ping) et extraction de stanzas ;
- pipeline complet sur le lab jumeau : backup, suppression OSPF, EIGRP,
  save, vérification ;
- isolation : équipement injoignable, identité incohérente, fichier de config
  manquant ;
- anti-régression : PortFast détecté sur un trunk → échec du contrôle ;
- CLI : dry-run sans connexion, simulation, filtre, codes de sortie.

Démonstration hors-ligne :

```text
Déploiement : 6/6 OK
Vérification : SUCCÈS — contrôles 50/50 OK
```

Les rapports complets de cette exécution sont archivés dans
`docs/resultats-simulation.md`.

---

## 8. Sécurité et exploitation

- Aucun mot de passe dans Git : `.env` ignoré, seuls les **noms** de variables
  figurent dans l'inventaire ; le parseur refuse un `password` en clair.
- Les backups peuvent contenir des secrets (types 7) : `backups/` est ignoré.
- Les commandes sont envoyées telles quelles ; toute sortie contenant un motif
  d'erreur IOS annule l'étape et marque l'équipement en échec.
- La restauration est volontairement *best-effort* : elle filtre les lignes
  générées (`version`, `boot-start-marker`, `end`…) mais ne peut pas restaurer
  les secrets chiffrés d'une autre plateforme. Elle exige `--yes`.
- Les logs sont horodatés et conservés pour l'audit ; les rapports JSON sont
  exploitables par une CI.

## 9. Limites connues

- Le lab physique n'était pas disponible pendant le développement : le chemin
  Netmiko est couvert par des tests unitaires et un lab jumeau, pas par une
  exécution réelle. La procédure de recette sur équipement est décrite dans le
  rapport.
- La simulation reproduit les sorties IOS utiles au projet, pas un IOS complet.
- Le management, les comptes et SSH sont supposés préexistants (hors
  périmètre) ; l'outil ne les modifie pas.
- Le rôle repose sur la convention de nommage `R<n>-<SITE>` /
  `SW<n>-<CORE|ACC>` ; un hostname hors convention est refusé pour cet
  équipement.

## 10. Rapport et soutenance

- Rapport technique : `rapport/rapport_projet.pdf` (source
  `rapport/rapport_projet.docx`), 5–8 pages.
- Le rapport détaille l'architecture, les choix, les extraits de code, les
  résultats de tests, les difficultés et les perspectives.
