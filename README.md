# Changelog Agent

Agent IA qui lit l'historique git d'un dépôt **local** et génère un `CHANGELOG.md` propre avec le LLM configuré dans Odin (Ollama en local ou OpenRouter).

## Prérequis
- Python 3.10+ (ou Docker)
- git
- Un LLM configuré dans Odin : `odin config llm` (Ollama local gratuit, ou clé OpenRouter)

## Utilisation avec Odin
```bash
odin run changelog-agent --commits 10
```

## Utilisation sans Odin
Définir un endpoint compatible OpenAI (ici Ollama local), en variables d'environnement ou dans un `.env` :
```bash
pip install -r requirements.txt
export ODIN_LLM_BASE_URL=http://localhost:11434/v1 ODIN_LLM_API_KEY=ollama ODIN_LLM_MODEL=qwen3:8b
python agent.py --dry-run
python agent.py --commits 10 [Optional] >> --task "Changelog en anglais"
```

## Options
| Option | Défaut | Rôle |
|---|---|---|
| `--task` | "Génère un changelog" | Consigne donnée au LLM |
| `--commits` | 30 | Nombre de commits lus |
| `--output` | CHANGELOG.md | Fichier généré |
| `--dry-run` | - | Affiche le plan sans rien exécuter |
| `--no-think` | - | Désactive la réflexion du modèle (ex. qwen3) : 2× plus rapide |

## Permissions demandées
- `internet` : appel au LLM (inutile avec Ollama en local)
- `read_files` : lecture du dépôt git
- `write_files` : écriture du CHANGELOG.md
- `execute_code` : exécution de `git log`

## Exemples de tâches
- "Changelog en anglais"
- "Résume uniquement les corrections de bugs"
- "Ton formel, pour une release note client"
