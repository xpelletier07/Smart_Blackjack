# Documentation: https://alivecode.ca/docs/aliot
from aliot.aliot_obj import AliotObj
import os
import sys
import threading
import time
import blackjack_utils
from detection_action import lancer_detection, detection_active

# Reconnaissance des cartes (dossier rasberry/)
dossier_projet = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(dossier_projet, "rasberry"))
from camera import CameraPartagee
from camera_flux import CameraFlux
from suivi_cartes import SuiviCartes

# Création de l'objet à partir du fichier de configuration
blackjack = AliotObj("blackjack")

# Suivi des cartes, créé dans start() (le flux de la caméra doit être lancé avant)
cartes = None

# ----------------------------- Tour du croupier -----------------------------
SCORE_ARRET_CROUPIER = 17  # le croupier tire tant que son score est en dessous
ATTENTE_MIN_CARTE = 5      # s : le moteur met 4 s à distribuer une carte
ATTENTE_MAX_CARTE = 25     # s : sans nouvelle carte vue après ce délai, le tour s'arrête
DUREE_RESULTAT = 5         # s : le résultat reste affiché sur le LCD
DUREE_DISTRIBUTION = 18    # s : l'Arduino distribue les 4 cartes d'une nouvelle main

# Étape de la main en cours :
#   "joueur"       : gestes actifs
#   "croupier"     : le croupier tire ses cartes
#   "resultat"     : le résultat est affiché sur le LCD pendant DUREE_RESULTAT
#   "fin"          : on attend que la table soit vidée
#   "distribution" : l'Arduino distribue les cartes de la nouvelle main
tour = {"etape": "joueur"}
verrou_tour = threading.Lock()


def attendre_carte_croupier(nb_cartes_avant, score_avant):
    """Attend que la caméra voie une carte de plus chez le croupier.
    Retourne False si aucune n'est vue après ATTENTE_MAX_CARTE secondes."""
    time.sleep(ATTENTE_MIN_CARTE)
    limite = time.time() + ATTENTE_MAX_CARTE - ATTENTE_MIN_CARTE
    while time.time() < limite:
        # Le score monte aussi quand la nouvelle carte cache le coin d'une ancienne
        if len(cartes.mains[1]) > nb_cartes_avant or cartes.scores[1] > score_avant:
            return True
        time.sleep(0.5)
    return False


def jouer_tour_croupier():
    """Le croupier tire une carte à la fois jusqu'à avoir 17 ou plus."""
    partie_complete = False
    try:
        while cartes.scores[1] < SCORE_ARRET_CROUPIER:
            print(f"Croupier à {cartes.scores[1]} : il tire une carte")
            # Cartes et score avant le tirage, pour savoir quand la nouvelle est vue
            nb_cartes = len(cartes.mains[1])
            score_avant = cartes.scores[1]
            blackjack_utils.faire_action("Dealer")
            if not attendre_carte_croupier(nb_cartes, score_avant):
                print("Nouvelle carte du croupier non reconnue : fin du tour du croupier.")
                break
        # Le croupier a 17 ou plus : la partie est finie normalement (on revérifie,
        # car la carte a pu être reconnue juste après la fin de l'attente)
        partie_complete = cartes.scores[1] >= SCORE_ARRET_CROUPIER
    finally:
        blackjack.update_doc({"/doc/action": "None"})
        if partie_complete:
            terminer_partie()
        else:
            # Score du croupier incomplet : pas de résultat affiché ni enregistré
            print("Résultat non enregistré : le score du croupier est incomplet.")
            blackjack_utils.broadcast_lcd("Carte non vue|Videz la table")
            tour["etape"] = "fin"


def texte_resultat(main_joueur, score_joueur, score_croupier):
    """Comment la partie se termine, pour le LCD (16 caractères au plus)."""
    if score_joueur > 21:
        return "Joueur Bust"
    if score_croupier > 21:
        return "Dealer Bust"
    if score_joueur > score_croupier:
        # Blackjack : 21 avec les 2 premières cartes
        if score_joueur == 21 and len(main_joueur) == 2:
            return "Blackjack!"
        return "Joueur gagne"
    if score_croupier > score_joueur:
        return "Dealer gagne"
    return "Push"


def terminer_partie():
    """Affiche le résultat sur le LCD pendant DUREE_RESULTAT secondes et l'enregistre,
    puis demande de vider la table (la nouvelle main commence quand elle est vide)."""
    tour["etape"] = "resultat"
    try:
        main_joueur = list(cartes.mains[0])
        score_joueur, score_croupier = cartes.scores
        texte = texte_resultat(main_joueur, score_joueur, score_croupier)
        print(f"Fin de la partie : {texte} (joueur {score_joueur}, croupier {score_croupier})")
        # Ligne 1 : le résultat, ligne 2 : les scores
        blackjack_utils.broadcast_lcd(f"{texte}|J:{score_joueur}  D:{score_croupier}")
        enregistrer_resultat(score_joueur, score_croupier)
        time.sleep(DUREE_RESULTAT)
        blackjack_utils.broadcast_lcd("Videz la table")
        print("Videz la table pour commencer la prochaine main.")
    finally:
        tour["etape"] = "fin"


def commencer_tour_croupier(value):
    """Le joueur a fait Stand : les gestes sont arrêtés et le croupier joue."""
    if value["/doc/action"] != "Stand":
        return
    if cartes is None:
        print("Stand ignoré : la reconnaissance des cartes n'est pas encore lancée.")
        return
    lancer_tour_croupier()


def lancer_tour_croupier():
    """Les gestes sont arrêtés et le croupier joue (Stand, ou le joueur a 21)."""
    with verrou_tour:
        if tour["etape"] != "joueur":
            return
        tour["etape"] = "croupier"
    detection_active.clear()
    print("Tour du croupier : détection des doigts arrêtée.")
    blackjack.update_doc({"/doc/action": "Dealer"})
    threading.Thread(target=jouer_tour_croupier, daemon=True).start()


def joueur_depasse(score_joueur):
    """Le joueur a plus de 21 : il perd, la partie est finie sans tour du croupier."""
    with verrou_tour:
        if tour["etape"] != "joueur":
            return
        tour["etape"] = "resultat"
    detection_active.clear()
    print(f"Le joueur dépasse 21 ({score_joueur}) : détection des doigts arrêtée.")
    blackjack.update_doc({"/doc/action": "None"})
    # Dans un thread : terminer_partie() attend 5 s et bloquerait la boucle start()
    threading.Thread(target=terminer_partie, daemon=True).start()


def nouvelle_main(_=None):
    """Nouvelle main, une fois la table vidée : l'Arduino distribue 4 cartes, puis
    les gestes du joueur sont de nouveau reconnus."""
    with verrou_tour:
        if tour["etape"] != "fin":
            print(f"Nouvelle main refusée : la partie n'est pas finie (étape {tour['etape']}).")
            return
        tour["etape"] = "distribution"
    # /doc/action est remis à "None" : sinon, s'il vaut déjà "Stand"
    donnees = blackjack_utils.get_latest_data()
    if donnees:
        donnees.action = "None"
    blackjack.update_doc({"/doc/action": "None"})
    print("Nouvelle main : distribution des cartes.")
    blackjack_utils.nouvelle_distribution()
    threading.Thread(target=attendre_distribution, daemon=True).start()


def attendre_distribution():
    """Les gestes sont réactivés une fois les 4 cartes distribuées."""
    time.sleep(DUREE_DISTRIBUTION)
    tour["etape"] = "joueur"
    detection_active.set()
    print("Cartes distribuées : détection des doigts réactivée.")

# Fonction pour démarrer la boucle principale
def start():
    global cartes
    # Dernières données envoyées, pour éviter de mettre à jour le doc inutilement
    previous_doc = None
    # Derniers scores affichés sur le 4 digit display
    previous_scores = None

    # La caméra est ouverte par lancer_detection() (gestes), qui la diffuse sur le
    # port 5000 : les cartes sont reconnues dans ce flux, et leurs scores
    # récupérés à chaque tour de la boucle. CameraPartagee lit le flux sans arrêt,
    # pour que chaque analyse (2 par seconde) ait l'image la plus récente.
    cartes = SuiviCartes(camera=CameraPartagee(CameraFlux()))
    cartes.demarrer()

    while True:
        try:
            # Récupération des données les plus récentes
            latest_data = blackjack_utils.get_latest_data()
            score_joueur, score_croupier = cartes.scores

            # Le joueur dépasse 21 pendant son tour : la partie est finie
            if tour["etape"] == "joueur" and score_joueur > 21:
                joueur_depasse(score_joueur)

            # Le joueur a 21 : il ne peut pas faire mieux, le croupier joue tout de suite
            if tour["etape"] == "joueur" and score_joueur == 21:
                print("Le joueur a 21 : tour du croupier.")
                lancer_tour_croupier()

            # Après la fin de la partie, la table vidée = début de la main suivante
            if tour["etape"] == "fin" and cartes.mains == ([], []):
                nouvelle_main()

            # Scores des cartes sur le 4 digit display (croupier:joueur) quand ils changent
            if (score_joueur, score_croupier) != previous_scores:
                blackjack_utils.afficher_score(score_croupier, score_joueur)
                previous_scores = (score_joueur, score_croupier)

            new_doc = {
                # Scores calculés à partir des cartes vues par la caméra
                "/doc/score" : score_joueur,
                "/doc/dealer_score" : score_croupier,
                "/doc/action" : latest_data.action if latest_data else None,
                "/doc/moteur" : latest_data.moteur if latest_data else False,
                "/doc/nombre_tours" : latest_data.nombre_tours if latest_data else None,
                "/doc/buzzer" : latest_data.buzzer if latest_data else False,
                "/doc/green_led" : latest_data.green_led if latest_data else False,
                "/doc/blue_led" : latest_data.blue_led if latest_data else False,
                "/doc/red_led" : latest_data.red_led if latest_data else False,
                "/doc/digit_display" : f"{score_croupier}:{score_joueur}", 
            }

            # Mise à jour des données dans l'objet AliotObj blackjack seulement si elles ont changé
            if new_doc != previous_doc:
                blackjack.update_doc(new_doc)
                previous_doc = new_doc

            time.sleep(1)  # Pause d'une seconde entre chaque itération
        except KeyboardInterrupt:
            print("Exiting...")
            break


# Enregistre les scores finaux d'une partie terminée dans la route /results_game
def enregistrer_resultat(score_joueur, score_croupier):
    resultat = {
        "score": score_joueur,
        "dealer_score": score_croupier,
        "date": time.strftime("%Y-%m-%d %H:%M:%S")
    }
    print(f"Envoi du résultat : {resultat}")
    blackjack.send_route("/results_game", resultat)

# Action reconnue par les doigts : envoyée à l'Arduino et à AliveCode
def envoyer_action(action):
    print(f"Action reconnue : {action}")
    blackjack_utils.faire_action(action)
    blackjack.update_doc({"/doc/action": action})

# Check action et si c'est "Stand", on commence le tour du croupier
blackjack.listen_doc(["/doc/action"], callback=commencer_tour_croupier)

# Appel de la fonction start une fois que l'objet se connecte au serveur
blackjack.on_start(callback=start)

# Bouton du dashboard pour lancer la nouvelle main si la table vide n'est pas détectée
blackjack.on_action_recv(action_id="nouvelle_main", callback=nouvelle_main)

# Appel des fonctions de blackjack_utils pour contrôler les LEDs, le buzzer, l'écran LCD et effectuer des actions spécifiques
blackjack.on_action_recv(action_id="set_green_led", callback=blackjack_utils.set_green_led)
blackjack.on_action_recv(action_id="set_blue_led", callback=blackjack_utils.set_blue_led)
blackjack.on_action_recv(action_id="set_red_led", callback=blackjack_utils.set_red_led)
blackjack.on_action_recv(action_id="set_buzzer", callback=blackjack_utils.set_buzzer)
blackjack.on_action_recv(action_id="broadcast_lcd", callback=blackjack_utils.broadcast_lcd)
blackjack.on_action_recv(action_id="faire_action", callback=blackjack_utils.faire_action)

# Connection de l'objet au serveur ALIVEcode, en arrière-plan
threading.Thread(target=blackjack.run, daemon=True).start()

# Reconnaissance des doigts dans le programme principal (la fenêtre OpenCV doit y rester).
# Les actions faites avant la connexion à AliveCode vont seulement à l'Arduino.
lancer_detection(envoyer_action)

# Touche q dans la fenêtre : on arrête tout (la lecture série de blackjack_utils ne s'arrête pas seule)
blackjack.stop()
os._exit(0)
