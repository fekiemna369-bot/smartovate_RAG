# Retour d'expérience : migration d'un client retail vers AWS

Projet réalisé en 2025 — client du secteur de la distribution (nom anonymisé : « Client R »).

## Contexte

Le client exploitait 120 machines virtuelles VMware dans un datacenter dont le contrat se terminait.
Objectif : migrer en 6 mois avec une interruption de service inférieure à 2 heures par application.

## Approche

- **Découverte** : AWS Application Discovery Service pendant 4 semaines pour cartographier les dépendances.
- **Stratégie** : 70 % en « rehost » avec AWS Application Migration Service (MGN), 20 % en « replatform »
  (bases Oracle vers Amazon RDS for PostgreSQL), 10 % décommissionnées.
- **Vagues** : 6 vagues de migration, de la moins critique à la plus critique.

## Difficultés rencontrées

1. **Licences Oracle** : la migration vers PostgreSQL a nécessité la réécriture de 300 procédures stockées,
   effort sous-estimé de 40 %. Leçon : réaliser un audit AWS SCT dès la phase de découverte.
2. **Bande passante** : le lien de 1 Gbit/s était saturé pendant la réplication initiale. Solution : AWS Snowball
   pour les 40 To d'archives, et limitation de bande passante MGN en journée.
3. **DNS** : des TTL trop longs (24 h) ont retardé la bascule. Leçon : réduire les TTL à 60 secondes une semaine avant chaque vague.

## Résultats

- Migration terminée en 5 mois et demi.
- Réduction des coûts d'infrastructure de 32 % après optimisation (Savings Plans, rightsizing).
- Aucune interruption supérieure à 90 minutes.
