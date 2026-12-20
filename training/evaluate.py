"""
Measures wake word models on your own test recordings, the way the phone would run them.

For each model and each threshold it reports:
  - detection rate: share of the "Hey Claude" test clips that would open Claude;
  - false activations per hour on the speech/noise test audio.

Usage (after prepare_data.py):
    python evaluate.py                                   # original model only
    python evaluate.py --models hey_claude_perso.onnx    # original + the new one
    python evaluate.py --positive D:\\clips --negative D:\\bruit   # any folders of WAV files
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import oww_pipeline as p  # noqa: E402

THRESHOLDS = [0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8]
LEAD_S, TAIL_S = 2.0, 1.0
COOLDOWN_CHUNKS = int(10 * p.SAMPLE_RATE / p.CHUNK)  # the app pauses 10 s after a detection


def phrase_of(name: str) -> str:
    """Which phrase a clip holds, from the note typed in the app (e.g. "ok-salon-1m")."""
    note = re.sub(r"^hey_claude(_test)?_", "", name.lower())
    if re.search(r"(^|[_-])(ok|okay)([_-]|$)", note):
        return "Ok Claude"
    if re.search(r"(^|[_-])(hey|he)([_-]|$)", note):
        return "Hey Claude"
    return "non noté"


def with_context(x: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """The phone has been listening before the phrase starts: give the detector 2 s of
    room noise first (at the clip's own noise level), and 1 s after."""
    frames = x[: len(x) // 320 * 320].astype(np.float32).reshape(-1, 320)
    floor = float(np.percentile(np.sqrt((frames ** 2).mean(axis=1)), 10)) if len(frames) else 30.0
    noise = lambda s: np.clip(rng.normal(0, max(floor, 3.0), int(s * p.SAMPLE_RATE)), -32768, 32767)
    return np.concatenate([noise(LEAD_S), x, noise(TAIL_S)]).astype(np.int16)


def main():
    here = Path(__file__).resolve().parent
    prepared = here / "data" / "prepared"
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--models", nargs="*", type=Path, default=[], help="modèles .onnx à comparer à l'original")
    ap.add_argument("--no-original", action="store_true", help="ne pas inclure le modèle d'origine")
    ap.add_argument("--positive", type=Path, default=prepared / "eval_positive")
    ap.add_argument("--negative", type=Path, default=prepared / "eval_negative")
    ap.add_argument("--report", type=Path, help="écrit aussi le résultat dans ce fichier")
    args = ap.parse_args()

    paths = ([] if args.no_original else [p.ASSETS / "hey_claude.onnx"]) + args.models
    models = [p.WakeWordModel(m) for m in paths]
    feats = p.FeatureModels()
    rng = np.random.default_rng(0)
    lines: list[str] = []

    def log(line: str = ""):
        print(line)
        lines.append(line)

    positives = sorted(args.positive.glob("*.wav")) if args.positive.is_dir() else []
    negatives = sorted(args.negative.glob("*.wav")) if args.negative.is_dir() else []
    if not positives and not negatives:
        sys.exit("Aucun fichier de test trouvé. Lance d'abord prepare_data.py.")

    # Features don't depend on the wake word model: compute them once.
    pos_emb = [p.stream_embeddings(feats, with_context(p.load_wav(f), rng)) for f in positives]
    neg_emb, neg_hours = [], 0.0
    for f in negatives:
        x = p.load_wav(f)
        neg_hours += len(x) / p.SAMPLE_RATE / 3600
        neg_emb.append(p.stream_embeddings(feats, x))

    log(f"Test : {len(positives)} exemples de ta phrase, {neg_hours * 60:.1f} min de parole/bruit.")
    if neg_hours < 0.5:
        log("(Moins de 30 min de négatifs : le nombre de faux déclenchements par heure est indicatif.)")

    for model in models:
        pos_scores = [p.window_scores(model, e) for e in pos_emb]
        neg_scores = [p.window_scores(model, e) for e in neg_emb]
        log(f"\n=== {model.path.name}")
        groups = sorted({phrase_of(f.name) for f in positives})
        split = len(groups) > 1
        log("  seuil | détectés         | faux déclenchements" + "".join(f" | {g:>10s}" for g in groups if split))
        for t in THRESHOLDS:
            found = sum(1 for s in pos_scores if p.detections(s, t))
            false = sum(len(p.detections(s, t, refractory=COOLDOWN_CHUNKS)) for s in neg_scores)
            rate = f"{100 * found / len(pos_scores):5.1f} % ({found}/{len(pos_scores)})" if pos_scores else "      -"
            per_hour = f"{false} ({false / neg_hours:.1f}/h)" if neg_hours else "-"
            row = f"  {int(t * 100):4d} % | {rate:16s} | {per_hour:19s}"
            if split:
                for g in groups:
                    mine = [s for s, f in zip(pos_scores, positives) if phrase_of(f.name) == g]
                    hit = sum(1 for s in mine if p.detections(s, t))
                    row += f" | {100 * hit / len(mine):8.0f} %"
            log(row)
        if pos_scores:
            peaks = sorted((float(s.max()), f.name) for s, f in zip(pos_scores, positives))
            log("  Exemples les moins bien reconnus (score max) :")
            for score, name in peaks[:5]:
                log(f"    {score * 100:5.1f} %  {name}")

    log("\nLecture : choisis le seuil le plus haut qui détecte encore presque tous tes exemples,")
    log("avec peu ou pas de faux déclenchements. Règle ensuite ce seuil dans l'appli.")
    if args.report:
        args.report.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
