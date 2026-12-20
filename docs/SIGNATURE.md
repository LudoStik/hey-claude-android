# Clé de signature fixe : la créer et l'ajouter à GitHub

## Pourquoi

Android n'accepte de mettre à jour une appli que si la nouvelle version est signée avec **la même clé** que celle déjà installée. Jusqu'ici, GitHub Actions fabriquait une clé « debug » neuve à chaque compilation : chaque APK avait donc une signature différente, d'où l'obligation de désinstaller avant chaque mise à jour.

La solution : créer **une fois** ta propre clé, la ranger dans les « secrets » du dépôt GitHub (chiffrés, jamais affichés dans les journaux), et laisser le workflow signer chaque APK avec elle.

> À faire **avant** de commencer les enregistrements : la première installation avec la nouvelle clé demande une dernière désinstallation, et après une désinstallation l'appli ne « voit » plus ses anciens enregistrements dans son compteur (les fichiers restent bien dans Téléchargements).

## 1. Installer Java (une fois)

L'outil `keytool`, qui fabrique la clé, est fourni avec Java. Dans **PowerShell** :

```powershell
winget install EclipseAdoptium.Temurin.21.JDK
```

Ferme puis rouvre PowerShell, et vérifie :

```powershell
keytool -help
```

(Sans winget : télécharge le « JDK 21 » sur adoptium.net et installe-le.)

## 2. Créer la clé

Place-toi dans un dossier à toi (pas dans le dépôt git), par exemple tes Documents :

```powershell
cd $HOME\Documents
keytool -genkeypair -v -keystore hey-claude.jks -alias heyclaude -keyalg RSA -keysize 4096 -validity 36500 -storetype PKCS12
```

- Il demande un **mot de passe** (deux fois) : choisis-en un solide et note-le.
- Puis des questions (nom, organisation, ville…) : réponds ce que tu veux, ou Entrée pour passer. Confirme par `oui` à la fin.
- Résultat : le fichier `hey-claude.jks`. C'est ta clé.

## 3. La sauvegarder

Copie `hey-claude.jks` **et** son mot de passe dans un endroit sûr (gestionnaire de mots de passe, clé USB). Si tu la perds, il faudra en refaire une et désinstaller l'appli une fois de plus. Ne la mets jamais dans le dépôt (le `.gitignore` ignore déjà les fichiers `.jks`).

## 4. La convertir en texte

Les secrets GitHub sont du texte : on encode le fichier en base64 et on le copie dans le presse-papiers.

```powershell
[Convert]::ToBase64String([IO.File]::ReadAllBytes("$HOME\Documents\hey-claude.jks")) | Set-Clipboard
```

## 5. Ajouter les 4 secrets sur GitHub

Sur github.com, ouvre ton dépôt `hey-claude-android`, puis **Settings → Secrets and variables → Actions → New repository secret**. Crée ces quatre secrets (nom exact, en majuscules) :

| Nom | Valeur |
|---|---|
| `KEYSTORE_BASE64` | colle le presse-papiers (une très longue ligne de texte) |
| `KEYSTORE_PASSWORD` | le mot de passe choisi à l'étape 2 |
| `KEY_ALIAS` | `heyclaude` |
| `KEY_PASSWORD` | le même mot de passe (avec le format PKCS12, c'est le même) |

Une fois enregistrés, GitHub ne te les remontrera plus jamais (c'est normal).

## 6. Vérifier

Relance une compilation : onglet **Actions → Build APK → Run workflow** (choisis la branche), ou pousse un commit.

Dans le journal de la compilation :
- l'étape **Restore signing key** doit afficher `Fixed signing key restored.` (sinon un avertissement jaune dit que le secret manque) ;
- l'étape **Show signing certificate** affiche une ligne `SHA-256 digest`. Cette empreinte (publique, sans danger) doit être **la même d'une compilation à l'autre**. Si c'est le cas, les mises à jour s'installeront par-dessus.

## 7. Première installation avec la nouvelle clé

1. Désinstalle l'ancienne version de Hey Claude (une dernière fois).
2. Installe le nouvel APK.
3. Refais les autorisations (micro, notifications, batterie) et ré-autorise l'appli dans **Shizuku**.

Ensuite, chaque nouvel APK s'installe par-dessus l'ancien, en gardant tes réglages.

## Sécurité, en bref

- Les secrets ne sont transmis qu'aux compilations lancées depuis ton propre dépôt, pas aux forks ni aux pull requests d'inconnus.
- Le workflow écrit la clé dans un dossier temporaire du serveur de compilation, jamais dans l'APK ni dans les fichiers téléchargeables, et ce serveur est détruit après la compilation.
- Sans les secrets (par exemple dans un fork), la compilation marche quand même, avec une clé debug jetable.
