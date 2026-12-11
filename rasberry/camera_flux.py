#!/usr/bin/env python3
"""
camera_flux.py - Lire les images du flux web de la caméra (port 5000).

detection_action.py garde la caméra pour les gestes et diffuse son image sur
https://<ip>:5000/flux (blackjack/flux_web.py). CameraFlux lit ce flux comme
une caméra (lire() / fermer()), pour que les cartes soient reconnues sans
ouvrir la caméra une deuxième fois.

L'image diffusée est en miroir (cv2.flip dans detection_action.py) : on la
remet à l'endroit, sinon les chiffres des cartes sont à l'envers pour le modèle.
"""

import ssl
import time
import urllib.request

URLS_FLUX = ("https://localhost:5000/flux", "http://localhost:5000/flux")
DELAI_CONNEXION = 30      # secondes d'attente max. que le serveur du port 5000 démarre
SEPARATEUR = b"--image"   # boundary de flux_web.generer_flux()
DEMIROIR = True           # annule le cv2.flip(image, 1) de detection_action.py


def images_mjpeg(flux, taille_bloc=4096):
    """Découpe un flux multipart MJPEG (objet avec read()) en images JPEG (bytes)."""
    tampon = b""
    while True:
        bloc = flux.read(taille_bloc)
        if not bloc:
            return
        tampon += bloc
        # Une partie : --image\r\n<en-têtes>\r\n\r\n<jpeg>\r\n, puis la partie suivante
        while True:
            separateur = tampon.find(SEPARATEUR)
            entetes = tampon.find(b"\r\n\r\n", separateur) if separateur >= 0 else -1
            fin = tampon.find(b"\r\n" + SEPARATEUR, entetes) if entetes >= 0 else -1
            if fin < 0:
                break
            yield tampon[entetes + 4:fin]
            tampon = tampon[fin + 2:]


def ouvrir_flux(urls=URLS_FLUX, delai=DELAI_CONNEXION):
    """Se connecte au flux (HTTPS puis HTTP), en réessayant tant que le serveur
    n'a pas démarré. Le certificat de flux_web est auto-signé : on ne le vérifie
    pas, la connexion reste sur la machine (localhost)."""
    contexte = ssl.create_default_context()
    contexte.check_hostname = False
    contexte.verify_mode = ssl.CERT_NONE
    limite = time.time() + delai
    while True:
        for url in urls:
            try:
                reponse = urllib.request.urlopen(url, timeout=5, context=contexte)
                print(f"Flux caméra ouvert : {url}")
                return reponse
            except OSError as e:
                erreur = e
        if time.time() > limite:
            raise RuntimeError(f"Flux caméra injoignable ({', '.join(urls)}) : {erreur}")
        time.sleep(1)


class CameraFlux:
    """Le flux du port 5000, utilisé comme une caméra."""

    def __init__(self, urls=URLS_FLUX):
        self.reponse = ouvrir_flux(urls)
        self.images = images_mjpeg(self.reponse)

    def lire(self):
        import cv2  # import ici : les tests n'en ont pas besoin
        import numpy as np

        jpeg = next(self.images, None)
        if jpeg is None:
            return None
        frame = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        return cv2.flip(frame, 1) if DEMIROIR else frame

    def fermer(self):
        self.reponse.close()
