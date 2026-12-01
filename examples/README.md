# Exemple : ajout d'un troisième site (Thiès)

Ce dossier illustre l'extensibilité promise par le cahier des charges : **aucun
site n'est codé en dur** dans les modules Python. Pour ajouter Thiès :

1. copier `inventory-3-sites.yaml` vers `inventory.yaml` (ou fusionner le bloc
   `THS` dans l'inventaire existant) ;
2. copier `configs/R3-THS.txt` et `configs/SW5-ACC.txt` dans `configs/` ;
3. adapter le câblage réel (le lien WAN de R3 n'est pas représenté ici) ;
4. lancer `python -m src.main deploy --dry-run` puis `run`.

Le nom du routeur doit respecter `R<n>-<SITE>` et celui du switch
`SW<n>-<CORE|ACC>` ; le site (`THS`) est porté par l'inventaire. Le rôle réel
est toujours relu sur l'équipement via `find_prompt()`, jamais déduit de l'IP.

Fichiers fournis :

- `inventory-3-sites.yaml` : inventaire complet (6 équipements existants +
  R3-THS et SW5-ACC) ;
- `configs/R3-THS.txt` : passerelle VLAN 30 et EIGRP AS 100 ;
- `configs/SW5-ACC.txt` : VLAN 30, trunk et port d'accès PortFast.
