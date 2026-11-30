"""Changelog Agent : génère un CHANGELOG.md à partir de l'historique git local."""
import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

from openai import APIConnectionError, APIStatusError, OpenAI

# Fournis par `odin run` (manifest : llm = true). Endpoint compatible OpenAI :
# Ollama en local, OpenRouter, ou tout autre serveur compatible.
LLM_VARS = ("ODIN_LLM_BASE_URL", "ODIN_LLM_API_KEY", "ODIN_LLM_MODEL")
RETRIES = 3

SYSTEM_PROMPT = (
    "Tu rédiges des changelogs clairs et concis, en Markdown, "
    "groupés par sections : Ajouts / Corrections / Autres."
)


def load_env_file() -> None:
    """Charge un fichier .env (dossier courant, puis dossier de l'agent) sans écraser l'existant."""
    for path in (Path.cwd() / ".env", Path(__file__).resolve().parent / ".env"):
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def get_git_log(n: int) -> str:
    try:
        result = subprocess.run(
            ["git", "log", f"-{n}", "--pretty=format:%h %s (%an, %ad)", "--date=short"],
            capture_output=True,
            text=True,
            check=True,
        )
    except FileNotFoundError:
        sys.exit("Erreur : git n'est pas installé.")
    except subprocess.CalledProcessError as e:
        sys.exit(f"Erreur : ce dossier n'est pas un dépôt git valide.\n{e.stderr.strip()}")
    return result.stdout


# Affichage : étapes, réflexion du modèle (grisée) puis réponse, en direct.
# Tout part sur stderr pour garder stdout propre si l'agent est redirigé.
_TTY = sys.stderr.isatty()
DIM, BOLD, GREEN, RESET = ("\033[2m", "\033[1m", "\033[32m", "\033[0m") if _TTY else ("", "", "", "")


def step(msg: str) -> None:
    print(f"{BOLD}→{RESET} {msg}", file=sys.stderr, flush=True)


def done(msg: str) -> None:
    print(f"{GREEN}✓{RESET} {msg}", file=sys.stderr, flush=True)


def _reasoning(delta) -> str:
    """Texte de réflexion d'un chunk : `reasoning` (Ollama, OpenRouter) ou `reasoning_content`."""
    extra = getattr(delta, "model_extra", None) or {}
    return extra.get("reasoning") or extra.get("reasoning_content") or ""


def open_stream(client: OpenAI, model: str, messages: list, no_think: bool):
    """Ouvre le flux de réponse en relançant sur les erreurs temporaires (saturation, réseau)."""
    kwargs = {"stream": True, "stream_options": {"include_usage": True}}
    if no_think:
        kwargs["reasoning_effort"] = "none"
    for attempt in range(RETRIES):
        try:
            return client.chat.completions.create(model=model, messages=messages, **kwargs)
        except APIStatusError as e:
            if e.status_code not in (429, 500, 502, 503, 504) or attempt == RETRIES - 1:
                sys.exit(f"Erreur du LLM ({e.status_code}) : {e.message}")
            step(f"LLM saturé ({e.status_code}), nouvel essai dans {2 ** attempt}s…")
        except APIConnectionError as e:
            if attempt == RETRIES - 1:
                sys.exit(f"Erreur : impossible de joindre le LLM ({e}).")
            step(f"LLM injoignable, nouvel essai dans {2 ** attempt}s…")
        time.sleep(2 ** attempt)


def generate(client: OpenAI, model: str, messages: list, no_think: bool) -> tuple[str, object]:
    """Affiche la réflexion puis la réponse au fil de l'eau ; renvoie (texte, usage)."""
    start = time.time()
    step("En attente du modèle (chargement en mémoire au premier appel)…")
    text, usage, section = [], None, None
    out = sys.stderr
    for chunk in open_stream(client, model, messages, no_think):
        if chunk.usage:
            usage = chunk.usage
        if not chunk.choices:
            continue
        delta = chunk.choices[0].delta
        thought = _reasoning(delta)
        if thought:
            if section != "think":
                section = "think"
                print(f"\n{DIM}💭 Réflexion du modèle :{RESET}", file=out)
            out.write(DIM + thought + RESET)
            out.flush()
        if delta.content:
            if section != "answer":
                section = "answer"
                print(f"\n\n{BOLD}📝 Changelog :{RESET}", file=out)
            out.write(delta.content)
            out.flush()
            text.append(delta.content)
    print("\n", file=out)
    done(f"Réponse reçue en {time.time() - start:.0f}s")
    return "".join(text), usage


def main() -> None:
    parser = argparse.ArgumentParser(description="Génère un CHANGELOG.md depuis git log")
    parser.add_argument("--task", default="Génère un changelog", help="Consigne donnée au LLM")
    parser.add_argument("--commits", type=int, default=30, help="Nombre de commits à lire")
    parser.add_argument("--output", default="CHANGELOG.md", help="Fichier de sortie")
    parser.add_argument("--dry-run", action="store_true", help="Affiche le plan sans rien exécuter")
    parser.add_argument("--no-think", action="store_true",
                        help="Désactive la réflexion des modèles qui en ont une (plus rapide)")
    args = parser.parse_args()

    if args.dry_run:
        print("[dry-run] Actions prévues :")
        print(f"  - lire les {args.commits} derniers commits (git log)")
        model = os.environ.get("ODIN_LLM_MODEL", "<modèle configuré par odin>")
        print(f"  - envoyer ces commits au LLM ({model})")
        print(f"  - écrire le résultat dans {args.output}")
        return

    load_env_file()
    missing = [v for v in LLM_VARS if not os.environ.get(v)]
    if missing:
        sys.exit(
            "Erreur : LLM non configuré (" + ", ".join(missing) + " manquante(s)).\n"
            "Lancez l'agent via `odin run changelog-agent` après `odin config llm`."
        )

    model = os.environ["ODIN_LLM_MODEL"]
    step(f"Lecture des {args.commits} derniers commits…")
    log = get_git_log(args.commits)
    if not log.strip():
        sys.exit("Aucun commit trouvé.")
    done(f"{len(log.splitlines())} commits lus")

    provider = os.environ.get("ODIN_LLM_PROVIDER", "?")
    step(f"Envoi au LLM ({provider} / {model}){' sans réflexion' if args.no_think else ''}")
    client = OpenAI(base_url=os.environ["ODIN_LLM_BASE_URL"], api_key=os.environ["ODIN_LLM_API_KEY"])
    text, usage = generate(
        client,
        model,
        [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"{args.task}\n\nCommits :\n{log}"},
        ],
        args.no_think,
    )
    if not text.strip():
        sys.exit("Erreur : le modèle n'a renvoyé aucun texte.")

    with open(args.output, "w", encoding="utf-8") as f:
        f.write(text)
    tokens = usage.total_tokens if usage else "?"
    done(f"{args.output} écrit ({tokens} tokens utilisés)")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(f"\n{RESET}Interrompu.", file=sys.stderr)
        sys.exit(130)
