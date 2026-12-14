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
const int motorSpeed = 15; // RPM9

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

// Fonction pour distribuer une carte ou plusieurs cartes en fonction du nombre de tours spécifié
void distribute_card(int Xturn)
{
  motor.step(2048 * Xturn);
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
