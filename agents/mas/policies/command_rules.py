"""Polityka CommandAgenta: rozpoznawanie poleceń po słowach kluczowych (wariant klasyczny, bez LLM).

Słownik jest w config/commands.json. Wpis to początek słowa bez polskich znaków („zgas” pasuje do „zgaś”
i „zgasić”), „$” na końcu oznacza całe słowo, a kilka słów to kolejne słowa zdania.

Kolejność pracy:
  1. normalizacja tekstu i podział na części zdania („zgaś światło i opuść rolety” to dwie części),
  2. w każdej części: pokoje, urządzenia, czynność, liczba, scena,
  3. z części powstają intencje (faza3-specyfikacja, 3.2).
Część bez własnej czynności dokłada się do poprzedniej („zgaś światło w salonie i kuchni”).

Czego celowo nie robi: nie zgaduje przenośni ani narzekania bez polecenia, a warunków, godzin i wyjątków
(lista „unsupported”) nie wykonuje połowicznie. Wtedy zwraca pustą listę, czyli „nie zrozumiano”.
"""
import re
import unicodedata

from mas.house import DEVICES, ROOMS
from mas.policies.coordinator_rules import load_file

OPPOSITE = {"on": "off", "off": "on"}


def normalize(text):
    """'Zgaś światło, 21,5°C!' -> 'zgas swiatlo , 21.5 stopni c'. Przecinek zostaje, bo dzieli zdanie."""
    text = re.sub(r"(\d),(\d)", r"\1.\2", text.lower().replace("ł", "l"))
    text = unicodedata.normalize("NFKD", text.replace("°", " stopni ").replace("%", " procent "))
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"(?<!\d)\.|\.(?!\d)|[;:!?\n]", " , ", text)   # koniec zdania dzieli tak samo jak przecinek
    text = re.sub(r"(\d)([a-z])", r"\1 \2", text)                # „22st” -> „22 st”
    return " ".join(re.sub(r"[^a-z0-9., ]", " ", text.replace(",", " , ")).split())


def split_clauses(normalized):
    """Części zdania jako listy słów."""
    parts = re.split(r" ?, ?|\b(?:i|oraz|a|ale|potem|nastepnie)\b", normalized)
    return [p.split() for p in parts if p.split()]


def matches(words, stems):
    """Pozycje [(początek, długość)], w których słowa pasują do któregoś wpisu słownika."""
    found = []
    for stem in stems:
        parts = stem.split()
        for i in range(len(words) - len(parts) + 1):
            if all(w == p[:-1] if p.endswith("$") else w.startswith(p) for w, p in zip(words[i:], parts)):
                found.append((i, len(parts)))
    return sorted(found)


class CommandRules:
    def __init__(self, words, scenes):
        self.w = words      # config/commands.json
        self.scenes = scenes  # config/scenes.json (tylko zasięg scen)

    def decide(self, beliefs):
        normalized = normalize(beliefs["text"])
        bad = matches(normalized.split(), self.w["unsupported"])
        if bad:
            word = normalized.split()[bad[0][0]]
            return {"intents": [], "reason": f"słownik nie obsługuje „{word}” (warunki, czas, wyjątki, inne sprzęty)"}
        parts = self._join([self._read(c) for c in split_clauses(normalized)])
        intents = []
        for part in parts:
            for intent in self._intents(part, beliefs["room"]):
                if intent not in intents:
                    intents.append(intent)
        if not intents:
            return {"intents": [], "reason": "brak znanych słów kluczowych"}
        return {"intents": intents, "reason": "rozpoznano: " + ", ".join(_short(i) for i in intents)}

    # --- jedna część zdania ---

    def _read(self, words):
        """Co jest w części zdania. actions: urządzenie -> czynność (on/off/more/less/hold/None)."""
        w = self.w
        part = {"rooms": [r for r in ROOMS if matches(words, w["rooms"][r])],
                "everywhere": bool(matches(words, w["everywhere"])),
                "numbers": self._numbers(words), "keep": bool(matches(words, w["keep"])),
                "little": bool(matches(words, w["little"])), "much": bool(matches(words, w["much"])),
                "full": bool(matches(words, w["full"])),
                "audio_scene": next((s for s, stems in w["audio_scenes"].items() if matches(words, stems)), None),
                "scene": None, "release": False, "actions": {}, "verb": None}
        phrases = [m for stems in [w["keep"], *w["scenes"].values()] for m in matches(words, stems)]
        used = {i + k for i, length in phrases for k in range(length)}
        negations = [i for i, word in enumerate(words) if word == "nie" and i not in used]

        # czasownik ogólny („włącz”, „podnieś”) potrzebuje nazwy urządzenia, najwcześniejszy w zdaniu wygrywa
        verbs = sorted((i, verb) for verb, stems in w["verbs"].items() for i, _ in matches(words, stems))
        part["verb"] = verbs[0][1] if verbs else None
        negated = {i + 1 for i in negations}
        hits = {i for i, _ in verbs}

        named = [d for d in DEVICES if matches(words, w["devices"][d]["names"])]
        if part["verb"] == "off" and matches(words, w["everything"]["words"]):
            named += [d for d in w["everything"]["devices"] if d not in named]
        for device in DEVICES:
            spec = w["devices"][device]
            nouns = {i for i, _ in matches(words, spec["names"])}
            # słowa, które same wskazują urządzenie („ciszej”); „zgaś muzykę” nie dotyczy światła
            own = sorted((i, action) for action, stems in spec["words"].items() for i, _ in matches(words, stems)
                         if i not in nouns and (device in named or not named or i not in hits))
            if own:
                position, action = own[0]
            elif device in named and verbs:
                position, action = verbs[0][0], spec["verbs"].get(verbs[0][1])
            elif device in named:
                position, action = None, None
            else:
                continue
            hits.update(i for i, _ in own)
            if position in negated:                       # „nie gaś” = zostaw włączone, „nie podnoś” = nie ruszaj
                action, part["keep"] = OPPOSITE.get(action, "hold") if device != "blinds" else "hold", True
            part["actions"][device] = action
        if any(i + 1 not in hits for i in negations):     # „nie chcę ...”: nie wiemy, czego dotyczy zaprzeczenie
            part.update(actions={}, rooms=[], verb=None)
            return part
        if not any(self._has_order(part, d) for d in part["actions"]) and not negations:
            part["scene"] = next((s for s, stems in w["scenes"].items() if matches(words, stems)), None)
            part["release"] = bool(matches(words, w["release"])) or \
                bool(part["scene"] and part["verb"] in ("off", "close"))
        return part

    def _numbers(self, words):
        """[(liczba, jednostka '%'/'st'/None, czy względna: „o 2 stopnie”)]. Liczby słowne się sumują: 20 + 2."""
        out, i = [], 0
        while i < len(words):
            start, total = i, None
            while i < len(words):
                n = float(words[i]) if re.fullmatch(r"\d+(\.\d+)?", words[i]) else self._number_word(words[i])
                if n is None:
                    break
                total, i = (total or 0) + n, i + 1
            if total is None:
                i += 1
                continue
            rest = words[i:i + 1]
            unit = "%" if matches(rest, self.w["percent"]) else "st" if matches(rest, self.w["degrees"]) else None
            out.append((int(total) if total == int(total) else total, unit, start > 0 and words[start - 1] == "o"))
        return out

    def _number_word(self, word):
        n = self.w["number_words"].get(word)
        return n if n is not None or not word.startswith("polow") else self.w["number_words"]["polow"]

    def _number_for(self, part, device):
        """Liczba pasująca jednostką do urządzenia. „do połowy” to 50%."""
        unit, other = ("st", "%") if device == "thermostat" else ("%", "st")
        for value, found, relative in sorted(part["numbers"], key=lambda n: n[1] != unit):
            if found != other:
                return (50 if value == 0.5 and device != "thermostat" else value), found, relative
        if part["full"] and device != "thermostat":
            return 100, "%", False
        return None

    def _has_order(self, part, device):
        return bool(part["actions"].get(device) or part["keep"] or self._number_for(part, device))

    # --- składanie części ---

    def _join(self, parts):
        """Uzupełnia części, które same nie są poleceniem, tym, co padło obok."""
        out, waiting_rooms = [], []
        for part in parts:
            empty = not part["actions"] and not part["scene"] and not part["release"]
            named_room = part["rooms"] or part["everywhere"]
            before = out[-1] if out else None
            if empty:
                if before and named_room:            # „... w salonie i w kuchni”
                    before["rooms"] = before["rooms"] + part["rooms"]
                    before["everywhere"] = before["everywhere"] or part["everywhere"]
                elif named_room:                     # „w salonie, proszę, zgaś światło”
                    waiting_rooms += part["rooms"]
                if before and part["numbers"] and not before["numbers"]:  # „rolety w dół, do 30 procent”
                    before["numbers"] = part["numbers"]
                continue
            for device, action in part["actions"].items():
                if action is None and before and not self._has_order(part, device):
                    # „zgaś światło i muzykę”: czynność z poprzedniej części
                    inherited = self.w["devices"][device]["verbs"].get(before["verb"])
                    part["actions"][device] = inherited or next(iter(before["actions"].values()), None)
                    part["verb"], part["keep"] = part["verb"] or before["verb"], before["keep"]
                    if part["rooms"] and not before["rooms"]:
                        before["rooms"] = part["rooms"]
            if before and part["numbers"] and not any(self._has_order(before, d) for d in before["actions"]):
                before["numbers"] = part["numbers"]  # „ustaw światło i rolety na 50%”
            if not part["rooms"] and not part["everywhere"]:
                if waiting_rooms:
                    part["rooms"] = waiting_rooms
                elif before:                         # „w kuchni zgaś światło i włącz muzykę”
                    part["rooms"], part["everywhere"] = before["rooms"], before["everywhere"]
                    part["inherited_rooms"] = True
            waiting_rooms = []
            out.append(part)
        return out

    # --- część zdania -> intencje ---

    def _intents(self, part, spoken_room):
        everywhere = part["everywhere"] and not part["rooms"]  # nazwa pokoju jest dokładniejsza
        if part["release"]:
            return [{"intent": "release", "rooms": list(ROOMS) if everywhere else part["rooms"] or [spoken_room]}]
        if part["scene"]:
            whole = everywhere or self.scenes[part["scene"]]["scope"] == "house"
            rooms = [None] if whole else part["rooms"] or [spoken_room]
            return [{"intent": "scene", "scene": part["scene"], "room": r} for r in rooms]
        out = []
        for device in part["actions"]:
            rooms = [r for r in ROOMS if r in DEVICES[device]] if everywhere else part["rooms"] or [spoken_room]
            if part.get("inherited_rooms") and not set(rooms) & set(DEVICES[device]):
                rooms = [spoken_room]                # „zgaś światło w korytarzu i włącz muzykę”
            intent = self._device_intent(part, device)
            if intent:
                intent["rooms"] = rooms
                if part["keep"]:
                    intent["ttl_ticks"] = self.w["keep_ttl_ticks"]
                out.append(intent)
        return out

    def _device_intent(self, part, device):
        spec, action = self.w["devices"][device], part["actions"][device]
        number = self._number_for(part, device)
        sign = {"more": 1, "on": 1, "less": -1, "off": -1}.get(action)

        def adjust(delta):
            return {"intent": "adjust", "device": device, "rooms": [], "delta": delta}

        def put(value):
            return {"intent": "set", "device": device, "rooms": [], "value": value}

        if number and action != "hold" and not (action == "off" and device in ("light", "audio")):
            value, unit, relative = number
            if device == "thermostat" and action in ("more", "less") and value < spec["range"][0]:
                relative = True                      # „obniż temperaturę 2 stopnie” to zmiana, nie nastawa
            if not relative:
                return put(self._absolute(device, value))
            if sign is None or (unit is None and action in ("on", "off")):
                return None                          # „włącz światło o 20” to godzina, a tej nie obsługujemy
            return adjust(sign * value)
        if number and number[2]:
            return None
        if action in ("more", "less") or (action and device == "blinds" and part["little"] and not part["keep"]):
            return adjust(sign * spec["step"] * (0.5 if part["little"] else 2 if part["much"] else 1))
        if action == "hold" or (part["keep"] and action is None):
            # „zostaw światło” nie zmienia jasności; rolety i termostat zostają tam, gdzie są
            return put({"on": True}) if device in ("light", "audio") else adjust(0)
        if action == "on" and part["keep"] and device in ("light", "audio"):
            return put({"on": True})                 # „zostaw światło włączone”
        if action == "on" and device == "audio" and part["audio_scene"]:
            return put({"on": True, "scene": part["audio_scene"]})
        if action in ("on", "off"):
            return put(spec[f"{action}_value"])
        return None

    @staticmethod
    def _absolute(device, value):
        if device == "light":
            return {"on": True, "brightness": value} if value else {"on": False}
        if device == "audio":
            return {"on": True, "volume": value} if value else {"on": False}
        return value


def _short(intent):
    where = intent.get("rooms") or [intent.get("room") or "cały dom"]
    what = intent.get("scene") or intent.get("device") or "koniec sceny"
    return f"{what} ({', '.join(where)})"


def make(role, cfg):
    return CommandRules(load_file(cfg, "commands_file"), load_file(cfg, "scenes_file"))
