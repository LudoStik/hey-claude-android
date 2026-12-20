# Entraîner « Hey Claude » sur ta voix

Ce dossier contient tout ce qu'il faut pour passer de tes enregistrements à un modèle intégré dans l'appli :

| Fichier | Rôle | Où le lancer |
|---|---|---|
| `colab_personal.py` | entraînement complet (voix synthétiques + tes enregistrements) | Google Colab |
| `prepare_data.py` | découpe tes « Hey Claude », trie les fichiers, calcule les exemples négatifs | Colab (automatique) ou ton PC |
| `evaluate.py` | mesure un ou plusieurs modèles sur tes exemples de test, comme le téléphone | Colab (automatique) ou ton PC |
| `finalize_model.py` | copie le modèle dans l'appli et inscrit son empreinte SHA-256 | ton PC (ou demande-le à Claude) |
| `oww_pipeline.py` | le calcul audio d'openWakeWord, identique à celui de l'appli | utilisé par les autres scripts |

Tes enregistrements vont dans `training/data/`, que git **ignore** : ta voix ne part jamais sur GitHub (ton dépôt est public).

---

## Ce qu'il faut savoir avant de commencer

- **Le modèle reconnaît une phrase, pas une personne.** S'entraîner sur ta voix le rend bien meilleur *pour toi* (accent, timbre, ton micro), mais il ne refusera pas de façon fiable quelqu'un d'autre qui dit la même chose. Et si toi-même tu dis « Hé Claude » à ton collègue, il se déclenchera. Si ça gêne au quotidien, la vraie solution est une phrase que tu n'emploies pas au bureau : « Ok Claude », par exemple, que personne ne dit à ton collègue.
- **Deux phrases : « Hey Claude » et « Ok Claude ».** Le modèle apprend les deux. Enregistre-les à peu près autant l'une que l'autre, et note toujours la phrase dans le champ « Phrase, lieu, distance » (`hey-…` ou `ok-…`) : l'évaluation donnera alors un score par phrase.
- **Une seule voix, c'est risqué si on ne fait que ça** : le modèle apprendrait par cœur tes 100 enregistrements et raterait le 101e prononcé un peu autrement. C'est pour ça que le script garde les milliers de voix synthétiques et ajoute tes enregistrements par-dessus (environ 30 % des exemples positifs), chacun rejoué plusieurs fois avec du bruit et de la réverbération différents.
- **Le modèle d'origine reste dans l'appli.** Tu peux revenir dessus à tout moment dans « Modèle du mot de réveil ».

---

## 1. Enregistrer (sur le téléphone)

Dans l'appli : **Entraîner sur ma voix → Enregistrer des exemples**.

Les fichiers sont des WAV 16 kHz mono, rangés dans `Téléchargements/HeyClaude/` en quatre dossiers.

### « Hey / Ok Claude » (entraînement) : environ 100 par phrase, en 3 séances

**Une seule phrase par série**, et note-la au début du champ « Phrase, lieu, distance » : `hey-salon-1m`, `ok-cuisine-3m`… Les noms de fichiers ne permettent pas de deviner la phrase autrement.

Appuie sur **Démarrer la série** : bip, tu dis ta phrase une fois, et ça recommence toutes les 4-5 secondes. Pose le téléphone et éloigne-toi.

Varie au maximum, c'est ce qui compte le plus :
- **distances** : 30 cm, 1 m, 2-3 m, l'autre bout de la pièce ;
- **lieux** : salon, cuisine, bureau, voiture… (le champ « Lieu ou distance » se retrouve dans le nom du fichier, pratique pour s'y retrouver) ;
- **façons de dire** : normal, vite, lentement, fatigué, en souriant, plus fort, plus doux, « Hey Claude » et « Hé Claude » si tu dis les deux ;
- **moments** : au moins 2 ou 3 jours différents (la voix change d'un jour à l'autre).

Une prise ratée (toux, bruit, tu as parlé trop tard) : **Supprimer le dernier fichier**.

### « Hey / Ok Claude » (test) : environ 20 par phrase, un autre jour

Ces exemples ne servent **jamais** à l'entraînement : ils permettent de mesurer honnêtement si le modèle te reconnaît. Varie les conditions comme ci-dessus.

### Parole normale : 5 à 10 minutes au total

Parle naturellement, lis un article à voix haute, téléphone. Glisse des phrases avec « Claude » sans « hey » (« Claude, tu as vu le mail ? », « j'ai vu Claude ce matin »). C'est ce qui apprend au modèle à ne pas réagir au prénom seul.

### Bruit de fond : 5 à 10 minutes au total

Télé, radio, musique, cuisine, voiture, open space. Plusieurs prises de 1 à 3 minutes valent mieux qu'une longue.

> N'enregistre pas d'autres personnes sans leur accord (ton collègue Claude compris).

---

## 2. Récupérer les fichiers

1. Branche le téléphone au PC en USB (choisis « Transfert de fichiers » sur le téléphone).
2. Dans l'Explorateur Windows : `Galaxy S24+ → Phone → Download → HeyClaude`. Copie tout le dossier `HeyClaude`.
3. Dépose ce dossier `HeyClaude` dans **Google Drive → Mon Drive** (glisser-déposer sur drive.google.com).

---

## 3. Entraîner dans Google Colab (environ 1 h)

Pourquoi Colab plutôt que ton PC : le notebook d'openWakeWord ne fonctionne que sous Linux et télécharge 16 Go de données. Sur Windows il faudrait installer WSL2 et CUDA, pour un résultat pas plus rapide que la carte graphique T4 gratuite de Colab.

1. Ouvre le notebook indiqué dans le README principal :
   https://colab.research.google.com/github/Oreozisbored/openWakeWord/blob/modernize-training-notebook/notebooks/automatic_model_training.ipynb
2. **Exécution → Modifier le type d'exécution → GPU T4**.
3. Lance **une par une** les étapes **1, 2, 3 et 4** (bouton ▶ de chaque cellule ; l'étape 4 télécharge 16 Go, compte 10-15 min).
   - Si l'étape 3 échoue avec `undefined symbol: torch_exception_get_what_without_backtrace`, ajoute la cellule décrite dans le README principal (section *Training your own wake word*), puis relance l'étape 3.
4. *(Facultatif mais conseillé)* Étape 6 : remplace la phrase par `hey clode`, puis `okay clode`, et écoute. Ce sont des orthographes « à l'anglaise » qui font prononcer la voix synthétique (anglaise) plus près d'un « Claude » à la française. Par défaut, le script utilise `hey claude`, `hey clode`, `okay claude` et `okay clode`.
5. **Ne lance pas** les étapes 5, 7, 8, 9. À la place, ajoute une cellule (bouton **+ Code**) et colle :

   ```python
   from google.colab import drive
   drive.mount("/content/drive")
   !rm -rf /content/hey-claude-android
   !git clone --depth 1 https://github.com/LudoStik/hey-claude-android /content/hey-claude-android
   import os
   os.environ["HEYCLAUDE_RECORDINGS"] = "/content/drive/MyDrive/HeyClaude"
   # os.environ["HEYCLAUDE_PHRASES"] = "hey claude|okay claude"   # pour changer les phrases des voix synthétiques
   %run /content/hey-claude-android/training/colab_personal.py
   ```

   Colab demande l'accès à ton Drive : accepte (c'est Colab qui lit ton Drive, pas l'appli).
6. Compte 40 à 60 minutes. À la fin, le navigateur télécharge quatre fichiers :
   - `hey_claude_perso.onnx` : le modèle ;
   - `hey_claude_perso.onnx.sha256` : son empreinte ;
   - `hey_claude_perso_evaluation.txt` : la comparaison ancien / nouveau modèle sur tes exemples de test ;
   - `report.txt` : ce qui a été gardé ou rejeté dans tes enregistrements.

> Si la cellule clone le dépôt alors que ces scripts ne sont pas encore sur la branche `main`, ajoute `-b claude/personal-wakeword` après `--depth 1`.

---

## 4. Lire l'évaluation

Exemple de ce que tu verras :

```
=== hey_claude_perso.onnx
  seuil | détectés         | faux déclenchements
    30 % |  95.0 % (19/20)  | 1 (3.0/h)
    50 % |  90.0 % (18/20)  | 0 (0.0/h)
```

- **détectés** : la part de tes « Hey Claude » de test qui auraient ouvert Claude ;
- **faux déclenchements** : combien de fois l'appli se serait déclenchée pendant ta parole et ton bruit de fond de test.

Choisis le seuil le plus haut qui détecte encore presque tout, avec peu ou pas de faux déclenchements, puis règle-le dans l'appli. Avec moins de 30 minutes de négatifs, le chiffre « par heure » n'est qu'indicatif : le vrai test, c'est une journée d'utilisation.

---

## 5. Mettre le modèle dans l'appli

**Le plus simple** : sur github.com, dans ton dépôt, va dans `training/`, **Add file → Upload files**, dépose `hey_claude_perso.onnx`, et demande à Claude de finir l'intégration.

**Ou toi-même**, avec Python et git sur ton PC :

```powershell
python training\finalize_model.py C:\chemin\vers\hey_claude_perso.onnx
git add app/src/main/assets/models/hey_claude_perso.onnx app/src/main/java/io/github/serifdrms/heyclaude/wakeword/ModelCatalog.kt
git commit -m "Add personal wake word model"
git push
```

Le script copie le modèle dans `app/src/main/assets/models/`, calcule son SHA-256 et l'inscrit dans `ModelCatalog.kt`. L'appli refuse de charger un modèle dont l'empreinte ne correspond pas. GitHub Actions recompile l'APK ; dans l'appli, choisis le nouveau modèle dans « Modèle du mot de réveil ».

---

## 6. Améliorer ensuite

- **Il rate des « Hey Claude »** dans une situation (loin, cuisine, voix fatiguée) : enregistre 20-30 exemples de plus dans cette situation et relance l'entraînement.
- **Il se déclenche tout seul** (télé, une réunion…) : enregistre quelques minutes de cette situation en « Parole normale » ou « Bruit de fond » et relance.
- Garde toujours tes exemples de test à part, pour comparer les versions entre elles.

---

## Sur ton PC, sans Colab (facultatif)

Préparer et évaluer marche aussi sous Windows, sans carte graphique. C'est utile pour mesurer le **modèle d'origine** sur ta voix avant tout entraînement :

```powershell
winget install Python.Python.3.12
cd C:\chemin\vers\hey-claude-android\training
python -m pip install -r requirements.txt
python prepare_data.py --input "C:\chemin\vers\HeyClaude"
python evaluate.py
```

L'entraînement lui-même a besoin du notebook (Linux). Si tu tiens à utiliser ta RTX 4060 Ti : installe WSL2 avec Ubuntu et le pilote NVIDIA pour WSL, puis exécute les cellules du notebook comme un script en remplaçant les chemins `/content`. C'est faisable, mais nettement plus long à mettre en place que Colab.
