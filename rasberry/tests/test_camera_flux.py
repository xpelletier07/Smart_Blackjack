import io

from camera_flux import images_mjpeg


def _partie(jpeg):
    return b"--image\r\nContent-Type: image/jpeg\r\n\r\n" + jpeg + b"\r\n"


def test_decoupe_les_images_du_flux():
    flux = io.BytesIO(_partie(b"\xff\xd8un\xff\xd9") + _partie(b"\xff\xd8deux\xff\xd9")
                      + _partie(b"\xff\xd8trois\xff\xd9"))
    # La dernière image n'est rendue qu'à l'arrivée de la suivante (fin inconnue avant)
    assert list(images_mjpeg(flux, taille_bloc=7)) == [b"\xff\xd8un\xff\xd9", b"\xff\xd8deux\xff\xd9"]


def test_image_coupee_entre_deux_blocs():
    jpeg = bytes(range(256)) * 10
    flux = io.BytesIO(_partie(jpeg) + _partie(b"x"))
    assert next(images_mjpeg(flux, taille_bloc=100)) == jpeg
