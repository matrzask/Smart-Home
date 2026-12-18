import type { Decision } from "@/lib/agent-decisions";
import { number, roomName, time } from "@/lib/simulator";
import { Icon } from "./ui-icon";

const devices: Record<string, string> = {
  thermostat: "Termostat",
  blinds: "Rolety",
  light: "Oświetlenie",
  audio: "Audio",
};

function device(decision: Decision) {
  const separator = decision.actuator.indexOf("_");
  const kind = decision.actuator.slice(0, separator);
  return Object.hasOwn(devices, kind)
    ? { label: devices[kind], room: decision.actuator.slice(separator + 1), kind }
    : { label: decision.actuator, room: "", kind: "" };
}

export function AgentDecisions({ decisions, room }: { decisions: Decision[]; room: string }) {
  const visible = decisions.filter((entry) => room === "all" || device(entry).room === room);
  return (
    <>
      <div className="event-list" aria-label="Ostatnie decyzje agentów">
        {visible.length ? visible.map((entry) => {
          const { label, room, kind } = device(entry);
          const { action, result } = entry;
          const value = typeof action?.value === "number" && kind === "thermostat"
            ? `${number(action.value)} °C`
            : typeof action?.value === "number" && kind === "blinds"
              ? `${number(action.value)}%`
              : JSON.stringify(action?.value);
          return (
            <article key={entry.id} className="event-row">
              <span className={`event-icon ${!result ? "device" : result.accepted ? "presence" : "fault"}`}>
                <Icon name={!result ? "bolt" : result.accepted ? "check" : "alert"} size={16} />
              </span>
              <div className="event-copy">
                <div className="event-meta">
                  <span>{entry.agent}</span>
                  {result && <time dateTime={result.sim_time}>{time(result.sim_time)}</time>}
                </div>
                <h3>{label}{action && ` → ${value}`}</h3>
                {room && <span className="room-tag">{roomName(room)}</span>}
                <p>Uzasadnienie: {action?.reason ?? "Nie odebrano komendy."}</p>
                <p><strong>{!result ? "Oczekuje" : result.accepted ? "Przyjęta" : `Odrzucona — ${result.reason}`}</strong></p>
                <p>Krok decyzji: {entry.tick}{result && ` · krok walidacji: ${result.tick}`}</p>
              </div>
            </article>
          );
        }) : (
          <div className="empty-journal">
            <h3>Brak decyzji agentów</h3>
            <p>Odebrane akcje agentów i odpowiedzi symulatora pojawią się tutaj.</p>
          </div>
        )}
      </div>
      <div className="journal-footer">
        <span>{visible.length} decyzji · maks. 60</span>
        <span>Najnowsze na górze</span>
      </div>
      <p className="journal-note">Przyjęcie akcji przez symulator nie potwierdza jej wykonania przez urządzenie.</p>
    </>
  );
}
