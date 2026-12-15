#include <LiquidCrystal.h>
#include <ezBuzzer.h>
#include <Stepper.h>
#include <TM1637Display.h>

LiquidCrystal lcd(2, 3, 4, 5, 6, 7);

#define CLK A4
#define DIO A5

TM1637Display display(CLK, DIO);

// Variables

unsigned long actionStartTime = 0;
bool actionEnCours = false;

// Compteur pour la fonctionnalitée secrète
int hitsConsecutifs = 0;

//// LED

// Boutons existants (travail des partenaires)
int buttonHitStand = 12;
int buttonDoubleSplit = 13;

// LEDs existantes (travail des partenaires)
int greenLed = 9;
int blueLed = 10;
int redLed = 8;

// Configuration moteur pas-à-pas 28BYJ-48 (moteur distribution)
const int stepsPerRevolution = 2048;
const int motorPin1 = A0;
const int motorPin2 = A1;
const int motorPin3 = A2;
const int motorPin4 = A3;

Stepper motor(stepsPerRevolution, motorPin1, motorPin3, motorPin2, motorPin4);
const int motorSpeed = 12; // tr/min — au-delà de ~15 tr/min, le 28BYJ-48 perd des pas

// Roue d'entraînement (option_stepper_v2/distributeur_stepper_v2.scad)
const float DIAMETRE_ROUE_MM = 50.0;                          // pneu_d : Ø avec la bande de colle/silicone
const float CIRCONFERENCE_ROUE_MM = PI * DIAMETRE_ROUE_MM;    // ≈ 157,1 mm parcourus par tour

// La roue touche la carte du dessus à ~55 mm de son bord arrière.
// IMPORTANT : la poussée doit rester PLUS COURTE que cette distance. Sinon, le bord
// arrière de la carte passe sous la roue et la roue se met à pousser la carte
// suivante (c'est ce qui faisait sortir plusieurs cartes à la fois).
const float DISTANCE_CONTACT_MM = 55.0;
const float DISTANCE_PAR_CARTE_MM = 48.0;  // ≈ 626 pas ; garder < DISTANCE_CONTACT_MM - 3

// Après la poussée, la roue recule un peu : la carte du dessous, entraînée par
// frottement avec celle du dessus, est ramenée dans le paquet.
const float RECUL_MM = 4.0;                // ≈ 52 pas
const int PAUSE_RECUL_MS = 150;

// Sens de rotation : la carte doit partir vers l'avant de la boîte (sortie).
// Le bas de la roue doit avancer vers la sortie, donc l'axe du moteur tourne
// dans le sens antihoraire vu du bout de l'axe (côté roue).
// Si la carte part vers l'arrière, mets +1 ici.
const int SENS_DISTRIBUTION = -1;

// Convertit une distance (mm) au bord de la roue en nombre de pas moteur
long mmVersPas(float distanceMm)
{
  return (long)(distanceMm / CIRCONFERENCE_ROUE_MM * stepsPerRevolution + 0.5);
}

const long PAS_PAR_CARTE = mmVersPas(DISTANCE_PAR_CARTE_MM);
const long PAS_RECUL = mmVersPas(RECUL_MM);

// Timings
int dureeLongPress = 500;
int dureeShortPress = 50;
int dureeDelay = 2000;

long hitStandPressTime = 0;
long doubleSplitPressTime = 0;
int hitStandPrev = LOW; // au repos = LOW
int doubleSplitPrev = LOW;

//// Buzzer
int buzzer_pin = 11;
ezBuzzer buzzer(buzzer_pin, BUZZER_TYPE_PASSIVE, HIGH);

void setup()
{
  Serial.begin(9600);
  lcd.begin(16, 2);

  // Configuration boutons
  pinMode(buttonHitStand, INPUT);
  pinMode(buttonDoubleSplit, INPUT);

  // Configuration LEDs
  pinMode(greenLed, OUTPUT);
  pinMode(blueLed, OUTPUT);
  pinMode(redLed, OUTPUT);

  // Configuration moteur
  motor.setSpeed(motorSpeed);

  // Configuration digit display
  display.setBrightness(0x0f);

  starting_distribution();
}

void starting_distribution()
{
  display.clear();

  lcd.clear();
  lcd.print("Smart Blackjack");
  lcd.setCursor(0, 1);
  lcd.print("Distributing...");
  affichage("Distribution", true, 4, false, false, false, false);

  distribute_card(1);
  delay(400);
  distribute_card(1);
  delay(400);
  distribute_card(1);
  delay(400);
  distribute_card(1);

  lcd.clear();
  lcd.print("Action:");
  reset();
}

void reset()
{
  digitalWrite(greenLed, LOW);
  digitalWrite(blueLed, LOW);
  digitalWrite(redLed, LOW);
  lcd.setCursor(0, 1);
  lcd.print("                ");
  affichage("Reset", false, 0, false, false, false, false);
}

// Melodie for Buzzer
// Hit : mélodie ascendante
const int melodyHitNotes[] = {
    523, 659, 784};

const int melodyHitDurations[] = {
    8, 8, 4};

// Stand : mélodie descendante
const int melodyStandNotes[] = {
    784, 523};

const int melodyStandDurations[] = {
    4, 2};

// Double
const int melodyDoubleNotes[] = {
    523, 659, 784};

const int melodyDoubleDurations[] = {
    8, 8, 4};
// Split
const int melodySplitNotes[] = {
    784, 523};

const int melodySplitDurations[] = {
    4, 2};

const int melodyEasterEggNotes[] = {
    262, 330, 392, 523, 392, 330, 262};

const int melodyEasterEggDurations[] = {
    8, 8, 8, 4, 8, 8, 2};

// Fin de partie, joueur gagne : fanfare de victoire qui monte jusqu'au do aigu
const int melodyGagneNotes[] = {
    392, 523, 659, 784, 1047, 1319, 1568, 1319, 1568, 2093};

const int melodyGagneDurations[] = {
    12, 12, 12, 12, 12, 12, 4, 8, 8, 2};

// Fin de partie, joueur perd : descente « game over » qui ralentit
const int melodyPerduNotes[] = {
    784, 740, 698, 659, 523, 392, 330, 262};

const int melodyPerduDurations[] = {
    8, 8, 8, 4, 8, 8, 4, 1};

// Push : « bof », deux allers-retours qui reviennent à la même note (égalité)
const int melodyPushNotes[] = {
    587, 523, 587, 523, 587};

const int melodyPushDurations[] = {
    8, 8, 8, 8, 2};

class Melody
{
private:
  const int *notes;
  const int *durations;
  int len;

public:
  Melody(const int melodyNotes[],
         const int melodyDurations[],
         int melodyLength)
  {
    notes = melodyNotes;
    durations = melodyDurations;
    len = melodyLength;
  }

  void play()
  {
    buzzer.playMelody(
        (int *)notes,
        (int *)durations,
        len);
  }
};

Melody melodyStand(
    melodyStandNotes,
    melodyStandDurations,
    sizeof(melodyStandNotes) / sizeof(melodyStandNotes[0]));

Melody melodyHit(
    melodyHitNotes,
    melodyHitDurations,
    sizeof(melodyHitNotes) / sizeof(melodyHitNotes[0]));

Melody melodyDouble(
    melodyDoubleNotes,
    melodyDoubleDurations,
    sizeof(melodyDoubleNotes) / sizeof(melodyDoubleNotes[0]));

Melody melodySplit(
    melodySplitNotes,
    melodySplitDurations,
    sizeof(melodySplitNotes) / sizeof(melodySplitNotes[0]));

Melody melodyEasterEgg(
    melodyEasterEggNotes,
    melodyEasterEggDurations,
    sizeof(melodyEasterEggNotes) / sizeof(melodyEasterEggNotes[0]));

Melody melodyGagne(
    melodyGagneNotes,
    melodyGagneDurations,
    sizeof(melodyGagneNotes) / sizeof(melodyGagneNotes[0]));

Melody melodyPerdu(
    melodyPerduNotes,
    melodyPerduDurations,
    sizeof(melodyPerduNotes) / sizeof(melodyPerduNotes[0]));

Melody melodyPush(
    melodyPushNotes,
    melodyPushDurations,
    sizeof(melodyPushNotes) / sizeof(melodyPushNotes[0]));

// Coupe le courant dans les bobines entre deux distributions
// (le moteur ne chauffe pas et la roue ne force pas sur le paquet)
void relacherMoteur()
{
  digitalWrite(motorPin1, LOW);
  digitalWrite(motorPin2, LOW);
  digitalWrite(motorPin3, LOW);
  digitalWrite(motorPin4, LOW);
}

// Fonction pour distribuer une ou plusieurs cartes.
// La rotation est calculée à partir du diamètre de la roue (voir mmVersPas).
void distribute_card(int nombreCartes)
{
  for (int i = 0; i < nombreCartes; i++)
  {
    motor.step(SENS_DISTRIBUTION * (int)PAS_PAR_CARTE);   // pousse la carte du dessus
    delay(PAUSE_RECUL_MS);
    motor.step(-SENS_DISTRIBUTION * (int)PAS_RECUL);      // recule : ramène la carte suivante
    relacherMoteur();
  }
}

// Fonction pour afficher les informations sur le port série
void affichage(String action, bool moteur, int nombre_tours, bool buzzer, bool greenLed, bool blueLed, bool redLed) {
  Serial.print(action);
  Serial.print(":");
  Serial.print(moteur);
  Serial.print(":");
  Serial.print(nombre_tours);
  Serial.print(":");
  Serial.print(buzzer);
  Serial.print(":");
  Serial.print(greenLed);
  Serial.print(":");
  Serial.print(blueLed);
  Serial.print(":");
  Serial.println(redLed);
}

// Fonction pour effectuer une action spécifique
void faireAction(String action)
{

  if (action == "Hit")
  {
    digitalWrite(greenLed, HIGH);
    lcd.setCursor(0, 1);
    lcd.print("Hit");
    
    hitsConsecutifs++;

    if (hitsConsecutifs == 3)
    {
      hitsConsecutifs = 0;

      digitalWrite(redLed, HIGH);
      digitalWrite(blueLed, HIGH);

      lcd.setCursor(0, 1);
      lcd.print("HOT STREAK!");
    }

    melodyHit.play();
    affichage("Hit", true, 1, true, true, false, false);
    distribute_card(1);
    actionStartTime = millis();
    actionEnCours = true;
  }
  else if (action == "Stand")
  {
    digitalWrite(redLed, HIGH);
    lcd.setCursor(0, 1);
    lcd.print("Stand");

    melodyStand.play();
    affichage("Stand", false, 0, true, false, false, true);
    actionStartTime = millis();
    actionEnCours = true;

    hitsConsecutifs = 0;
  }
  else if (action == "Double")
  {
    digitalWrite(blueLed, HIGH);
    lcd.setCursor(0, 1);
    lcd.print("Double");

    melodyDouble.play();
    affichage("Double", true, 1, true, false, true, false);
    distribute_card(1);
    actionStartTime = millis();
    actionEnCours = true;

    hitsConsecutifs = 0;
  }
  else if (action == "Split")
  {
    digitalWrite(greenLed, HIGH);
    digitalWrite(blueLed, HIGH);
    lcd.setCursor(0, 1);
    lcd.print("Split");

    melodySplit.play();
    affichage("Split", true, 2, true, true, true, false);
    distribute_card(1);
    delay(200);
    distribute_card(1);
    actionStartTime = millis();
    actionEnCours = true;

    hitsConsecutifs = 0;
  }
  else if (action == "Dealer")
  {
    // Tour du croupier : une carte à la fois, envoyée par blackjack.py
    lcd.setCursor(0, 1);
    lcd.print("Croupier tire");

    affichage("Dealer", true, 1, false, false, false, false);
    distribute_card(1);
    actionStartTime = millis();
    actionEnCours = true;
  }
  else if (action == "EasterEgg")
  {
    digitalWrite(redLed, HIGH);
    digitalWrite(blueLed, HIGH);
    lcd.setCursor(0, 1);
    lcd.print("Easter Egg");

    melodyEasterEgg.play();
    affichage("EasterEgg", false, 0, true, false, true, true);

    actionStartTime = millis();
    actionEnCours = true;
    
    hitsConsecutifs = 0;
  }
}

// Fonction principale de la boucle
void loop()
{
  buzzer.loop();

  // Lecture de l'état des boutons et gestion des actions en fonction de la durée d'appui
  int hitStandState = digitalRead(buttonHitStand);
  if (hitStandState == HIGH && hitStandPrev == LOW)
  {
    hitStandPressTime = millis(); // on vient d'appuyer
  }
  if (hitStandState == LOW && hitStandPrev == HIGH)
  {
    long duree = millis() - hitStandPressTime; // on vient de relâcher
    if (duree > dureeLongPress)
    {
      faireAction("Stand");
    }
    else if (duree > dureeShortPress)
    {
      faireAction("Hit");
    }
  }
  hitStandPrev = hitStandState;

  // Lecture de l'état du bouton Double/Split et gestion des actions en fonction de la durée d'appui
  int doubleSplitState = digitalRead(buttonDoubleSplit);
  if (doubleSplitState == HIGH && doubleSplitPrev == LOW)
  {
    doubleSplitPressTime = millis();
  }
  if (doubleSplitState == LOW && doubleSplitPrev == HIGH)
  {
    long duree = millis() - doubleSplitPressTime;
    if (duree > dureeLongPress)
    {
      faireAction("Split");
    }
    else if (duree > dureeShortPress)
    {
      faireAction("Double");
    }
  }
  doubleSplitPrev = doubleSplitState;
  if (actionEnCours && millis() - actionStartTime >= dureeDelay)
  {
    reset();
    actionEnCours = false;
  }

  // Lecture des commandes série envoyées par blackjack_utils.py (format "COMMANDE" ou "COMMANDE:valeur")
  if (Serial.available() > 0)
  {
    String ligne = Serial.readStringUntil('\n');
    ligne.trim();

    // Séparation de la commande et de la valeur
    String command = ligne;
    String valeur = "";
    int sep = ligne.indexOf(':');
    if (sep != -1)
    {
      command = ligne.substring(0, sep);
      valeur = ligne.substring(sep + 1);
    }

    if (command == "GREEN_LED_ON")
    {
      digitalWrite(greenLed, HIGH);
    }
    else if (command == "GREEN_LED_OFF")
    {
      digitalWrite(greenLed, LOW);
    }
    else if (command == "BLUE_LED_ON")
    {
      digitalWrite(blueLed, HIGH);
    }
    else if (command == "BLUE_LED_OFF")
    {
      digitalWrite(blueLed, LOW);
    }
    else if (command == "RED_LED_ON")
    {
      digitalWrite(redLed, HIGH);
    }
    else if (command == "RED_LED_OFF")
    {
      digitalWrite(redLed, LOW);
    }
    else if (command == "BUZZER_ON")
    {
      tone(buzzer_pin, 1000, 500);
    }
    else if (command == "BUZZER_OFF")
    {
      buzzer.stop();
    }
    else if (command == "LCD")
    {
      // "ligne 1|ligne 2" : le texte après | va sur la deuxième ligne
      lcd.clear();
      lcd.setCursor(0, 0);
      int sepLigne = valeur.indexOf('|');
      if (sepLigne != -1)
      {
        lcd.print(valeur.substring(0, sepLigne));
        lcd.setCursor(0, 1);
        lcd.print(valeur.substring(sepLigne + 1));
      }
      else
      {
        lcd.print(valeur);
      }
      // Le message reste affiché : on annule l'effacement prévu après une action
      actionEnCours = false;
    }
    else if (command == "NOUVELLE_MAIN")
    {
      // Nouvelle main : 4 cartes distribuées, comme au démarrage
      starting_distribution();
    }
    else if (command == "ACTION")
    {
      faireAction(valeur);
    }
    else if (command == "MELODIE")
    {
      // Fin de partie : valeur = "Gagne", "Perdu" ou "Push"
      if (valeur == "Gagne")
      {
        melodyGagne.play();
      }
      else if (valeur == "Perdu")
      {
        melodyPerdu.play();
      }
      else if (valeur == "Push")
      {
        melodyPush.play();
      }
    } else if (command == "SCORE") {
      // valeur = "croupier:joueur", affiché " 5:17" (croupier à gauche des deux-points)
      int sepScore = valeur.indexOf(':');
      int scoreCroupier = valeur.substring(0, sepScore).toInt();
      int scoreJoueur = valeur.substring(sepScore + 1).toInt();
      display.showNumberDecEx(scoreCroupier, 0b01000000, false, 2, 0); // 2 chiffres de gauche + deux-points
      display.showNumberDec(scoreJoueur, false, 2, 2);                // 2 chiffres de droite
    }
  }
}