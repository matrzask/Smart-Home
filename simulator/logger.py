"""Zapis przebiegu do runs/<run_id>/events.jsonl (jeden JSON w linii)."""
import json
import threading


class EventLog:
    def __init__(self, path):
        self.file = open(path, "w", encoding="utf-8")
        # Zapisują dwa wątki: pętla główna i wątek MQTT (odebrane komendy).
        self.lock = threading.Lock()

    def write(self, type_, tick=None, sim_time=None, **fields):
        """Pola wspólne (type, tick, sim_time) zawsze na początku linii."""
        event = {"type": type_}
        if tick is not None:
            event["tick"] = tick
            event["sim_time"] = sim_time
        event.update(fields)
        with self.lock:
            self.file.write(json.dumps(event, ensure_ascii=False) + "\n")

    def close(self):
        self.file.close()
