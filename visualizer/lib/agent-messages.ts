// Rozmowy agentów (or/agents/+/msg) i ich statusy (or/agents/+/status).
// Treść pochodzi od agentów, więc każde pole może mieć zły typ albo go brakować:
// wszystko czytamy przez obj/str/int/list, a nieznaną treść pokazujemy jako JSON.
import { number, roomNames } from "./simulator";

type Fields = Record<string, unknown>;

export type AgentMessage = {
  performative: string;
  sender: string;
  receiver: string;
  reason: string;
  tick: number | null;
  content: Fields;
};
export type Conversation = {
  key: string;
  conversationId: string | null;
  roomState: boolean;
  tick: number | null;
  messages: AgentMessage[];
};
export type AgentStatus = { online: boolean; since: string | null };
export type AgentStatuses = Record<string, AgentStatus>;

const MAX_CONVERSATIONS = 60;
const MAX_ROOM_STATES = 60; // osobny limit, żeby stany pokoi nie wypychały rozmów
const MAX_MESSAGES = 60;

const obj = (x: unknown): Fields =>
  x && typeof x === "object" && !Array.isArray(x) ? (x as Fields) : {};
const list = (x: unknown): unknown[] => (Array.isArray(x) ? x : []);
const int = (x: unknown) => (Number.isInteger(x) ? (x as number) : null);
const isNumber = (x: unknown): x is number =>
  typeof x === "number" && Number.isFinite(x);
const short = (text: string) =>
  text.length > 300 ? `${text.slice(0, 300)}…` : text;
const str = (x: unknown) =>
  short(x == null ? "" : typeof x === "string" ? x : JSON.stringify(x));

let counter = 0;

/** Dokłada wiadomość do rozmowy o tym samym conversation_id albo zaczyna nową (najnowsze na początku). */
export function storeAgentMessage(current: Conversation[], event: unknown): Conversation[] {
  const { id, data } = obj(event);
  const fields = obj(data);
  const message: AgentMessage = {
    performative: str(fields.performative),
    sender: str(fields.sender),
    receiver: str(fields.receiver) || str(id),
    reason: str(fields.reason),
    tick: int(fields.tick),
    content: Object.keys(fields).length ? obj(fields.content) : { raw: data },
  };
  const conversationId = str(fields.conversation_id) || null;
  const index = conversationId === null
    ? -1
    : current.findIndex((entry) => entry.conversationId === conversationId);
  if (index >= 0) {
    const entry = current[index];
    const next = { ...entry, messages: [...entry.messages, message].slice(-MAX_MESSAGES) };
    return current.map((item, i) => (i === index ? next : item));
  }
  const entry: Conversation = {
    key: conversationId ?? `bez-id-${++counter}`,
    conversationId,
    roomState: message.content.type === "room_state",
    tick: message.tick,
    messages: [message],
  };
  let states = 0;
  let others = 0;
  return [entry, ...current].filter((item) =>
    item.roomState ? ++states <= MAX_ROOM_STATES : ++others <= MAX_CONVERSATIONS,
  );
}

/** Status agenta. Przy statusie zachowanym przez brokera nie wiemy, od kiedy obowiązuje. */
export function storeAgentStatus(
  current: AgentStatuses,
  event: unknown,
  simTime: string | null,
): AgentStatuses {
  const { id, data, retained } = obj(event);
  const status = obj(data).status;
  if (typeof id !== "string" || !id || (status !== "online" && status !== "offline")) return current;
  const online = status === "online";
  if (current[id]?.online === online) return current;
  return { ...current, [id]: { online, since: retained ? null : simTime } };
}

// --- nazwy ---

const ROOM_AGENT = "room_agent_";
export const agentGroups = [
  { label: "Pokoje", ids: Object.keys(roomNames).map((room) => `${ROOM_AGENT}${room}`) },
  {
    label: "Decyzje i urządzenia",
    ids: ["command_agent", "coordinator", "light_agent", "blinds_agent", "heating_agent", "audio_agent"],
  },
];
const agentNames: Record<string, string> = {
  command_agent: "Agent komend",
  coordinator: "Koordynator",
  light_agent: "Agent światła",
  blinds_agent: "Agent rolet",
  heating_agent: "Agent ogrzewania",
  audio_agent: "Agent audio",
  all: "wszyscy",
};
/** own(): zwykłe names[klucz] dla klucza „constructor” zwróciłoby funkcję zamiast undefined. */
const own = (names: Record<string, string>, key: string) =>
  Object.hasOwn(names, key) ? names[key] : undefined;
const room = (id: unknown) => own(roomNames, str(id)) ?? str(id);

export const agentName = (id: string) =>
  !id
    ? "nieznany agent"
    : id.startsWith(ROOM_AGENT)
      ? `Agent pokoju ${room(id.slice(ROOM_AGENT.length))}`
      : (own(agentNames, id) ?? id);

const performativeNames: Record<string, string> = {
  propose: "propozycja",
  accept: "zgoda",
  reject: "odmowa",
  request: "prośba",
  inform: "informacja",
};
export const performativeName = (id: string) => own(performativeNames, id) ?? "nieznany rodzaj";

/** Przebieg rozmowy w jednym wierszu: „prośba ×4 → zgoda ×3 → informacja”. */
export function conversationFlow(messages: AgentMessage[]) {
  const steps: { name: string; count: number }[] = [];
  for (const message of messages) {
    const name = performativeName(message.performative);
    const last = steps.at(-1);
    if (last?.name === name) last.count++;
    else steps.push({ name, count: 1 });
  }
  return steps.map(({ name, count }) => (count > 1 ? `${name} ×${count}` : name)).join(" → ");
}

const priorityNames: Record<string, string> = {
  safety: "bezpieczeństwo",
  command: "komenda",
  comfort: "komfort",
  energy: "oszczędzanie energii",
};
const deviceNames: Record<string, string> = {
  light: "Światło",
  blinds: "Rolety",
  thermostat: "Ogrzewanie",
  audio: "Audio",
};
const audioScenes: Record<string, string> = {
  music: "muzyka",
  movie: "film",
  news: "wiadomości",
  off: "cisza",
};
const modeNames: Record<string, string> = {
  OCCUPIED: "ktoś jest",
  EMPTY: "pusto",
  NIGHT: "noc",
  MOVIE: "film",
  UNKNOWN: "nie wiadomo",
};
const sensorStatus: Record<string, string> = {
  stale: "spóźnia się",
  offline: "milczy",
  frozen: "zamrożony",
};
const priority = (x: unknown) => own(priorityNames, str(x)) ?? str(x);

const splitActuator = (id: string) => {
  const at = id.indexOf("_");
  return at < 0 ? [id, ""] : [id.slice(0, at), id.slice(at + 1)];
};
const deviceName = (actuatorId: unknown) => {
  const [kind, where] = splitActuator(str(actuatorId));
  const name = own(deviceNames, kind);
  return name ? `${name} (${room(where)})` : str(actuatorId) || "urządzenie";
};

const percent = (x: number) => `${number(x, Number.isInteger(x) ? 0 : 1)}%`;
/** Zły typ pokazujemy dosłownie, bo to właśnie on tłumaczy odrzucenie. */
const amount = (x: unknown) => (isNumber(x) ? percent(x) : str(x));

/** Wartość po ludzku: „Światło 20%”, „Nastawa 22 °C”. Nieznana wartość zostaje jako JSON. */
function valueText(actuatorId: unknown, value: unknown): string {
  const [kind] = splitActuator(str(actuatorId));
  const fields = obj(value);
  const readable = typeof fields.on === "boolean" || fields.on === undefined;
  if (kind === "light" && readable && Object.keys(fields).length) {
    if (fields.on === false) return "Światło wyłączone";
    const parts = [
      fields.brightness !== undefined
        ? `Światło ${amount(fields.brightness)}`
        : fields.on === true ? "Światło włączone" : "Światło",
    ];
    if (fields.color !== undefined) parts.push(`kolor ${str(fields.color)}`);
    return parts.join(", ");
  }
  if (kind === "blinds" && isNumber(value))
    return value === 0
      ? "Rolety zasłonięte"
      : value === 100 ? "Rolety odsłonięte" : `Rolety odsłonięte w ${percent(value)}`;
  if (kind === "thermostat" && isNumber(value))
    return `Nastawa ${number(value, Number.isInteger(value) ? 0 : 1)} °C`;
  if (kind === "audio" && readable && Object.keys(fields).length) {
    if (fields.on === false) return "Audio wyłączone";
    const parts = [fields.on === true ? "Audio włączone" : "Audio"];
    if (fields.scene !== undefined) parts.push(own(audioScenes, str(fields.scene)) ?? str(fields.scene));
    if (fields.volume !== undefined) parts.push(`głośność ${amount(fields.volume)}`);
    return parts.join(", ");
  }
  const name = own(deviceNames, kind) ?? "Wartość";
  return value === undefined ? name : `${name}: ${str(value)}`;
}

const inRoom = (actuatorId: unknown, value: unknown) =>
  `${valueText(actuatorId, value)} (${room(splitActuator(str(actuatorId))[1])})`;

// Kody odrzuceń (<kod>:<pole>) z contracts/api.md.
const codeNames: Record<string, string> = {
  invalid_json: "nieczytelna wiadomość",
  unknown_actuator: "nieznane urządzenie",
  unknown_room: "nieznany pokój",
  no_such_device: "w tym pokoju nie ma takiego urządzenia",
  missing_field: "brakuje pola",
  invalid_value: "nieprawidłowa wartość",
  out_of_range: "wartość poza zakresem",
  stale_command: "rozkaz dotarł za późno",
  stale_decision: "decyzja jest nieaktualna",
  priority_conflict: "obowiązuje ważniejsze ustalenie",
  unsafe: "niebezpieczne dla domowników",
};
const codeFields: Record<string, string> = {
  setpoint: "nastawa",
  position: "położenie rolet",
  brightness: "jasność",
  color: "kolor",
  volume: "głośność",
  scene: "scena",
  on: "włącz/wyłącz",
  light_off_occupied: "gaszenie światła, gdy ktoś jest w pokoju",
  setpoint_occupied: "za zimno, gdy ktoś jest w pokoju",
  setpoint_night: "za ciepło w nocy",
};
/** „out_of_range:setpoint” → „wartość poza zakresem: nastawa [out_of_range:setpoint]”; zwykły tekst bez zmian. */
export function reasonText(reason: string) {
  const [code, ...rest] = reason.split(":");
  const name = own(codeNames, code);
  if (!name) return reason;
  const field = rest.join(":");
  const detail = field === "tick" && code.startsWith("stale")
    ? ""
    : (own(codeFields, field) ?? own(priorityNames, field) ?? field);
  return `${name}${detail ? `: ${detail}` : ""} [${reason}]`;
}

const rejectedLines = (items: unknown) =>
  list(items).map((item) => {
    const { actuator_id, reason } = obj(item);
    return `Odrzucone: ${deviceName(actuator_id)}, powód: ${reasonText(str(reason)) || "nie podano"}`;
  });
const acceptedLine = (items: unknown) =>
  list(items).length ? [`Przyjęte: ${list(items).map(deviceName).join(", ")}`] : [];

function intentText(item: unknown) {
  const { intent, scene, device, value, delta, rooms, room: where } = obj(item);
  const places = Array.isArray(rooms)
    ? rooms.map(room).join(", ")
    : where == null ? "cały dom" : room(where);
  if (intent === "scene") return `Scena ${str(scene)}: ${places}`;
  if (intent === "set") return `${valueText(device, value)}: ${places}`;
  if (intent === "adjust")
    return `${own(deviceNames, str(device)) ?? str(device)}, zmiana o ${isNumber(delta) && delta > 0 ? "+" : ""}${str(delta)}: ${places}`;
  if (intent === "release") return `Powrót do automatu: ${places}`;
  return str(item);
}

const commandStatus: Record<string, string> = {
  done: "wykonana",
  partial: "wykonana częściowo",
  failed: "niewykonana",
};
const faultStatus: Record<string, string> = {
  stuck: "nie reaguje na rozkazy",
  rejected: "rozkaz odrzucony",
  ok: "znowu działa",
};

/** Treść wiadomości po jednej rzeczy w wierszu. Nieznany typ → JSON. */
export function contentLines(c: Fields): string[] {
  switch (c.type) {
    case "room_state": {
      const parts = [`${room(c.room)}: ${own(modeNames, str(c.mode)) ?? str(c.mode)}`];
      if (isNumber(c.p_occupied)) parts.push(`obecność ${percent(Math.round(c.p_occupied * 100))}`);
      if (isNumber(c.temp_c)) parts.push(`${number(c.temp_c)} °C`);
      if (isNumber(c.lux)) parts.push(`${number(c.lux, 0)} lx`);
      if (c.window_open === true) parts.push("okno otwarte");
      for (const [label, status] of [
        ["termometr", c.temp_status],
        ["czujnik ruchu", c.motion_status],
        ["czujnik światła", c.lux_status],
      ]) {
        const name = own(sensorStatus, str(status));
        if (name) parts.push(`${label} ${name}`);
      }
      return [parts.join(", ")];
    }
    case "intent":
      return list(c.intents).map(intentText);
    case "not_understood":
      return [`Nie rozumiem: „${str(c.text)}” (${room(c.room)})`];
    case "settings":
      return list(c.actions).map((item) => {
        const action = obj(item);
        return inRoom(action.actuator_id, action.value);
      });
    case "settings_result":
      return [...acceptedLine(c.accepted), ...rejectedLines(c.rejected)];
    case "proposal":
    case "decision":
      return [`${inRoom(c.actuator_id, c.value)}, priorytet: ${priority(c.priority)}`];
    case "device_fault":
      return [
        `${deviceName(c.actuator_id)}: ${own(faultStatus, str(c.status)) ?? str(c.status)}`,
        ...(c.detail ? [reasonText(str(c.detail))] : []),
      ];
    case "manual_change":
      return [`Domownik ustawił sam: ${inRoom(c.actuator_id, c.value)}`];
    case "claims":
      return list(c.claims).map((item) => {
        const claim = obj(item);
        return `${inRoom(claim.actuator_id, claim.value)}, ${priority(claim.priority)}, do kroku ${str(claim.until_tick)}`;
      });
    case "scene":
      return [`${c.scene == null ? "Koniec sceny" : `Scena ${str(c.scene)}`}: ${c.room == null ? "cały dom" : room(c.room)}`];
    case "command_result":
      return [
        `Komenda ${own(commandStatus, str(c.status)) ?? str(c.status)}`,
        ...acceptedLine(c.accepted),
        ...rejectedLines(c.rejected),
      ];
    default:
      return Object.keys(c).length ? [str(c)] : [];
  }
}

/** Co z czym się zderzyło i kto wygrał. Brak konfliktu → []. */
export function conflictLines(message: AgentMessage): string[] {
  const conflict = obj(message.content.conflict);
  if (!Object.keys(conflict).length) return [];
  const won = message.performative === "accept" ? "propozycja" : "wcześniejsze ustalenie";
  const origin = conflict.source ? agentName(str(conflict.source)) : "";
  const why = str(conflict.reason);
  const source = origin && !why.startsWith(origin) ? [origin, why].filter(Boolean).join(", ") : why;
  return [
    `Konflikt: propozycja (${priority(message.content.priority)}) kontra ustalenie (${priority(conflict.priority)}). Wygrywa ${won}.`,
    ...(source ? [`Ustalenie: ${source}`] : []),
  ];
}

// --- podsumowanie rozmowy ---

export type Tone = "ok" | "bad" | "warn" | "wait";
export type Summary = {
  title: string;
  who: string;
  reason: string;
  details: string[];
  badge: { tone: Tone; label: string } | null;
};

const waiting = { tone: "wait" as const, label: "Czeka" };
const outcomes: Record<string, { tone: Tone; label: string }> = {
  done: { tone: "ok", label: "Wykonano" },
  partial: { tone: "warn", label: "Wykonano częściowo" },
  failed: { tone: "bad", label: "Nie wykonano" },
};

/** Wynik samych ustawień (bez komendy): czeka, dopóki każdy agent urządzeń nie odpowie. */
function settingsBadge(messages: AgentMessage[]) {
  const asked = messages.filter((m) => m.content.type === "settings").length;
  const results = messages.filter((m) => m.content.type === "settings_result");
  if (results.length < asked) return waiting;
  const rejected = results.flatMap((m) => list(m.content.rejected)).length;
  const accepted = results.flatMap((m) => list(m.content.accepted)).length;
  return outcomes[!rejected ? "done" : accepted ? "partial" : "failed"];
}

export function summarize({ messages }: Conversation): Summary {
  const find = (type: string) => messages.find((m) => m.content.type === type);
  const first = messages[0];
  const base: Summary = {
    title: "",
    who: `${agentName(first.sender)} → ${agentName(first.receiver)}`,
    reason: first.reason,
    details: [],
    badge: null,
  };

  const proposal = find("proposal") ?? find("decision");
  if (proposal) {
    const answer = messages.find(
      (m) => m !== proposal && (m.performative === "accept" || m.performative === "reject"),
    ) ?? (proposal.content.type === "decision" ? proposal : undefined);
    return {
      ...base,
      title: inRoom(proposal.content.actuator_id, proposal.content.value),
      details: answer
        ? [
            ...conflictLines(answer),
            ...(answer.performative === "reject" ? [`${agentName(answer.sender)}: ${reasonText(answer.reason)}`] : []),
          ]
        : [],
      badge: !answer
        ? waiting
        : answer.performative === "accept"
          ? { tone: "ok", label: "Przyjęta" }
          : { tone: "bad", label: "Odrzucona" },
    };
  }

  const intent = find("intent");
  const settings = find("settings");
  if (intent || settings) {
    const result = find("command_result");
    const status = str(result?.content.status);
    const refusal = messages.find((m) => m.performative === "reject" && m.content.type !== "settings_result");
    return {
      ...base,
      title: intent
        ? `Komenda „${str(intent.content.text)}” (${room(intent.content.room)})`
        : settings?.content.scene
          ? `Scena ${str(settings.content.scene)} (${room(settings.content.room)})`
          : "Ustawienia urządzeń",
      details: result
        ? rejectedLines(result.content.rejected)
        : refusal
          ? [`${agentName(refusal.sender)}: ${reasonText(refusal.reason)}`]
          : messages.flatMap((m) => (m.content.type === "settings_result" ? rejectedLines(m.content.rejected) : [])),
      badge: result
        ? (own(commandStatus, status) ? outcomes[status] : { tone: "warn", label: status || "Wynik nieznany" })
        : refusal ? outcomes.failed : intent ? waiting : settingsBadge(messages),
    };
  }

  const lines = contentLines(first.content);
  const type = str(first.content.type);
  return {
    ...base,
    title: lines[0] ?? (performativeName(first.performative)),
    details: lines.slice(1),
    badge: type === "device_fault"
      ? first.content.status === "ok" ? { tone: "ok", label: "Sprawne" } : { tone: "bad", label: "Awaria" }
      : type === "not_understood"
        ? { tone: "bad", label: "Nie zrozumiano" }
        : first.performative === "reject"
          ? { tone: "bad", label: "Odmowa" }
          : null,
  };
}

/** Czy rozmowa dotyczy pokoju. Scena na cały dom (room: null) pasuje do każdego. */
export function concernsRoom({ messages }: Conversation, roomId: string): boolean {
  const ends = (id: unknown) => str(id).endsWith(`_${roomId}`);
  const inContent = (c: Fields): boolean =>
    c.room === roomId ||
    (c.type === "scene" && c.room === null) ||
    ends(c.actuator_id) ||
    list(c.rooms).includes(roomId) ||
    [c.actions, c.claims, c.rejected, c.intents].some((items) => list(items).some((item) => inContent(obj(item)))) ||
    list(c.accepted).some(ends);
  return messages.some((m) => inContent(m.content) || m.sender === `${ROOM_AGENT}${roomId}`);
}
