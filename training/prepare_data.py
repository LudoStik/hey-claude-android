"""
Prepares the recordings made with the app's training recorder.

Input: the HeyClaude folder copied from the phone (Download/HeyClaude), containing
    hey_claude/        "Hey Claude", for training
    hey_claude_test/   "Hey Claude", kept aside for evaluation (optional)
    parole/            normal speech (negative)
    bruit/             background noise (negative)

Output (default training/data/prepared, ignored by git):
    positive_train/                trimmed "Hey Claude" clips, to mix with the synthetic ones
    eval_positive/                 untouched test clips, for evaluate.py
    eval_negative/                 last 20 % of each speech/noise recording, for evaluate.py
    perso_negative_features.npy    features of the other 80 %, shape (N, 16, 96), for training
    report.txt                     what was kept, what was rejected and why

Usage:
    python prepare_data.py --input "D:\\HeyClaude"
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import oww_pipeline as p  # noqa: E402

FRAME = 320                  # 20 ms
PAD = int(0.15 * p.SAMPLE_RATE)
MIN_SPEECH_S = 0.35
MAX_CLIP_S = 1.9             # openWakeWord pads clips to 2 s and cuts anything longer
CLIP_LEVEL = 32000
EVAL_SHARE = 0.2
WINDOW = 16                  # embeddings per training example (1.28 s)


def find(root: Path, folder: str) -> list[Path]:
    """Files of one category: in their folder, or anywhere if named like the app names them."""
    files = set((root / folder).glob("*.wav")) if (root / folder).is_dir() else set()
    files |= {f for f in root.rglob("*.wav") if f.name.startswith(folder + "_") and
              not (folder == "hey_claude" and f.name.startswith("hey_claude_test_"))}
    return sorted(files)


def trim(x: np.ndarray) -> tuple[np.ndarray | None, str]:
    """Cuts a clip down to the spoken phrase plus 150 ms on each side, or explains why not."""
    if np.sum(np.abs(x.astype(np.int32)) >= CLIP_LEVEL) > 16:
        return None, "saturé (trop fort ou trop près)"
    n = len(x) // FRAME
    if n < 10:
        return None, "trop court"
    frames = x[:n * FRAME].astype(np.float32).reshape(n, FRAME)
    rms = np.sqrt(np.mean(frames ** 2, axis=1)) + 1.0
    floor, top = np.percentile(rms, 10), rms.max()
    if top < floor * 3:  # under ~10 dB above the room noise
        return None, "pas de parole nette (trop loin, trop bas ou trop de bruit)"
    active = np.flatnonzero(rms > max(floor * 2.5, top * 0.06))
    start = max(0, active[0] * FRAME - PAD)
    end = min(len(x), (active[-1] + 1) * FRAME + PAD)
    speech = (active[-1] - active[0] + 1) * FRAME / p.SAMPLE_RATE
    if speech < MIN_SPEECH_S:
        return None, f"parole trop courte ({speech:.2f} s)"
    if (end - start) / p.SAMPLE_RATE > MAX_CLIP_S:
        return None, f"trop long ({(end - start) / p.SAMPLE_RATE:.1f} s) : autre bruit ou parole autour ?"
    return x[start:end], f"{(end - start) / p.SAMPLE_RATE:.2f} s"


def negative_features(models: p.FeatureModels, x: np.ndarray, stride: int = 2) -> np.ndarray:
    """(N, 16, 96) training windows from a long recording, 60 s at a time."""
    seg, out = 60 * p.SAMPLE_RATE, []
    for s in range(0, len(x), seg):
        part = x[s:s + seg + 2 * p.SAMPLE_RATE]  # small overlap so no window is lost at the seams
        if len(part) < 2 * p.SAMPLE_RATE:
            break
        emb = p.embed_audio(models, part)
        out += [emb[i:i + WINDOW] for i in range(0, len(emb) - WINDOW + 1, stride)]
    return np.stack(out).astype(np.float32) if out else np.zeros((0, WINDOW, p.EMBEDDING_SIZE), np.float32)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", required=True, type=Path, help="dossier HeyClaude copié depuis le téléphone")
    ap.add_argument("--output", type=Path, default=Path(__file__).resolve().parent / "data" / "prepared")
    args = ap.parse_args()

    out: Path = args.output
    for sub in ("positive_train", "eval_positive", "eval_negative"):
        shutil.rmtree(out / sub, ignore_errors=True)
        (out / sub).mkdir(parents=True)
    report: list[str] = []

    def log(line: str = ""):
        print(line)
        report.append(line)

    train, test = find(args.input, "hey_claude"), find(args.input, "hey_claude_test")
    if not train:
        sys.exit(f"Aucun fichier dans {args.input / 'hey_claude'} : vérifie le chemin.")
    if not test:
        # No dedicated test take: keep one clip in five aside.
        test = train[4::5]
        train = [f for f in train if f not in test]
        log(f"Pas de dossier hey_claude_test : {len(test)} exemples (1 sur 5) mis de côté pour le test.")

    log(f"\n== « Hey Claude » pour l'entraînement : {len(train)} fichiers")
    kept = 0
    for f in train:
        clip, why = trim(p.load_wav(f))
        if clip is None:
            log(f"  rejeté  {f.name} : {why}")
            continue
        p.save_wav(out / "positive_train" / f.name, clip)
        kept += 1
    log(f"  gardés : {kept}")

    log(f"\n== « Hey Claude » pour le test : {len(test)} fichiers (non découpés, jamais entraînés)")
    for f in test:
        p.save_wav(out / "eval_positive" / f.name, p.load_wav(f))

    models = p.FeatureModels()
    negatives = find(args.input, "parole") + find(args.input, "bruit")
    log(f"\n== Exemples négatifs : {len(negatives)} fichiers")
    feats, train_s, eval_s = [], 0.0, 0.0
    for f in negatives:
        x = p.load_wav(f)
        dur = len(x) / p.SAMPLE_RATE
        cut = int(len(x) * (1 - EVAL_SHARE)) if dur >= 10 else len(x)
        if cut < len(x):
            p.save_wav(out / "eval_negative" / f.name, x[cut:])
            eval_s += (len(x) - cut) / p.SAMPLE_RATE
        feats.append(negative_features(models, x[:cut]))
        train_s += cut / p.SAMPLE_RATE
        log(f"  {f.name} : {dur / 60:.1f} min")
    features = np.concatenate(feats) if feats else np.zeros((0, WINDOW, p.EMBEDDING_SIZE), np.float32)
    np.save(out / "perso_negative_features.npy", features)
    log(f"  entraînement : {train_s / 60:.1f} min -> {len(features)} exemples ; test : {eval_s / 60:.1f} min")

    log("\n== Bilan")
    if kept < 50:
        log(f"  ATTENTION : seulement {kept} « Hey Claude » utilisables. Vise 100 pour un modèle fiable.")
    if len(test) < 10:
        log("  ATTENTION : moins de 10 exemples de test, la mesure sera approximative.")
    if train_s < 5 * 60:
        log("  ATTENTION : moins de 5 minutes de négatifs. Ajoute de la parole et du bruit de fond.")
    log(f"  Résultat dans : {out}")
    (out / "report.txt").write_text("\n".join(report), encoding="utf-8")


if __name__ == "__main__":
    main()
