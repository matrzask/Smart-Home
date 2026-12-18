export type Room = {
  temp_c: number;
  lux: number;
  lamp: { on: boolean; brightness: number; color: string };
  blinds_pos: number | null;
  blinds_target: number | null;
  setpoint_c: number | null;
  heater_u: number;
  window_open: boolean | null;
  door_open: boolean;
  audio: { on: boolean; volume: number; scene: string } | null;
  occupants: string[];
  motion_true: boolean;
};

export type Fault = {
  fault: string;
  target: string;
  until_tick: number;
  source: string;
};

export type SimulatorMessage = {
  tick: number;
  sim_time: string;
  state: {
    rooms: Record<string, Room>;
    residents: Record<
      string,
      { location: string; activity: string; pref_now_c: number | null }
    >;
    weather: {
      t_out_c: number;
      cloud: number;
      rain: number;
      outdoor_lux: number;
    };
    energy_total_kwh: number;
    cost_total_pln: number;
    price_pln_kwh: number;
    tariff_zone: string;
    faults_active: Fault[];
  };
};

export const roomNames: Record<string, string> = {
  salon: "Salon",
  kuchnia: "Kuchnia",
  sypialnia: "Sypialnia",
  pokoj_dziecka: "Pokój dziecka",
  lazienka: "Łazienka",
  korytarz: "Korytarz",
};
export const residentNames: Record<string, string> = {
  rodzic_1: "Rodzic 1",
  rodzic_2: "Rodzic 2",
  dziecko: "Dziecko",
};
export const faultTypes = ["sensor_freeze", "sensor_offline", "actuator_stuck"] as const;
export type FaultType = (typeof faultTypes)[number];
export const faultNames: Record<string, string> = {
  sensor_freeze: "Zamrożony odczyt",
  sensor_offline: "Czujnik offline",
  actuator_stuck: "Zablokowany aktuator",
};

export function roomFaultTargets(roomId: string, room: Room, fault: FaultType) {
  const devices: [string, string, boolean?][] = fault === "actuator_stuck"
    ? [
        ["light", "Lampa"],
        ["blinds", "Rolety", room.blinds_pos != null],
        ["thermostat", "Termostat", room.setpoint_c != null],
        ["audio", "Głośnik", room.audio != null],
      ]
    : [
        ["temp", "Temperatura"],
        ["motion", "Ruch"],
        ["lux", "Natężenie światła"],
        ["door", "Drzwi"],
        ["light_level", "Poziom lampy"],
        ["window", "Okno", room.window_open != null],
        ["blinds", "Pozycja rolet", room.blinds_pos != null],
        ["setpoint", "Nastawa termostatu", room.setpoint_c != null],
        ["audio_volume", "Głośność", room.audio != null],
      ];
  return devices
    .filter(([, , available = true]) => available)
    .map(([kind, label]) => ({ id: `${kind}_${roomId}`, label }));
}
export const roomName = (id: string) =>
  roomNames[id] ?? id.replaceAll("_", " ");
export const number = (value: number | null | undefined, digits = 1) =>
  typeof value === "number" && Number.isFinite(value)
    ? value.toLocaleString("pl-PL", {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
      })
    : "—";
export const time = (iso: string) => iso.slice(11, 16);

// Reject older two-room logs and incomplete payloads before rendering live data.
export function isSimulatorMessage(value: unknown): value is SimulatorMessage {
  if (!value || typeof value !== "object") return false;
  const message = value as SimulatorMessage;
  const state = message.state;
  return (
    Number.isInteger(message.tick) &&
    typeof message.sim_time === "string" &&
    Number.isFinite(Date.parse(message.sim_time)) &&
    !!state &&
    !!state.rooms &&
    typeof state.rooms === "object" &&
    Object.keys(state.rooms).length > 0 &&
    Object.values(state.rooms).every(
      (room) =>
        !!room &&
        typeof room.temp_c === "number" &&
        typeof room.lux === "number" &&
        !!room.lamp &&
        typeof room.lamp.on === "boolean" &&
        typeof room.lamp.brightness === "number" &&
        Array.isArray(room.occupants) &&
        room.occupants.every((id) => typeof id === "string") &&
        typeof room.heater_u === "number" &&
        (room.audio === null ||
          (!!room.audio && typeof room.audio.on === "boolean")),
    ) &&
    !!state.weather &&
    !!state.residents &&
    typeof state.residents === "object" &&
    Object.values(state.residents).every(
      (resident) => !!resident && typeof resident.location === "string",
    ) &&
    typeof state.energy_total_kwh === "number" &&
    typeof state.cost_total_pln === "number" &&
    Array.isArray(state.faults_active) &&
    state.faults_active.every(
      (fault) =>
        !!fault &&
        typeof fault.target === "string" &&
        typeof fault.fault === "string",
    )
  );
}

export type ObservedEvent = {
  id: string;
  tick: number;
  simTime: string;
  room?: string;
  kind: "system" | "device" | "presence" | "fault";
  title: string;
  detail: string;
};

export function stateChanges(
  previous: SimulatorMessage | null,
  next: SimulatorMessage,
): ObservedEvent[] {
  const events: ObservedEvent[] = [];
  const add = (
    kind: ObservedEvent["kind"],
    title: string,
    detail: string,
    room?: string,
  ) => {
    events.push({
      id: `${next.tick}-${events.length}`,
      tick: next.tick,
      simTime: next.sim_time,
      kind,
      title,
      detail,
      room,
    });
  };
  if (
    !previous ||
    next.tick < previous.tick ||
    next.sim_time < previous.sim_time
  ) {
    add(
      "system",
      previous ? "Nowy przebieg symulacji" : "Odebrano stan domu",
      "Podgląd rzeczywistego stanu symulatora.",
    );
    for (const fault of next.state.faults_active) {
      add(
        "fault",
        faultNames[fault.fault] ?? fault.fault,
        fault.target,
        Object.keys(next.state.rooms).find((id) =>
          fault.target.endsWith(`_${id}`),
        ),
      );
    }
    return events;
  }
  for (const [id, room] of Object.entries(next.state.rooms)) {
    const before = previous.state.rooms[id];
    if (!before) continue;
    if (
      room.lamp.on !== before.lamp.on ||
      room.lamp.brightness !== before.lamp.brightness
    ) {
      add(
        "device",
        room.lamp.on
          ? `Światło ustawione na ${number(room.lamp.brightness, 0)}%`
          : "Światło wyłączone",
        "Zmiana zaobserwowana w stanie lampy.",
        id,
      );
    }
    if (room.occupants.join(",") !== before.occupants.join(",")) {
      add(
        "presence",
        "Zmiana obecności",
        room.occupants.length
          ? room.occupants
              .map((person) => residentNames[person] ?? person)
              .join(", ")
          : "W pokoju nie ma domowników.",
        id,
      );
    }
    if (room.setpoint_c !== before.setpoint_c)
      add(
        "device",
        "Nowa nastawa ogrzewania",
        `${number(room.setpoint_c)} °C`,
        id,
      );
    if (room.blinds_target !== before.blinds_target)
      add(
        "device",
        "Nowa pozycja docelowa rolet",
        `${number(room.blinds_target, 0)}% odsłonięcia`,
        id,
      );
    if (room.window_open !== before.window_open)
      add(
        "device",
        room.window_open ? "Okno otwarte" : "Okno zamknięte",
        "Zmiana stanu okna.",
        id,
      );
    if (JSON.stringify(room.audio) !== JSON.stringify(before.audio))
      add(
        "device",
        "Zmiana ustawień audio",
        room.audio?.on
          ? `Scena: ${room.audio.scene} · ${number(room.audio.volume, 0)}%`
          : "Audio wyłączone.",
        id,
      );
  }
  for (const fault of next.state.faults_active) {
    if (
      !previous.state.faults_active.some(
        (item) => item.target === fault.target && item.fault === fault.fault,
      )
    ) {
      add(
        "fault",
        faultNames[fault.fault] ?? fault.fault,
        fault.target,
        Object.keys(next.state.rooms).find((id) =>
          fault.target.endsWith(`_${id}`),
        ),
      );
    }
  }
  for (const fault of previous.state.faults_active) {
    if (
      !next.state.faults_active.some(
        (item) => item.target === fault.target && item.fault === fault.fault,
      )
    ) {
      add(
        "system",
        "Awaria zakończona",
        fault.target,
        Object.keys(next.state.rooms).find((id) =>
          fault.target.endsWith(`_${id}`),
        ),
      );
    }
  }
  return events;
}
