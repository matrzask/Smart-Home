import { agentGroups, agentName, type AgentStatuses } from "@/lib/agent-messages";
import { time } from "@/lib/simulator";
import { Icon } from "./ui-icon";

/** Kto działa, a kto nie: 12 agentów MAS i ewentualni dodatkowi, którzy zgłosili status. */
export function AgentsStrip({ statuses, connected }: { statuses: AgentStatuses; connected: boolean }) {
  const expected = agentGroups.flatMap((group) => group.ids);
  const others = Object.keys(statuses).filter((id) => !expected.includes(id));
  const groups = others.length ? [...agentGroups, { label: "Inni", ids: others }] : agentGroups;
  const running = expected.filter((id) => statuses[id]?.online).length;
  const stopped = expected.filter((id) => statuses[id]?.online === false).length;

  return (
    <section className="agents-strip" aria-label="Agenci">
      <div className="agents-summary" role="status">
        <span className="residents-label">
          <Icon name="people" size={17} />
          Agenci
        </span>
        <strong className={stopped ? "has-stopped" : ""}>
          {connected ? `Działa ${running} z ${expected.length}` : "Brak połączenia"}
        </strong>
      </div>
      {groups.map((group) => (
        <div className="agents-group" key={group.label}>
          <span>{group.label}</span>
          <ul>
            {group.ids.map((id) => {
              const status = statuses[id];
              const [tone, label] = !status
                ? ["unknown", "nie zgłosił się"]
                : status.online
                  ? ["online", "działa"]
                  : ["offline", `nie działa${status.since ? ` od ${time(status.since)}` : ""}`];
              return (
                <li key={id} className={tone} title={id}>
                  <span className="agent-dot" />
                  <strong>{agentName(id).replace("Agent pokoju ", "")}</strong>
                  <small>{label}</small>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </section>
  );
}
