# Procédure de gestion des incidents clients

Version 2.1 — Équipe Cloud Operations

## 1. Niveaux de priorité

| Priorité | Définition | Délai de prise en charge | Délai de résolution cible |
| --- | --- | --- | --- |
| P1 | Production du client indisponible | 15 minutes | 4 heures |
| P2 | Fonctionnalité majeure dégradée | 1 heure | 1 jour ouvré |
| P3 | Problème mineur, contournement possible | 4 heures | 5 jours ouvrés |
| P4 | Demande d'information | 1 jour ouvré | Selon planning |

## 2. Gestion d'un incident P1

1. Le consultant d'astreinte accuse réception dans le canal Slack `#incidents` en moins de 15 minutes.
2. Il ouvre un ticket Jira dans le projet `OPS` avec le label `P1` et y joint les premiers éléments (alarmes CloudWatch, heure de début, périmètre).
3. Il prévient le responsable de compte du client par téléphone.
4. Une cellule de crise est ouverte sur Google Meet si l'incident n'est pas résolu au bout de 30 minutes.
5. Un point d'avancement est envoyé au client toutes les 30 minutes jusqu'à la résolution.

## 3. Astreinte

L'astreinte est assurée par roulement hebdomadaire, du lundi 9 h au lundi suivant 9 h.
Le planning est publié dans Confluence, page « Planning astreinte ».
L'astreinte est indemnisée selon l'accord d'entreprise (forfait hebdomadaire + heures d'intervention).

## 4. Post-mortem

Tout incident P1 ou P2 donne lieu à un post-mortem sans recherche de coupable (« blameless »)
rédigé sous 5 jours ouvrés. Il contient : chronologie, cause racine, impact, actions correctives
avec un responsable et une date.
