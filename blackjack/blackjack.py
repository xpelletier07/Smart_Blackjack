# Documentation: https://alivecode.ca/docs/aliot
from aliot.aliot_obj import AliotObj
import os
import sys
import threading
import time
import blackjack_utils
from detection_action import lancer_detection, detection_active, main_visible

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
DUREE_RESULTAT = 10         # s : le résultat reste affiché sur le LCD
DUREE_DISTRIBUTION = 18    # s : l'Arduino distribue les 4 cartes d'une nouvelle main

# Étape de la main en cours :
#   "joueur"       : gestes actifs
#   "croupier"     : le croupier tire ses cartes
#   "resultat"     : le résultat est affiché sur le LCD pendant DUREE_RESULTAT
#   "fin"          : on attend que la table soit vidée
#   "distribution" : l'Arduino distribue les cartes de la nouvelle main
# "manche" augmente à chaque nouvelle main : après un reset, les threads de
# l'ancienne manche (croupier, résultat, distribution) voient qu'elle a changé et s'arrêtent
tour = {"etape": "joueur", "manche": 0}
verrou_tour = threading.Lock()


def manche_annulee(manche):
    """True si un reset a commencé une autre manche depuis `manche`."""
    return tour["manche"] != manche


def attendre_carte_croupier(nb_cartes_avant, score_avant, manche):
    """Attend, sans limite de temps, que la caméra voie une carte de plus chez le croupier."""
    time.sleep(ATTENTE_MIN_CARTE)
    # Le score monte aussi quand la nouvelle carte cache le coin d'une ancienne
    while (len(cartes.mains[1]) <= nb_cartes_avant and cartes.scores[1] <= score_avant
           and not manche_annulee(manche)):
        time.sleep(0.5)


def jouer_tour_croupier(manche):
    """Le croupier tire une carte à la fois jusqu'à avoir 17 ou plus."""
    while cartes.scores[1] < SCORE_ARRET_CROUPIER:
        if manche_annulee(manche):
            return
        print(f"Croupier à {cartes.scores[1]} : il tire une carte")
        # Cartes et score avant le tirage, pour savoir quand la nouvelle est vue
        nb_cartes = len(cartes.mains[1])
        score_avant = cartes.scores[1]
        blackjack_utils.faire_action("Dealer")
        attendre_carte_croupier(nb_cartes, score_avant, manche)
    if manche_annulee(manche):
        return
    blackjack.update_doc({"/doc/action": "None"})
    terminer_partie(manche)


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


# Mélodie jouée par le buzzer de l'Arduino selon le résultat
MELODIE_RESULTAT = {
    "Blackjack!": "Gagne",
    "Joueur gagne": "Gagne",
    "Dealer Bust": "Gagne",
    "Joueur Bust": "Perdu",
    "Dealer gagne": "Perdu",
    "Push": "Push",
}


def terminer_partie(manche):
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
        blackjack_utils.jouer_melodie(MELODIE_RESULTAT[texte])
        enregistrer_resultat(score_joueur, score_croupier)
        time.sleep(DUREE_RESULTAT)
        if manche_annulee(manche):
            return
        blackjack_utils.broadcast_lcd("Videz la table")
        print("Videz la table pour commencer la prochaine main.")
    finally:
        # Mains déverrouillées : les cartes retirées disparaissent, la table vide est vue
        # (sauf après un reset : la nouvelle manche est déjà commencée)
        if not manche_annulee(manche):
            cartes.deverrouiller()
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
        manche = tour["manche"]
    # La main du joueur ne bouge plus : les nouvelles cartes sont celles du croupier
    cartes.figer_joueur()
    detection_active.clear()
    print("Tour du croupier : détection des doigts arrêtée.")
    blackjack.update_doc({"/doc/action": "Dealer"})
    threading.Thread(target=jouer_tour_croupier, args=(manche,), daemon=True).start()


def joueur_depasse(score_joueur):
    """Le joueur a plus de 21 : il perd, la partie est finie sans tour du croupier."""
    with verrou_tour:
        if tour["etape"] != "joueur":
            return
        tour["etape"] = "resultat"
        manche = tour["manche"]
    detection_active.clear()
    print(f"Le joueur dépasse 21 ({score_joueur}) : détection des doigts arrêtée.")
    blackjack.update_doc({"/doc/action": "None"})
    # Dans un thread : terminer_partie() attend 5 s et bloquerait la boucle start()
    threading.Thread(target=terminer_partie, args=(manche,), daemon=True).start()


def nouvelle_main(_=None):
    """Nouvelle main, une fois la table vidée : l'Arduino distribue 4 cartes, puis
    les gestes du joueur sont de nouveau reconnus."""
    with verrou_tour:
        if tour["etape"] != "fin":
            print(f"Nouvelle main refusée : la partie n'est pas finie (étape {tour['etape']}).")
            return
        tour["etape"] = "distribution"
        tour["manche"] += 1
        manche = tour["manche"]
    # Mains verrouillées jusqu'à la fin de la partie : une carte cachée par la main
    # du joueur (gestes) reste comptée
    cartes.verrouiller()
    distribuer(manche)


def reset_main(_=None):
    """Bouton du dashboard : peu importe où en est la partie, elle est abandonnée
    (rien n'est enregistré) et une nouvelle manche est distribuée tout de suite."""
    if cartes is None:
        print("Reset ignoré : la reconnaissance des cartes n'est pas encore lancée.")
        return
    with verrou_tour:
        print(f"Reset de la main (étape {tour['etape']}) : nouvelle manche.")
        tour["etape"] = "distribution"
        tour["manche"] += 1
        manche = tour["manche"]
    # Les gestes sont arrêtés pendant la distribution, et les cartes oubliées
    detection_active.clear()
    cartes.reinitialiser()
    distribuer(manche)


def distribuer(manche):
    """L'Arduino distribue les 4 cartes de la nouvelle manche."""
    # /doc/action est remis à "None" : sinon, s'il vaut déjà "Stand"
    donnees = blackjack_utils.get_latest_data()
    if donnees:
        donnees.action = "None"
    blackjack.update_doc({"/doc/action": "None"})
    print("Nouvelle main : distribution des cartes.")
    blackjack_utils.nouvelle_distribution()
    threading.Thread(target=attendre_distribution, args=(manche,), daemon=True).start()


def attendre_distribution(manche):
    """Les gestes sont réactivés une fois les 4 cartes distribuées."""
    time.sleep(DUREE_DISTRIBUTION)
    # Un reset pendant la distribution : c'est le thread de la nouvelle manche qui continue
    if manche_annulee(manche):
        return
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
    # Pas d'analyse des cartes quand une main est au-dessus (coins cachés mal lus)
    cartes = SuiviCartes(camera=CameraPartagee(CameraFlux()), pause=main_visible)
    # Une image par nouvelle carte (boîte rouge) : pour comprendre une carte fantôme
    cartes.dossier_captures = os.path.join(dossier_projet, "rasberry", "captures", "nouvelles_cartes")
    # La première main est déjà sur la table : verrouillée jusqu'à la fin de la partie
    cartes.verrouiller()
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

# Bouton du dashboard pour abandonner la partie en cours et distribuer une nouvelle manche
blackjack.on_action_recv(action_id="reset_main", callback=reset_main)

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
