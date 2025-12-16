import io
import os
import contextlib
import pygame

_mixer_ready = False

def init_mixer(freq: int = 16000, channels: int = 1, buffer: int = 1024, driver: str = None):
    global _mixer_ready
    if _mixer_ready:
        return
    if driver:
        os.environ["SDL_AUDIODRIVER"] = driver
    pygame.mixer.init(frequency=freq, size=-16, channels=channels, buffer=buffer)
    pygame.init()
    _mixer_ready = True
    print(f"[mixer] initialized (driver={os.environ.get('SDL_AUDIODRIVER','auto')}, {freq}Hz/{channels}ch)")

def play_bytes(audio_bytes: bytes, fmt_hint: str = "mp3"):

    init_mixer()
    bio = io.BytesIO(audio_bytes)
    pygame.mixer.music.load(bio, namehint=fmt_hint)
    pygame.mixer.music.play()

    clock = pygame.time.Clock()
    while pygame.mixer.music.get_busy():
        clock.tick(10)

def play_audio_file(path: str, fmt_hint: str = "mp3"):

    init_mixer()
    pygame.mixer.music.load(path, namehint=fmt_hint)
    pygame.mixer.music.play()

    clock = pygame.time.Clock()
    while pygame.mixer.music.get_busy():
        clock.tick(10)

def stop():
    if _mixer_ready:
        with contextlib.suppress(Exception):
            pygame.mixer.music.stop()

def busy() -> bool:
    return _mixer_ready and pygame.mixer.music.get_busy()