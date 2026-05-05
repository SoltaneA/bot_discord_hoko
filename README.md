# Bot Discord anti-spoil

Ce bot surveille un salon **#spoil** (configurable) et envoie des alertes en MP à tous les membres via la commande slash **`/spoile`**.

## Pré-requis

- Python 3.10+ (testé en 3.12)
- Un bot Discord créé sur le portail développeur

## Installation

1. Installer les dépendances:

```bash
pip install -r requirements.txt
```

2. Créer un fichier `.env` à partir de l'exemple:

- Copie `.env.example` en `.env`
- Remplis `DISCORD_TOKEN`

## Permissions / Intents Discord

Dans le **Discord Developer Portal** (page de ton bot):

- Active **Privileged Gateway Intents**:
  - **SERVER MEMBERS INTENT** (pour lister les membres et leur envoyer des MPs)

Dans ton serveur Discord, le bot doit au minimum avoir:

- Accès au salon `#spoil` (voir + lire les messages)

Note: Les MPs ne fonctionneront que pour les membres qui autorisent les messages privés venant de membres du serveur / ou du bot.

## Lancer

```bash
python bot.py
```

## Utilisation

Dans le salon spoil configuré, tape:

- `/spoile` (envoie un avertissement en MP à tous les membres)
- `/spoile message: ...` (ajoute un petit contexte)

## Configuration (via `.env`)

- `SPOIL_CHANNEL_NAME`: nom du salon (sans `#`), ex `spoil`
- `SPOIL_REGEX`: regex Python de détection (défaut: `\|\|.+?\|\|`)
- `SEND_SPOIL_CONTENT`: `true/false` (envoyer le contenu du spoil ou juste un avertissement)
- `GUILD_COOLDOWN_SECONDS`: évite d'alerter trop souvent sur un même serveur
- `DM_DELAY_SECONDS`: délai entre 2 MPs (anti-spam)
- `DM_MAX_PER_EVENT`: limite de MPs envoyés par spoiler (0 = illimité)

## Notes anti-spam

Même avec le délai, envoyer des MPs à un très grand serveur peut être lourd. Si ton serveur est grand, recommande:

- Mettre `DM_MAX_PER_EVENT` (ex: 200)
- Augmenter `DM_DELAY_SECONDS` (ex: 2.0)
- Augmenter `GUILD_COOLDOWN_SECONDS` (ex: 120)

