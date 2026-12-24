# MiniKVM — partage clavier/souris entre 2 Mac (version de test)

Partage le clavier et la souris entre deux Mac par le réseau local, chacun gardant
son écran et son autonomie. Le curseur change de Mac en passant par le bord de l'écran.

- **Mac perso (droite)** = serveur : capture clavier/souris → `kvm_server.py`
- **Mac pro (gauche)** = client : injecte seulement (ne capture rien) → `kvm_client.py`
- Sortie par le **bord gauche** du perso → entrée par le **bord droit** du pro, et retour.

> ⚠️ C'est une version de test. Elle marche en Python depuis le Terminal, donc elle
> n'est **pas** bloquée par Gatekeeper (pas d'app à autoriser). Mais elle a besoin
> des permissions Accessibilité / Input Monitoring, que votre IT peut restreindre
> par profil. Faites-la valider par l'IT, comme pour les outils précédents.

---

## 1. Prérequis (sur les DEUX Mac)

Désactivez d'abord le **Contrôle universel** (Réglages Système > Moniteurs > Avancé),
sinon il entre en conflit.

Installez la dépendance Python :

```
pip3 install pyobjc-framework-Quartz
```

Si pip refuse (environnement Homebrew « externally managed » ) :

```
pip3 install --break-system-packages pyobjc-framework-Quartz
```

## 2. Permissions

- **Mac perso** : Réglages Système > Confidentialité et sécurité
  - **Accessibilité** : ajouter **Terminal**
  - **Surveillance de la saisie (Input Monitoring)** : ajouter **Terminal**
- **Mac pro** : Réglages Système > Confidentialité et sécurité
  - **Accessibilité** : ajouter **Terminal**

Après avoir coché, **quittez et rouvrez le Terminal**.

## 3. Trouver l'IP du Mac perso

Sur le Mac perso, selon qu'il est en Wi-Fi ou en câble :

```
ipconfig getifaddr en0 || ipconfig getifaddr en1
```

## 4. Lancer

**D'abord** sur le Mac perso (droite) :

```
python3 kvm_server.py
```

Il attend. **Ensuite** sur le Mac pro (gauche), avec l'IP du perso :

```
python3 kvm_client.py 192.168.1.50
```

(remplacez par l'IP réelle)

## 5. Utiliser

- Poussez le curseur contre le **bord gauche** du Mac perso : vous pilotez le Mac pro.
- Revenez en poussant le curseur contre le **bord droit** du Mac pro.
- **Déblocage d'urgence** (si la souris reste figée) : **Ctrl + Alt + Cmd + Échap**.
- Pour quitter : **Ctrl + C** dans chaque Terminal.

## Limites connues (c'est une version de test)

- Pendant le contrôle du Mac pro, le curseur du Mac perso reste « garé » au bord
  gauche (il peut rester visible selon la version de macOS).
- Pas de partage de presse-papiers ni de glisser-déposer de fichiers.
- Un seul bord géré (gauche↔droite). Disposition haut/bas non gérée.
- Léger décalage possible selon le réseau.
- Le port par défaut est 7001 (modifiable : `kvm_server.py 7777` et `kvm_client.py <ip> 7777`).

## En cas de souris figée après un plantage

Relancez `kvm_server.py` puis Ctrl+C, ou tapez dans un Terminal :

```
python3 -c "import Quartz; Quartz.CGAssociateMouseAndMouseCursorPosition(True)"
```
