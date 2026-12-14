from detection_cartes import Detection
from suivi_cartes import (Stabilisateur, SuiviCartes, distance_coins, fusionner_coins,
                          position_ligne, separer_mains, valeur_main)


def test_valeur_cartes_simples():
    assert valeur_main(["10C", "7H"]) == 17
    assert valeur_main(["KS", "QD"]) == 20
    assert valeur_main(["JH", "2S"]) == 12


def test_blackjack():
    assert valeur_main(["AH", "KS"]) == 21


def test_as_vaut_1_si_ca_depasse():
    assert valeur_main(["AH", "9C", "5D"]) == 15
    assert valeur_main(["AH", "AD"]) == 12
    assert valeur_main(["AH", "AD", "9S"]) == 21


def test_main_vide():
    assert valeur_main([]) == 0


def _d(nom, y, confiance=0.8):
    return Detection(nom, confiance, (100, y - 10, 120, y + 10))


def test_separer_mains_croupier_en_bas():
    detections = [_d("KS", 100), _d("7H", 150), _d("AD", 300), _d("9C", 400)]
    joueur, croupier = separer_mains(detections, ligne_y=240)
    assert sorted(joueur) == ["7H", "KS"]
    assert sorted(croupier) == ["9C", "AD"]


def test_separer_mains_deux_coins_comptes_une_fois():
    # les deux coins du 8D sont vus : une seule carte
    detections = [_d("8D", 100, 0.9), _d("8D", 180, 0.7), _d("3C", 120)]
    joueur, croupier = separer_mains(detections, ligne_y=240)
    assert sorted(joueur) == ["3C", "8D"]
    assert croupier == []


def test_position_ligne_dans_la_zone():
    assert position_ligne((160, 0, 480, 480), 480) == 240
    assert position_ligne((0, 100, 640, 300), 480, partage=0.25) == 150


def test_position_ligne_sans_zone():
    assert position_ligne(None, 480) == 240


def test_carte_a_cheval_sur_la_ligne_comptee_d_un_seul_cote():
    # coin du haut à y=200 (au-dessus), coin du bas à y=300 (en dessous) : milieu 250 -> croupier
    detections = [_d("KS", 200), _d("KS", 300), _d("7H", 100)]
    joueur, croupier = separer_mains(detections, ligne_y=240)
    assert joueur == ["7H"]
    assert croupier == ["KS"]


def test_stabilisateur_carte_retenue_apres_plusieurs_images():
    s = Stabilisateur(nb_images=5, minimum=3)
    assert s.ajouter(["KS"], []) == ([], [])
    assert s.ajouter(["KS"], []) == ([], [])
    assert s.ajouter(["KS"], []) == (["KS"], [])


def test_stabilisateur_ignore_une_carte_fantome():
    s = Stabilisateur(nb_images=5, minimum=3)
    for _ in range(4):
        s.ajouter(["KS"], ["AD"])
    assert s.ajouter(["KS", "8S"], ["AD"]) == (["KS"], ["AD"])


def test_stabilisateur_garde_une_carte_ratee_une_fois():
    s = Stabilisateur(nb_images=5, minimum=3)
    for _ in range(4):
        s.ajouter(["KS", "7H"], [])
    assert s.ajouter(["KS"], []) == (["7H", "KS"], [])


def test_stabilisateur_carte_retiree_finit_par_disparaitre():
    s = Stabilisateur(nb_images=5, minimum=3)
    for _ in range(5):
        s.ajouter(["KS"], [])
    resultats = [s.ajouter([], []) for _ in range(3)]
    assert resultats[-1] == ([], [])


def test_stabilisateur_mains_separees():
    s = Stabilisateur(nb_images=3, minimum=2)
    s.ajouter(["KS"], ["AD"])
    assert s.ajouter(["KS"], ["AD"]) == (["KS"], ["AD"])


class FauxDetecteur:
    """Renvoie toujours les mêmes détections."""
    zone = (160, 0, 480, 480)  # ligne joueur / croupier à y = 240

    def __init__(self, detections):
        self.detections = detections

    def detecter(self, frame):
        return self.detections


class FausseImage:
    shape = (480, 640, 3)


def test_scores_apres_stabilisation():
    detecteur = FauxDetecteur([_d("KS", 100), _d("7H", 150), _d("AD", 300)])
    suivi = SuiviCartes(detecteur, camera=None, stabilisateur=Stabilisateur(nb_images=3, minimum=2))
    assert suivi.analyser(FausseImage()) is False      # pas encore stable : rien ne change
    assert suivi.scores == (0, 0)
    assert suivi.analyser(FausseImage()) is True       # les mains ont changé
    assert suivi.mains == (["7H", "KS"], ["AD"])
    assert suivi.scores == (17, 11)


def test_pas_de_changement_si_memes_cartes():
    detecteur = FauxDetecteur([_d("KS", 100)])
    suivi = SuiviCartes(detecteur, camera=None, stabilisateur=Stabilisateur(nb_images=1, minimum=1))
    assert suivi.analyser(FausseImage()) is True
    assert suivi.analyser(FausseImage()) is False


def test_main_verrouillee_garde_une_carte_cachee():
    detecteur = FauxDetecteur([_d("KS", 100), _d("AD", 300)])
    suivi = SuiviCartes(detecteur, camera=None, stabilisateur=Stabilisateur(nb_images=1, minimum=1))
    suivi.analyser(FausseImage())
    suivi.verrouiller()
    detecteur.detections = []                          # la main du joueur cache les cartes
    assert suivi.analyser(FausseImage()) is False
    assert suivi.mains == (["KS"], ["AD"])
    assert suivi.scores == (10, 11)


def test_main_verrouillee_accepte_une_nouvelle_carte():
    detecteur = FauxDetecteur([_d("KS", 100)])
    suivi = SuiviCartes(detecteur, camera=None, stabilisateur=Stabilisateur(nb_images=1, minimum=1))
    suivi.analyser(FausseImage())
    suivi.verrouiller()
    detecteur.detections = [_d("7H", 150)]             # KS cachée, 7H ajoutée
    assert suivi.analyser(FausseImage()) is True
    assert suivi.mains == (["7H", "KS"], [])


def test_main_verrouillee_carte_ne_change_pas_de_cote():
    detecteur = FauxDetecteur([_d("KS", 100)])
    suivi = SuiviCartes(detecteur, camera=None, stabilisateur=Stabilisateur(nb_images=1, minimum=1))
    suivi.analyser(FausseImage())
    suivi.verrouiller()
    detecteur.detections = [_d("KS", 300)]             # vue de l'autre côté de la ligne
    assert suivi.analyser(FausseImage()) is False
    assert suivi.mains == (["KS"], [])


def test_main_deverrouillee_table_vide():
    detecteur = FauxDetecteur([_d("KS", 100)])
    suivi = SuiviCartes(detecteur, camera=None, stabilisateur=Stabilisateur(nb_images=1, minimum=1))
    suivi.analyser(FausseImage())
    suivi.verrouiller()
    suivi.deverrouiller()
    detecteur.detections = []
    assert suivi.analyser(FausseImage()) is True
    assert suivi.mains == ([], [])


def test_main_du_joueur_figee_pendant_le_tour_du_croupier():
    detecteur = FauxDetecteur([_d("KS", 100), _d("AD", 300)])
    suivi = SuiviCartes(detecteur, camera=None, stabilisateur=Stabilisateur(nb_images=1, minimum=1))
    suivi.analyser(FausseImage())
    suivi.verrouiller()
    suivi.figer_joueur()
    detecteur.detections = [_d("KS", 100), _d("5C", 150), _d("AD", 300), _d("6H", 350)]
    suivi.analyser(FausseImage())
    assert suivi.mains == (["KS"], ["6H", "AD"])        # 5C ignorée côté joueur


def test_deverrouiller_libere_aussi_la_main_du_joueur():
    detecteur = FauxDetecteur([_d("KS", 100)])
    suivi = SuiviCartes(detecteur, camera=None, stabilisateur=Stabilisateur(nb_images=1, minimum=1))
    suivi.verrouiller()
    suivi.figer_joueur()
    suivi.deverrouiller()
    suivi.analyser(FausseImage())
    assert suivi.mains == (["KS"], [])


def test_image_ignoree_quand_une_main_est_au_dessus_des_cartes():
    detecteur = FauxDetecteur([_d("KS", 100)])
    main_visible = [True]
    suivi = SuiviCartes(detecteur, camera=None, stabilisateur=Stabilisateur(nb_images=1, minimum=1),
                        pause=lambda: main_visible[0])
    assert suivi.analyser(FausseImage()) is False
    assert suivi.mains == ([], [])
    main_visible[0] = False
    assert suivi.analyser(FausseImage()) is True
    assert suivi.mains == (["KS"], [])



def _coin(nom, x, y, confiance=0.8):
    return Detection(nom, confiance, (x - 10, y - 10, x + 10, y + 10))


def test_distance_coins_mesuree_sur_une_carte_aux_deux_coins_lus_pareil():
    assert distance_coins([_coin("8D", 0, 0), _coin("8D", 60, 80)]) == 100
    assert distance_coins([_coin("8D", 0, 0), _coin("KS", 60, 80)]) is None


def test_carte_aux_deux_coins_lus_differemment_comptee_une_fois():
    # Une seule carte : coin du haut lu "8D", coin du bas lu "6D" (moins sûr)
    detections = [_coin("8D", 0, 0, 0.9), _coin("6D", 60, 80, 0.6)]
    assert [d.nom for d in fusionner_coins(detections, 100)] == ["8D"]


def test_cartes_en_escalier_pas_fusionnees():
    # Deux cartes qui se chevauchent : seul un coin de chacune est vu, et ils sont proches
    detections = [_coin("8D", 0, 0), _coin("KS", 20, 25)]
    assert len(fusionner_coins(detections, 100)) == 2


def test_carte_aux_deux_coins_vus_jamais_fusionnee():
    detections = [_coin("8D", 0, 0), _coin("8D", 60, 80), _coin("KS", 120, 160)]
    assert len(fusionner_coins(detections, 100)) == 3


def test_sans_distance_mesuree_rien_n_est_fusionne():
    detections = [_coin("8D", 0, 0), _coin("6D", 60, 80)]
    assert len(fusionner_coins(detections, None)) == 2


def test_suivi_apprend_la_distance_puis_fusionne():
    detecteur = FauxDetecteur([_coin("8D", 200, 20), _coin("8D", 260, 100)])
    suivi = SuiviCartes(detecteur, camera=None, stabilisateur=Stabilisateur(nb_images=1, minimum=1))
    suivi.analyser(FausseImage())
    detecteur.detections = [_coin("8D", 200, 20, 0.9), _coin("6D", 260, 100, 0.5)]
    suivi.analyser(FausseImage())
    assert suivi.mains == (["8D"], [])


def test_stabilisateur_toujours_vue_demande_toutes_les_images():
    stab = Stabilisateur(nb_images=3, minimum=2)
    stab.ajouter(["KS", "5C"], [])
    stab.ajouter(["KS", "5C"], [])
    assert stab.toujours_vues() == ([], [])            # historique pas encore plein
    stab.ajouter(["KS"], [])
    assert stab.toujours_vues() == (["KS"], [])        # 5C ratée une fois


def test_main_verrouillee_carte_fantome_jamais_ajoutee():
    detecteur = FauxDetecteur([_d("KS", 100)])
    suivi = SuiviCartes(detecteur, camera=None, stabilisateur=Stabilisateur(nb_images=3, minimum=2))
    suivi.verrouiller()
    for _ in range(3):
        suivi.analyser(FausseImage())
    assert suivi.mains == (["KS"], [])
    # 5C vue dans 2 images sur 3 : assez pour le vote, pas assez pendant le verrou
    for detections in ([_d("KS", 100), _d("5C", 150)], [_d("KS", 100), _d("5C", 150)], [_d("KS", 100)]):
        detecteur.detections = detections
        suivi.analyser(FausseImage())
    assert suivi.mains == (["KS"], [])


def test_reinitialiser_oublie_les_cartes_et_reverrouille():
    detecteur = FauxDetecteur([_d("KS", 100), _d("AD", 300)])
    suivi = SuiviCartes(detecteur, camera=None, stabilisateur=Stabilisateur(nb_images=3, minimum=2))
    for _ in range(3):
        suivi.analyser(FausseImage())
    suivi.verrouiller()
    suivi.figer_joueur()
    suivi.reinitialiser()
    assert suivi.mains == ([], [])
    assert suivi.scores == (0, 0)
    assert suivi.verrouille and not suivi.joueur_fige
    detecteur.detections = [_d("5C", 150)]
    for _ in range(3):
        suivi.analyser(FausseImage())
    assert suivi.mains == (["5C"], [])                  # les anciens votes sont oubliés
