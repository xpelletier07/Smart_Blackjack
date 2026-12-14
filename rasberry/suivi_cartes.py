#!/usr/bin/env python3
"""
suivi_cartes.py - Calcul des scores et suivi des cartes en continu avec la caméra.

La zone de jeu est coupée par une ligne horizontale :
  - en haut : le joueur ;
  - en bas  : le croupier.

On joue avec un seul paquet : un nom de carte (ex. "8D") correspond toujours à
une seule carte, même si ses deux coins sont vus.

Utilisé par blackjack/blackjack.py : la caméra est lue dans un thread, et les
derniers scores stables (joueur, croupier) sont toujours disponibles dans
`suivi.scores`. Les mains sont écrites dans le terminal à chaque changement.

Pour voir ce que la caméra détecte (boîtes, ligne, scores) : test_cartes.py.
"""

import math
import os
import threading
import time
from collections import Counter, deque

from detection_cartes import cartes_uniques

# ----------------------------- Réglages ------------------------------------
LIGNE_PARTAGE = 0.5   # position de la ligne dans la zone de jeu (0 = haut, 1 = bas)
NB_IMAGES_STABLES = 5 # nombre d'images récentes prises en compte par le vote
MINIMUM_VOTES = 3     # une carte est retenue si elle est vue dans au moins ce nombre d'images
# Écart permis (25 %) avec la distance mesurée entre les deux coins d'une carte, pour
# reconnaître une carte dont les deux coins sont lus sous des noms différents
TOLERANCE_COINS = 0.25

# Les gestes (MediaPipe) tournent en même temps : sans ces limites, le modèle des
# cartes prend les 4 cœurs du Pi en continu et la caméra des gestes n'avance plus.
NB_THREADS = 2            # cœurs utilisés par le modèle des cartes
PAUSE_ANALYSE = 0.5       # secondes entre deux analyses (environ 2 par seconde)
# ---------------------------------------------------------------------------


def valeur_main(cartes):
    """Score de blackjack d'une main (ex. ["AH", "KS"] -> 21). L'as vaut 11,
    ou 1 si la main dépasserait 21."""
    total = 0
    nb_as = 0
    for nom in cartes:
        rang = nom[:-1]  # "10C" -> "10", "AH" -> "A"
        if rang == "A":
            total += 11
            nb_as += 1
        elif rang in ("J", "Q", "K"):
            total += 10
        else:
            total += int(rang)
    while total > 21 and nb_as:
        total -= 10
        nb_as -= 1
    return total


def position_ligne(zone, hauteur_image, partage=LIGNE_PARTAGE):
    """Ordonnée (en pixels) de la ligne joueur / croupier dans l'image."""
    haut, bas = (zone[1], zone[3]) if zone is not None else (0, hauteur_image)
    return round(haut + partage * (bas - haut))


def centre(boite):
    return ((boite[0] + boite[2]) / 2, (boite[1] + boite[3]) / 2)


def distance_coins(detections):
    """Distance (en pixels) entre les deux coins d'une carte, mesurée sur les
    cartes dont les deux coins sont lus sous le même nom. None si aucune."""
    coins = {}
    for d in detections:
        coins.setdefault(d.nom, []).append(centre(d.boite))
    distances = sorted(math.dist(*c) for c in coins.values() if len(c) == 2)
    return distances[len(distances) // 2] if distances else None


def fusionner_coins(detections, distance, tolerance=TOLERANCE_COINS):
    """Une carte dont les deux coins sont lus différemment (ex. "8D" et "6D") serait
    comptée deux fois. Deux noms vus chacun par un seul coin, séparés par la distance
    entre les deux coins d'une carte, sont donc la même carte : on garde la lecture
    la plus sûre. Les coins de cartes en escalier sont proches : ils restent séparés."""
    if distance is None:
        return detections
    nb_coins = Counter(d.nom for d in detections)
    seuls = sorted((d for d in detections if nb_coins[d.nom] == 1),
                   key=lambda d: d.confiance, reverse=True)
    retirees = []
    for i, a in enumerate(seuls):
        if any(a is r for r in retirees):
            continue
        for b in seuls[i + 1:]:
            if any(b is r for r in retirees):
                continue
            if abs(math.dist(centre(a.boite), centre(b.boite)) - distance) <= tolerance * distance:
                retirees.append(b)  # b est moins sûre que a
                break
    return [d for d in detections if not any(d is r for r in retirees)]


def separer_mains(detections, ligne_y):
    """Retourne (cartes du joueur, cartes du croupier). Chaque carte va d'un seul
    côté : celui du milieu de ses coins détectés (une carte posée à cheval sur la
    ligne a un coin de chaque côté)."""
    centres = {}
    for d in detections:
        centres.setdefault(d.nom, []).append((d.boite[1] + d.boite[3]) / 2)
    haut, bas = [], []
    for d in detections:
        milieu = sum(centres[d.nom]) / len(centres[d.nom])
        (haut if milieu < ligne_y else bas).append(d)
    return cartes_uniques(haut), cartes_uniques(bas)


class Stabilisateur:
    """Évite que les mains clignotent : une carte n'est retenue que si elle est
    vue dans au moins `minimum` des `nb_images` dernières images. Une erreur du
    modèle sur une seule image (carte fantôme ou carte ratée) est ainsi ignorée."""

    def __init__(self, nb_images=NB_IMAGES_STABLES, minimum=MINIMUM_VOTES):
        self.historique = deque(maxlen=nb_images)
        self.minimum = minimum

    def ajouter(self, joueur, croupier):
        """Ajoute les mains d'une image et retourne les mains stables
        (joueur, croupier), triées par nom."""
        self.historique.append((set(joueur), set(croupier)))
        return self._stable(0), self._stable(1)

    def toujours_vues(self):
        """Cartes vues dans toutes les `nb_images` dernières images (joueur, croupier).
        Plus strict que le vote : une carte fantôme n'est presque jamais vue partout."""
        if len(self.historique) < self.historique.maxlen:
            return [], []
        return self._stable(0, len(self.historique)), self._stable(1, len(self.historique))

    def _stable(self, main, minimum=None):
        minimum = self.minimum if minimum is None else minimum
        votes = Counter(nom for mains in self.historique for nom in mains[main])
        return sorted(nom for nom, nb in votes.items() if nb >= minimum)


class SuiviCartes:
    """Détecte les cartes image par image et garde les mains stables."""

    def __init__(self, detecteur=None, camera=None, stabilisateur=None, pause=None):
        if detecteur is None:
            from detection_cartes import DetecteurCartes
            detecteur = DetecteurCartes(nb_threads=NB_THREADS)
        self.detecteur = detecteur
        self.camera = camera    # None : ouverte au démarrage du thread
        self.stabilisateur = stabilisateur or Stabilisateur()
        self.mains = ([], [])   # (joueur, croupier), triées par nom
        self.scores = (0, 0)    # (joueur, croupier)
        # Mains verrouillées : une carte reconnue reste comptée même si elle est
        # cachée (ex. la main du joueur au-dessus pour les gestes)
        self.verrouille = False
        # Main du joueur figée (tour du croupier) : plus aucune carte n'y est ajoutée
        self.joueur_fige = False
        # Fonction qui retourne True quand l'image ne doit pas être analysée (ex. une
        # main au-dessus des cartes : les coins à moitié cachés sont mal lus)
        self.pause = pause
        # Distance entre les deux coins d'une carte, apprise sur les cartes bien lues
        self.distance_coins = None
        # Dossier où enregistrer une image à chaque nouvelle carte (None : aucune image)
        self.dossier_captures = None

    def verrouiller(self):
        """Pendant une main : les cartes peuvent s'ajouter, mais pas disparaître."""
        self.verrouille = True

    def figer_joueur(self):
        """Tour du croupier : la main du joueur ne change plus du tout."""
        self.joueur_fige = True

    def reinitialiser(self):
        """Reset de la main : les cartes et les votes sont oubliés, et les mains sont
        verrouillées pour la nouvelle manche."""
        self.stabilisateur.historique.clear()
        self.mains = ([], [])
        self.scores = (0, 0)
        self.joueur_fige = False
        self.verrouille = True

    def deverrouiller(self):
        """Fin de la main : les mains suivent de nouveau la caméra (table vide)."""
        self.verrouille = False
        self.joueur_fige = False

    def analyser(self, frame):
        """Analyse une image. Retourne True si les mains stables ont changé."""
        if self.pause is not None and self.pause():
            return False
        detections = self.detecteur.detecter(frame)
        # La caméra ne bouge pas : la dernière distance mesurée reste bonne
        self.distance_coins = distance_coins(detections) or self.distance_coins
        detections = fusionner_coins(detections, self.distance_coins)
        ligne_y = position_ligne(self.detecteur.zone, frame.shape[0])
        joueur, croupier = self.stabilisateur.ajouter(*separer_mains(detections, ligne_y))
        if self.verrouille:
            # On garde les cartes déjà vues, chacune de son côté. Une nouvelle carte doit
            # être vue dans toutes les dernières images : sinon une carte fantôme, une
            # fois ajoutée, resterait jusqu'à la fin de la main
            joueur, croupier = self.stabilisateur.toujours_vues()
            deja_vues = set(self.mains[0]) | set(self.mains[1])
            joueur = sorted(set(self.mains[0]) | (set(joueur) - deja_vues))
            croupier = sorted(set(self.mains[1]) | (set(croupier) - deja_vues))
        if self.joueur_fige:
            joueur = list(self.mains[0])
        mains = (joueur, croupier)
        if mains == self.mains:
            return False
        joueur, croupier = mains
        nouvelles = set(joueur + croupier) - set(self.mains[0] + self.mains[1])
        if nouvelles:
            self._noter_nouvelles(frame, detections, nouvelles)
        self.mains = mains
        self.scores = (valeur_main(joueur), valeur_main(croupier))
        print(f"Joueur : {', '.join(joueur) or '-'} = {self.scores[0]}   |   "
              f"Croupier : {', '.join(croupier) or '-'} = {self.scores[1]}")
        return True

    def _noter_nouvelles(self, frame, detections, nouvelles):
        """Écrit la confiance de chaque nouvelle carte et, si dossier_captures est
        donné, enregistre l'image avec les boîtes : pour voir d'où vient une carte fantôme."""
        for nom in sorted(nouvelles):
            confiances = [f"{d.confiance:.2f}" for d in detections if d.nom == nom]
            print(f"Nouvelle carte {nom} (confiance : {', '.join(confiances) or '-'})")
        if self.dossier_captures is None:
            return
        import cv2  # import ici : les tests n'en ont pas besoin
        image = frame.copy()
        for d in detections:
            couleur = (0, 0, 255) if d.nom in nouvelles else (0, 255, 0)
            cv2.rectangle(image, d.boite[:2], d.boite[2:], couleur, 2)
            cv2.putText(image, f"{d.nom} {d.confiance:.2f}", (d.boite[0], d.boite[1] - 5),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, couleur, 1)
        os.makedirs(self.dossier_captures, exist_ok=True)
        chemin = os.path.join(self.dossier_captures,
                              f"{time.strftime('%Y%m%d_%H%M%S')}_{'_'.join(sorted(nouvelles))}.jpg")
        cv2.imwrite(chemin, image)

    def demarrer(self):
        """Lit la caméra en continu dans un thread (qui s'arrête avec le programme)."""
        threading.Thread(target=self._boucle, daemon=True).start()

    def _boucle(self):
        if self.camera is None:
            from camera import ouvrir_camera
            self.camera = ouvrir_camera()
        try:
            while True:
                frame = self.camera.lire()
                if frame is None:
                    print("Image non reçue, arrêt du suivi des cartes.")
                    break
                self.analyser(frame)
                time.sleep(PAUSE_ANALYSE)
        finally:
            self.camera.fermer()
