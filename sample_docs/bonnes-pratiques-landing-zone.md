# Bonnes pratiques : Landing Zone AWS multi-comptes

Document de référence technique — Practice Architecture

## Organisation des comptes

Nous recommandons à nos clients une structure AWS Organizations avec au minimum les unités organisationnelles suivantes :

- **Security** : compte Log Archive (centralisation CloudTrail et Config) et compte Audit (GuardDuty, Security Hub administrateurs délégués).
- **Infrastructure** : compte Network (Transit Gateway, inspection) et compte Shared Services.
- **Workloads** : un compte par application et par environnement (dev, staging, prod).
- **Sandbox** : comptes d'expérimentation avec budget plafonné.

La Landing Zone est déployée avec AWS Control Tower, complété par des personnalisations en Terraform.

## Garde-fous (SCP) systématiques

1. Interdire la désactivation de CloudTrail, GuardDuty et AWS Config.
2. Restreindre les régions autorisées (par exemple eu-west-3 et eu-west-1 pour les clients soumis au RGPD).
3. Interdire la création d'utilisateurs IAM avec clés d'accès dans les comptes Workloads.
4. Interdire de rendre publics les buckets S3 (Block Public Access au niveau du compte).

## Réseau

- Plan d'adressage IP centralisé, sans chevauchement entre comptes (IPAM).
- Sorties Internet centralisées via le compte Network avec AWS Network Firewall.
- Résolution DNS hybride via Route 53 Resolver endpoints.

## Coûts

Activer Cost Explorer, les budgets AWS avec alertes à 80 % et 100 %, et une politique de tags obligatoires :
`Project`, `Environment`, `Owner`, `CostCenter`.
