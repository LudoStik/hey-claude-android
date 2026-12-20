"""
Trains a personal "Hey Claude" / "Ok Claude" model in Google Colab: the openWakeWord
synthetic voices plus your own recordings, in a single notebook cell.

1. Open https://colab.research.google.com, create a new notebook.
2. Runtime > Change runtime type > T4 GPU.
3. Paste this in the cell and run it (about 1 h 15):

    from google.colab import drive
    drive.mount("/content/drive")
    !rm -rf /content/hey-claude-android
    !git clone --depth 1 -b claude/personal-wakeword https://github.com/LudoStik/hey-claude-android /content/hey-claude-android
    import os
    os.environ["HEYCLAUDE_RECORDINGS"] = "/content/drive/MyDrive/HeyClaude"
    %run /content/hey-claude-android/training/colab_personal.py

The script first runs the set-up cells (steps 1 to 4) of the openWakeWord training notebook
linked in the README, pinned to a known version, unless they already ran in this session.

Optional settings, as environment variables set before %run:
    HEYCLAUDE_PHRASES   phrases for the synthetic voices, separated by |
                        (default "hey claude|hey clode|okay claude|okay clode": the "clode" spellings
                        make the English voice sound closer to a French "Claude")
    HEYCLAUDE_SAMPLES   synthetic examples (default 10000)
    HEYCLAUDE_STEPS     training steps (default 10000)
    HEYCLAUDE_REAL_SHARE  share of your own clips among the positives (default 0.3)
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
TRAINING = REPO / "training"
RECORDINGS = Path(os.environ.get("HEYCLAUDE_RECORDINGS", "/content/drive/MyDrive/HeyClaude"))
PHRASES = [s.strip() for s in os.environ.get("HEYCLAUDE_PHRASES", "hey claude|hey clode|okay claude|okay clode").split("|") if s.strip()]
N_SAMPLES = int(os.environ.get("HEYCLAUDE_SAMPLES", "10000"))
STEPS = int(os.environ.get("HEYCLAUDE_STEPS", "10000"))
REAL_SHARE = float(os.environ.get("HEYCLAUDE_REAL_SHARE", "0.3"))
PENALTY = 1000

# Spoken by the synthetic voices as negatives. Only phrases that clearly differ from
# "hey claude" / "okay claude": near misses such as "salut claude" would make the model
# more hesitant, and reacting reliably comes first.
NEGATIVE_PHRASES = [
    "hey cloud", "hey clara", "hey google", "okay google", "close the door", "clothes",
]

MODEL = "hey_claude_perso"
PY311 = "/content/py311/bin/python"
OWW = "/content/openWakeWord"
CONTENT = Path("/content")
PREPARED = CONTENT / "prepared"
OUTPUT = CONTENT / f"model_{MODEL}"


def run(cmd: list[str], title: str):
    print(f"\n=== {title} ===", flush=True)
    env = dict(os.environ, MPLBACKEND="Agg")
    if subprocess.run(cmd, env=env).returncode != 0:
        raise RuntimeError(f"Échec : {title}. Regarde les messages au-dessus.")


# The openWakeWord notebook from the README, pinned to the commit this script was written for.
NOTEBOOK_URL = ("https://raw.githubusercontent.com/Oreozisbored/openWakeWord/"
                "7b11c8fd45ee3f486cf3fa017379be121a35baea/notebooks/automatic_model_training.ipynb")
SETUP_CELLS = [
    "Install System Packages and Set Up Python Environment",   # step 1
    "Inspect Hardware Environment",                            # step 2
    "Download Models and Checkpoints",                         # step 3
    "Download Validation and Background Audio Datasets",       # step 4 (16 GB)
]
TORCH_FIX = ('{uv} pip install --python /content/py311 --reinstall "torch==2.8.0" "torchaudio==2.8.0" '
             '--index-url https://download.pytorch.org/whl/cu126')


def py311_torch_ok() -> bool:
    return subprocess.run([PY311, "-c", "import torch, torchaudio"], capture_output=True).returncode == 0


def run_notebook_setup():
    """Runs steps 1 to 4 of the notebook in this session, so a single cell is enough."""
    if all(os.path.exists(p) for p in (PY311, "/content/piper-sample-generator/models/en-us-libritts-high.pt",
                                       "/content/openwakeword_features_ACAV100M_2000_hrs_16bit.npy",
                                       "/content/background_clips")):
        print("Étapes 1 à 4 du notebook déjà faites dans cette session.")
        return
    import json
    import urllib.request
    from IPython import get_ipython
    ip = get_ipython()
    if ip is None:
        raise RuntimeError("Lance ce script depuis Colab avec %run.")
    notebook = json.load(urllib.request.urlopen(NOTEBOOK_URL))
    cells = {}
    for cell in notebook["cells"]:
        source = "".join(cell["source"])
        for title in SETUP_CELLS:
            if cell["cell_type"] == "code" and title in source:
                cells[title] = source
    missing = [t for t in SETUP_CELLS if t not in cells]
    if missing:
        raise RuntimeError(f"Cellules introuvables dans le notebook : {missing}")
    for n, title in enumerate(SETUP_CELLS, start=1):
        print(f"\n=== Notebook, étape {n}/4 : {title} ===", flush=True)
        if not ip.run_cell(cells[title]).success:
            raise RuntimeError(f"L'étape {n} du notebook a échoué. Regarde les messages au-dessus.")
        if n == 1 and not py311_torch_ok():
            # Known issue (README): torch and torchaudio installed in mismatched versions.
            print("Correction de la version de torch (problème connu)…", flush=True)
            uv = ip.user_ns.get("UV_BIN", "uv")
            subprocess.run(TORCH_FIX.format(uv=uv), shell=True, check=True)
        if n == 3 and not py311_torch_ok():
            uv = ip.user_ns.get("UV_BIN", "uv")
            subprocess.run(TORCH_FIX.format(uv=uv), shell=True, check=True)
            if not ip.run_cell(cells[title]).success:
                raise RuntimeError("L'étape 3 du notebook a échoué après correction de torch.")


def check_environment():
    needed = {
        PY311: "étape 1 (environnement)",
        f"{OWW}/openwakeword/train.py": "étape 1 (environnement)",
        "/content/piper-sample-generator": "étape 3 (modèles)",
        "/content/openwakeword_features_ACAV100M_2000_hrs_16bit.npy": "étape 4 (données)",
        "/content/validation_set_features.npy": "étape 4 (données)",
        "/content/mit_rirs": "étape 4 (données)",
        "/content/background_clips": "étape 4 (données)",
    }
    missing = [f"  {path}  ->  {step}" for path, step in needed.items() if not os.path.exists(path)]
    if missing:
        raise RuntimeError("Il manque des éléments du notebook. Lance d'abord ses étapes 1 à 4 :\n" + "\n".join(missing))
    if not RECORDINGS.is_dir():
        raise RuntimeError(f"Dossier d'enregistrements introuvable : {RECORDINGS}\n"
                           "Copie le dossier HeyClaude du téléphone dans Google Drive (Mon Drive).")


def batch_sizes() -> tuple[int, int]:
    try:
        import torch
        if torch.cuda.is_available():
            vram = torch.cuda.get_device_properties(0).total_memory / 1024 ** 3
            return (150, 64) if vram >= 30 else (100, 32) if vram >= 15 else (50, 16)
    except Exception:
        pass
    print("ATTENTION : pas de GPU détecté. Menu Exécution > Modifier le type d'exécution > GPU T4.")
    return 50, 16


def write_config() -> Path:
    tts_batch, aug_batch = batch_sizes()
    config = {
        "model_name": MODEL,
        "target_phrase": PHRASES,
        "custom_negative_phrases": NEGATIVE_PHRASES,
        "n_samples": N_SAMPLES,
        "n_samples_val": max(500, N_SAMPLES // 10),
        "tts_batch_size": tts_batch,
        "augmentation_batch_size": aug_batch,
        "piper_sample_generator_path": "/content/piper-sample-generator",
        "output_dir": str(OUTPUT),
        "rir_paths": ["/content/mit_rirs"],
        "background_paths": ["/content/background_clips"],
        "background_paths_duplication_rate": [1],
        "false_positive_validation_data_path": "/content/validation_set_features.npy",
        "augmentation_rounds": 1,
        "feature_data_files": {
            "ACAV100M_sample": "/content/openwakeword_features_ACAV100M_2000_hrs_16bit.npy",
            # Your own speech and background noise, from prepare_data.py.
            "perso_negative": str(PREPARED / "perso_negative_features.npy"),
        },
        "batch_n_per_class": {
            "ACAV100M_sample": 1024,
            "perso_negative": 64,
            "adversarial_negative": 50,
            "positive": 50,
        },
        "model_type": "dnn",
        "layer_size": 32,
        "steps": STEPS,
        "max_negative_weight": PENALTY,
        "target_false_positives_per_hour": 0.2,
        "target_accuracy": 0.5,
        "target_recall": 0.25,
    }
    import numpy as np
    n_negative = len(np.load(PREPARED / "perso_negative_features.npy", mmap_mode="r"))
    if n_negative < 500:
        print(f"ATTENTION : seulement {n_negative} exemples négatifs personnels ; ils ne sont pas utilisés. "
              "Enregistre quelques minutes de parole et de bruit de fond.")
        del config["feature_data_files"]["perso_negative"]
        del config["batch_n_per_class"]["perso_negative"]
    path = CONTENT / f"{MODEL}.yaml"
    path.write_text(yaml.dump(config), encoding="utf-8")
    print(f"Configuration : {path}\nPhrases synthétiques : {PHRASES}")
    return path


def inject_real_clips():
    """Copies your trimmed clips into the generated positives, several times each: every copy
    gets its own random noise and reverb during augmentation, and the copies make your voice
    weigh about REAL_SHARE of the positives instead of a drop in 10 000 synthetic clips."""
    real = sorted((PREPARED / "positive_train").glob("*.wav"))
    if not real:
        raise RuntimeError("Aucun exemple « Hey Claude » utilisable après préparation.")
    copies = max(1, min(200, round(REAL_SHARE * N_SAMPLES / len(real))))
    val_copies = max(1, copies // 10)
    for sub, n in (("positive_train", copies), ("positive_test", val_copies)):
        target = OUTPUT / MODEL / sub
        for old in target.glob("real_*.wav"):
            old.unlink()
        for i, clip in enumerate(real):
            for k in range(n):
                shutil.copyfile(clip, target / f"real_{i:04d}_{k:03d}.wav")
    print(f"{len(real)} exemples réels copiés {copies} fois (entraînement) et {val_copies} fois (validation).")


def main():
    if not RECORDINGS.is_dir():
        raise RuntimeError(f"Dossier d'enregistrements introuvable : {RECORDINGS}\n"
                           "Copie le dossier HeyClaude du téléphone dans Google Drive (Mon Drive).")
    run_notebook_setup()
    check_environment()
    TRAINING.joinpath("data").mkdir(exist_ok=True)

    # prepare_data.py and evaluate.py run in Colab's own Python; they only need onnxruntime.
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "onnxruntime", "scipy", "numpy"], check=True)
    run([sys.executable, str(TRAINING / "prepare_data.py"), "--input", str(RECORDINGS), "--output", str(PREPARED)],
        "Préparation de tes enregistrements")

    config = str(write_config())
    train = f"{OWW}/openwakeword/train.py"
    # Remove copies from a previous run before counting the generated clips.
    for old in (OUTPUT / MODEL).glob("positive_*/real_*.wav"):
        old.unlink()
    run([PY311, train, "--training_config", config, "--generate_clips"], "Phase 1 : voix synthétiques")
    inject_real_clips()
    run([PY311, train, "--training_config", config, "--augment_clips", "--overwrite"],
        "Phase 2 : bruit, réverbération et calcul des caractéristiques")
    run([PY311, train, "--training_config", config, "--train_model"], "Phase 3 : entraînement")

    onnx = OUTPUT / f"{MODEL}.onnx"
    if not onnx.exists():
        raise RuntimeError(f"Modèle introuvable : {onnx}")
    final = CONTENT / f"{MODEL}.onnx"
    shutil.copyfile(onnx, final)
    digest = hashlib.sha256(final.read_bytes()).hexdigest()
    (CONTENT / f"{MODEL}.onnx.sha256").write_text(f"{digest}  {MODEL}.onnx\n")
    print(f"\nModèle : {final}\nSHA-256 : {digest}")

    report = CONTENT / f"{MODEL}_evaluation.txt"
    run([sys.executable, str(TRAINING / "evaluate.py"), "--models", str(final),
         "--positive", str(PREPARED / "eval_positive"), "--negative", str(PREPARED / "eval_negative"),
         "--report", str(report)], "Évaluation sur tes exemples de test (modèle d'origine vs nouveau)")

    try:
        from google.colab import files
        for f in (final, CONTENT / f"{MODEL}.onnx.sha256", report, PREPARED / "report.txt"):
            files.download(str(f))
    except ImportError:
        print(f"Fichiers prêts dans {CONTENT}")


main()
