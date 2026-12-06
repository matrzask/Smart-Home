"""Osobne generatory liczb losowych dla każdej części świata.

Każda część ma własny generator, więc np. akcje agentów albo zmiana poziomu szumu
nie przesuwają losowań mieszkańców ani pogody. Ten sam seed daje ten sam świat.

Random z ziarnem tekstowym jest powtarzalny między uruchomieniami Pythona
(nie zależy od PYTHONHASHSEED).
"""
import random

STREAMS = ("weather", "residents", "sensors", "faults", "commands")


def make_rngs(seed):
    return {name: random.Random(f"{seed}-{name}") for name in STREAMS}
