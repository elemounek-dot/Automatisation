"""Projet DevNet Campus — automatisation du réseau Groupe-ISI.

Modules :
    inventory   chargement et validation de l'inventaire YAML
    utils       fonctions pures (rôle, parsing, configuration)
    net         connexions Netmiko et autodétection
    deploy      sauvegarde et déploiement des configurations
    verify      contrôles post-déploiement et rapport
    simulate    lab jumeau hors-ligne (démonstration / CI)
    main        interface en ligne de commande
"""

__version__ = "1.0.0"
