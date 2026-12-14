import serial
import time
import threading
import sys
from dataclasses import dataclass

# Port de l'Arduino : COM5 sur l'ordinateur (Windows), /dev/ttyACM0 sur le Raspberry Pi.
# Pour lister les ports : python3 -m serial.tools.list_ports
PORT_SERIE = "COM5" if sys.platform == "win32" else "/dev/ttyACM0"

ser = serial.Serial(PORT_SERIE, 9600)

@dataclass
class Data:
    action: str
    moteur: bool
    nombre_tours: int
    buzzer: bool
    green_led: bool
    blue_led: bool
    red_led: bool

latest_data = None

def read_data() :
    data = ser.readline().decode().strip()
    action, moteur, nombre_tours, buzzer, green_led, blue_led, red_led = data.split(':')
    return action, moteur, nombre_tours, buzzer, green_led, blue_led, red_led

def read_from_serial():
    global latest_data
    try:
        ser.flush()
        while True:
            # Check if there is data available from Arduino
            if ser.in_waiting > 0:
                try:
                    action, moteur, nombre_tours, buzzer, green_led, blue_led, red_led = read_data()
                except ValueError:
                    # Ligne incomplète ou mal formée : on l'ignore au lieu d'arrêter la lecture série
                    continue
                # Lors d'un reset, on garde la dernière action et le dernier affichage
                if action == "Reset" and latest_data:
                    action = latest_data.action
                    nombre_tours = latest_data.nombre_tours
                latest_data = Data(
                    action=action,
                    moteur=(moteur == "1"),
                    nombre_tours=int(nombre_tours),
                    buzzer=(buzzer == "1"),
                    green_led=(green_led == "1"),
                    blue_led=(blue_led == "1"),
                    red_led=(red_led == "1"),
                )
                print(f"Action : {latest_data.action}, moteur actif : {latest_data.moteur}, nombre de tours : {latest_data.nombre_tours}, buzzer actif : {latest_data.buzzer} ")
                print(f"LED States - Green: {latest_data.green_led}, Blue: {latest_data.blue_led}, Red: {latest_data.red_led}")

            time.sleep(1)

    except KeyboardInterrupt:
        print("Exiting...")

    finally:
        ser.close()


def get_latest_data():
    return latest_data

# Contrôle de la LED verte
def set_green_led():
    print("Appel de set_green_led()")
    if latest_data and latest_data.green_led:
        ser.write(b'GREEN_LED_OFF\n')
    else:
        ser.write(b'GREEN_LED_ON\n')

# Contrôle de la LED bleue
def set_blue_led():
    print("Appel de set_blue_led()")
    if latest_data and latest_data.blue_led:
        ser.write(b'BLUE_LED_OFF\n')
    else:
        ser.write(b'BLUE_LED_ON\n')


# Contrôle de la LED rouge
def set_red_led():
    print("Appel de set_red_led()")
    if latest_data and latest_data.red_led:
        ser.write(b'RED_LED_OFF\n')
    else:
        ser.write(b'RED_LED_ON\n')

# Contrôle du buzzer
def set_buzzer(b):
    print("Appel de set_buzzer()")
    if latest_data and latest_data.buzzer:
        ser.write(b'BUZZER_OFF\n')
    else:
        ser.write(b'BUZZER_ON\n')

# Affichage du message sur l'écran LCD
def broadcast_lcd(message):
    print(f"Appel de broadcast_lcd({message})")
    if (message):
        ser.write(f'LCD:{message}\n'.encode())

# Envoie une action à l'Arduino
def faire_action(action):
    print(f"Appel de faire_action({action})")
    if (action):
        ser.write(f'ACTION:{action}\n'.encode())

# Mélodie de fin de partie sur le buzzer : "Gagne", "Perdu" ou "Push"
def jouer_melodie(melodie):
    print(f"Appel de jouer_melodie({melodie})")
    ser.write(f'MELODIE:{melodie}\n'.encode())

# Nouvelle main : l'Arduino distribue 4 cartes (environ 18 s)
def nouvelle_distribution():
    print("Appel de nouvelle_distribution()")
    ser.write(b'NOUVELLE_MAIN\n')

# Affiche les scores sur le 4 digit display : croupier à gauche, joueur à droite (ex. " 5:17")
def afficher_score(score_croupier, score_joueur):
    print(f"Appel de afficher_score({score_croupier}, {score_joueur})")
    ser.write(f'SCORE:{score_croupier}:{score_joueur}\n'.encode())

try:
    t = threading.Thread(target=read_from_serial)
    t.start()
except KeyboardInterrupt:
    print("Exiting...")

