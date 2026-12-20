"""
Adds a trained model to the app: copies it to app/src/main/assets/models/hey_claude_perso.onnx,
computes its SHA-256 and writes the entry in ModelCatalog.kt. The original model stays.

Usage:
    python finalize_model.py path/to/hey_claude_perso.onnx
Then commit and push both files; GitHub Actions builds the APK.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import oww_pipeline as p  # noqa: E402

TARGET_NAME = "hey_claude_perso.onnx"
CATALOG = p.REPO_ROOT / "app/src/main/java/io/github/serifdrms/heyclaude/wakeword/ModelCatalog.kt"
START, END = "// PERSONAL-MODEL-START", "// PERSONAL-MODEL-END"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("model", type=Path)
    ap.add_argument("--label", default=f"Hey / Ok Claude (my voice, {datetime.date.today():%Y-%m-%d})")
    args = ap.parse_args()

    model = p.WakeWordModel(args.model)  # fails early if it isn't a (1, frames, 96) classifier
    if model.frames != 16:
        print(f"Note : le modèle attend {model.frames} vecteurs (16 d'habitude). L'appli s'adapte.")

    target = p.ASSETS / TARGET_NAME
    if args.model.resolve() != target.resolve():
        shutil.copyfile(args.model, target)
    digest = sha256(target)

    entry = f'''{START} (managed by training/finalize_model.py)
        // Trained on synthetic speech plus the owner's own recordings. CC BY-NC-SA 4.0, see NOTICE.
        WakeWordSpec(
            id = "hey_claude_perso",
            phrase = "Hey Claude / Ok Claude",
            asset = ModelAsset(
                path = "models/{TARGET_NAME}",
                sha256 = "{digest}",
            ),
            label = "{args.label}",
        ),
        {END}'''
    source = CATALOG.read_text(encoding="utf-8")
    pattern = re.compile(re.escape(START) + r".*?" + re.escape(END), re.S)
    if not pattern.search(source):
        sys.exit(f"Repères {START} / {END} introuvables dans {CATALOG}")
    CATALOG.write_text(pattern.sub(lambda _: entry, source, count=1), encoding="utf-8")

    print(f"Modèle copié : {target}")
    print(f"SHA-256      : {digest}")
    print(f"Catalogue    : {CATALOG} mis à jour")
    print("Il reste à faire : git add, commit et push (le workflow compile l'APK).")


if __name__ == "__main__":
    main()
