"use client";

import { useState } from "react";
import { AgentConversations } from "./components/agent-conversations";
import { AgentDecisions } from "./components/agent-decisions";
import { AgentsStrip } from "./components/agents-strip";
import { SensorRoomDetails, SensorRoomTile } from "./components/sensor-display";
import { Icon, type IconName } from "./components/ui-icon";
import { useSimulator } from "@/lib/use-simulator";
import { useMqttAction } from "@/lib/use-mqtt-action";
import { hardNoise, normalNoise } from "@/lib/noise";
import {
  faultNames,
  faultTypes,
  roomFaultTargets,
  type FaultType,
  number,
  residentNames,
  roomName,
  roomNames,
  time,
  type Room,
} from "@/lib/simulator";

const roomIcons: Record<string, IconName> = {
  salon: "sofa",
  kuchnia: "kitchen",
  sypialnia: "bed",
  pokoj_dziecka: "star",
  lazienka: "bath",
  korytarz: "door",
};
const activities: Record<string, string> = {
  sleep: "Śpi",
  morning: "Poranek",
  evening: "Odpoczywa",
  home: "W domu",
  movie: "Ogląda film",
  away: "Poza domem",
};

function DeviceValue({
  icon,
  label,
  value,
}: {
  icon: IconName;
  label: string;
  value: string;
}) {
  return (
    <div className="device-value">
      <Icon name={icon} />
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function RoomTile({
  id,
  room,
  selected,
  layer,
  faulty,
  onSelect,
}: {
  id: string;
  room: Room | undefined;
  selected: boolean;
  layer: string;
  faulty: boolean;
  onSelect: () => void;
}) {
  const lit = !!room?.lamp.on;
  const heat = room ? Math.min(1, Math.max(0, (room.temp_c - 16) / 12)) : 0;
  return (
    <button
      className={`room-tile ${lit ? "is-lit" : ""} ${selected ? "is-selected" : ""} ${layer === "temperature" ? "heat-layer" : ""}`}
      style={
        layer === "temperature" && room
          ? { backgroundColor: `hsl(${45 - heat * 35} 70% ${97 - heat * 9}%)` }
          : undefined
      }
      onClick={onSelect}
      aria-pressed={selected}
      aria-label={`${roomName(id)}${room ? `, ${number(room.temp_c)} stopni, osoby: ${room.occupants.length}` : ", brak danych"}. Pokaż szczegóły.`}
    >
      <div className="room-heading">
        <span className="room-symbol">
          <Icon name={roomIcons[id] ?? "home"} size={22} />
        </span>
        <span className="occupancy">
          <Icon name="people" size={14} />
          {room ? room.occupants.length : "—"}
        </span>
      </div>
      <h3>
        {roomName(id)}
        {faulty && (
          <span className="room-fault" title="Aktywna awaria">
            <Icon name="alert" size={14} />
          </span>
        )}
      </h3>
      <div className="room-temperature">
        {number(room?.temp_c)}
        <span>°C</span>
      </div>
      <div className="room-devices">
        <span className={lit ? "lit-value" : ""}>
          <Icon name="bulb" size={15} />
          {room ? `${number(lit ? room.lamp.brightness : 0, 0)}%` : "—"}
        </span>
        <span>
          <Icon name="blinds" size={15} />
          {room?.blinds_pos != null ? `${number(room.blinds_pos, 0)}%` : "—"}
        </span>
        {room?.audio?.on && <Icon name="volume" size={15} />}
      </div>
      <div className="room-bottom">
        <span className={`tiny-dot ${lit ? "amber" : ""}`} />
        {!room
          ? "Oczekiwanie na dane"
          : lit
            ? "Światło włączone"
            : "Światło wyłączone"}
        <Icon name="chevron" size={14} />
      </div>
    </button>
  );
}

export default function Home() {
  const {
    broker, message, receivedAt, stale, warning, events, readings, clock, decisions,
    conversations, agentStatuses,
  } = useSimulator();
  const [journalView, setJournalView] = useState<"events" | "decisions" | "conversations">("events");
  const [sensorMode, setSensorMode] = useState(false);
  const [selected, setSelected] = useState("salon");
  const [layer, setLayer] = useState("light");
  const [filter, setFilter] = useState("all");
  const [commandRoom, setCommandRoom] = useState("salon");
  const [command, setCommand] = useState("");
  const [speed, setSpeed] = useState("1");
  const [faultRoom, setFaultRoom] = useState("salon");
  const [faultType, setFaultType] = useState<FaultType>("sensor_freeze");
  const [faultTarget, setFaultTarget] = useState("");
  const [faultMinutes, setFaultMinutes] = useState("20");
  const { send, pending: actionPending, feedback } = useMqttAction();
  const { send: sendFault, pending: faultPending, feedback: faultFeedback } = useMqttAction();
  const pending = actionPending || faultPending;
  const controlsDisabled = !broker.connected || pending;

  async function changeSpeed(value: string) {
    if (
      await send(
        "control",
        { cmd: "speed", factor: Number(value) },
        `Tempo ${value}×: polecenie przekazane do brokera.`,
      )
    ) {
      setSpeed(value);
    }
  }

  async function submitCommand() {
    if (!message || !command.trim()) return;
    if (
      await send(
        "command",
        { room: commandRoom, text: command, tick: message.tick },
        "Polecenie przekazane do brokera. Wykonanie zależy od działających agentów.",
      )
    ) {
      setCommand("");
    }
  }
  const world = message?.state;
  const roomIds = world ? Object.keys(world.rooms) : Object.keys(roomNames);
  const faultRoomId = roomIds.includes(faultRoom) ? faultRoom : roomIds[0];
  const faultRoomState = world?.rooms[faultRoomId];
  const faultTargets = faultRoomState ? roomFaultTargets(faultRoomId, faultRoomState, faultType) : [];
  const target = faultTargets.some(({ id }) => id === faultTarget) ? faultTarget : "";
  const durationTicks = Number(faultMinutes);
  const canSendFault = !controlsDisabled && !!target &&
    Number.isSafeInteger(durationTicks) && durationTicks > 0;

  const selectedId = roomIds.includes(selected) ? selected : roomIds[0];
  const room = world?.rooms[selectedId];
  const people = world ? Object.values(world.residents) : [];
  const atHome = people.filter(
    (person) => person.location !== "outside",
  ).length;
  const lights = world
    ? Object.values(world.rooms).filter((item) => item.lamp.on).length
    : 0;
  const faults = world?.faults_active ?? [];
  const visibleEvents = events.filter(
    (event) => filter === "all" || event.room === filter,
  );
  const date = message
    ? new Date(message.sim_time).toLocaleDateString("pl-PL", {
        weekday: "long",
        day: "numeric",
        month: "long",
        year: "numeric",
      })
    : "Czas symulacji";
  const weather = world?.weather;
  const weatherText = !weather
    ? "Oczekiwanie na pogodę"
    : weather.rain
      ? "Deszcz"
      : weather.cloud > 0.75
        ? "Pochmurno"
        : weather.cloud > 0.25
          ? "Częściowe zachmurzenie"
          : "Bezchmurnie";

  return (
    <div className="dashboard">
      <main id="main" className="main-shell">
        <h1 className="sr-only">Smart Home — podgląd domu</h1>
        <section className="simulation-bar" aria-label="Sterowanie symulacją">
          <div className="simulation-source">
            <span className="source-icon">
              <Icon name="home" />
            </span>
            <div>
              <span className="field-caption">Źródło danych</span>
              <strong>
                Symulator domu <span className="small-badge">MQTT</span>
              </strong>
            </div>
          </div>
          <div className="simulation-controls">
            <button
              disabled={controlsDisabled}
              onClick={() =>
                void send(
                  "control",
                  { cmd: "pause" },
                  "Pauza: polecenie przekazane do brokera.",
                )
              }
              className="control-button"
            >
              <Icon name="pause" size={15} />
              Pauza
            </button>
            <button
              disabled={controlsDisabled}
              onClick={() =>
                void send(
                  "control",
                  { cmd: "resume" },
                  "Wznowienie: polecenie przekazane do brokera.",
                )
              }
              className="control-button"
            >
              <Icon name="play" size={15} />
              Wznów
            </button>
            <label className="speed-label">
              Tempo
              <select
                disabled={controlsDisabled}
                title="Wybrane tempo; zmiana wysyła ustawienie do symulatora"
                aria-label="Tempo symulacji"
                value={speed}
                onChange={(event) => void changeSpeed(event.target.value)}
              >
                {[0.1, 0.5, 1, 2, 4, 10, 20].map((factor) => (
                  <option key={factor} value={factor}>
                    {number(factor, factor < 1 ? 1 : 0)}×
                  </option>
                ))}
              </select>
            </label>
          </div>
          <div
            className={`connection-badge ${broker.connected ? "connected" : ""}`}
            role="status"
            title={broker.message}
          >
            <span className="tiny-dot" />
            MQTT {broker.connected ? "połączony" : "niepołączony"}
          </div>
          <div className="simulation-clock">
            <Icon name="clock" />
            <strong>{message ? time(message.sim_time) : "—:—"}</strong>
            <div>
              <span>{date}</span>
              <small>
                {message
                  ? `Krok ${message.tick} · 1 krok = 1 minuta`
                  : "Oczekiwanie na pierwszy stan"}
              </small>
            </div>
          </div>
        </section>

        {feedback && (
          <p
            className={`controls-feedback ${feedback.error ? "is-error" : ""}`}
            role={feedback.error ? "alert" : "status"}
          >
            <Icon name={feedback.error ? "alert" : "check"} size={15} />
            {feedback.message}
          </p>
        )}

        {warning && (
          <p className="notice warning-notice" role="alert">
            <Icon name="alert" size={18} />
            {warning}
          </p>
        )}
        {(stale || (message && !broker.connected)) && (
          <p className="notice" role="status">
            <Icon name="clock" size={17} />
            Pokazujemy ostatnio odebrany stan z{" "}
            {receivedAt?.toLocaleTimeString("pl-PL")}. Symulator może być
            zatrzymany, wstrzymany lub odłączony.
          </p>
        )}

        <section className="stats-grid" aria-label="Podsumowanie domu">
          <article className="stat-card">
            <span className="stat-icon blue">
              <Icon
                name={weather && weather.cloud < 0.25 ? "sun" : "cloud"}
                size={24}
              />
            </span>
            <div>
              <p>Na zewnątrz</p>
              <strong>
                {number(weather?.t_out_c)}
                <small> °C</small>
              </strong>
              <span>{weatherText}</span>
            </div>
          </article>
          <article className="stat-card">
            <span className="stat-icon purple">
              <Icon name="people" size={23} />
            </span>
            <div>
              <p>Domownicy</p>
              <strong>
                {world ? atHome : "—"}
                <small> / {world ? people.length : "—"} w domu</small>
              </strong>
              <span>
                {!world
                  ? "Oczekiwanie na obecność"
                  : atHome === people.length
                    ? "Wszyscy są na miejscu"
                    : atHome === 0
                      ? "Dom odpoczywa"
                      : "Część domowników poza domem"}
              </span>
            </div>
          </article>
          <article className="stat-card">
            <span className="stat-icon amber">
              <Icon name="bolt" size={23} />
            </span>
            <div>
              <p>Zużycie energii</p>
              <strong>
                {number(world?.energy_total_kwh, 2)}
                <small> kWh</small>
              </strong>
              <span>
                {world
                  ? `${lights} z ${roomIds.length} świateł włączonych`
                  : "Łącznie w tym przebiegu"}
              </span>
            </div>
          </article>
          <article className="stat-card">
            <span className="stat-icon green">
              <Icon name="wallet" size={23} />
            </span>
            <div>
              <p>Koszt energii</p>
              <strong>
                {number(world?.cost_total_pln, 2)}
                <small> zł</small>
              </strong>
              <span>
                {world
                  ? `G12 · ${number(world.price_pln_kwh, 2)} zł/kWh`
                  : "Taryfa G12"}
              </span>
            </div>
          </article>
        </section>

        <AgentsStrip statuses={agentStatuses} connected={broker.connected} />

        <div className="workspace-grid">
          <section className="panel house-panel" aria-labelledby="house-title">
            <div className="panel-header">
              <h2 id="house-title">
                <Icon name="grid" size={18} />
                Plan mieszkania{" "}
                <span className="count-badge">{roomIds.length}</span>
              </h2>
              <div className="map-controls">
                <div className="segmented" role="group" aria-label="Warstwa planu">
                  <button
                    onClick={() => setLayer("light")}
                    aria-pressed={layer === "light"}
                  >
                    <Icon name="bulb" size={15} />
                    Światło
                  </button>
                  <button
                    onClick={() => setLayer("temperature")}
                    aria-pressed={layer === "temperature"}
                  >
                    <Icon name="temperature" size={15} />
                    Temperatura
                  </button>
                </div>
                <div className="segmented" role="group" aria-label="Źródło danych mapy">
                  <button onClick={() => setSensorMode(false)} aria-pressed={!sensorMode}>Stan symulacji</button>
                  <button onClick={() => setSensorMode(true)} aria-pressed={sensorMode}>Odczyty MQTT</button>
                </div>
              </div>
            </div>
            <div className="floor-plan">
              {roomIds.map((id) => sensorMode ? (
                <SensorRoomTile key={id} id={id} room={world?.rooms[id]} readings={readings}
                  clock={clock} layer={layer} selected={selectedId === id}
                  icon={roomIcons[id] ?? "home"}
                  faulty={faults.some((fault) => fault.target.endsWith(`_${id}`))}
                  onSelect={() => setSelected(id)} />
              ) : (
                <RoomTile
                  key={id}
                  id={id}
                  room={world?.rooms[id]}
                  selected={selectedId === id}
                  layer={layer}
                  faulty={faults.some((fault) =>
                    fault.target.endsWith(`_${id}`),
                  )}
                  onSelect={() => setSelected(id)}
                />
              ))}
            </div>
            <div className="plan-legend">
              {layer === "light" ? (
                <>
                  <span>
                    <i className="legend-square lit" />
                    {sensorMode ? "Odczyt jasności lampy > 0%" : "Światło włączone"}
                  </span>
                  <span>
                    <i className="legend-square" />
                    Światło wyłączone
                  </span>
                </>
              ) : (
                <>
                  <span>16°C</span>
                  <span className="temperature-scale" />
                  <span>28°C</span>
                </>
              )}
              <span className="legend-tip">
                Wybierz pokój, aby zobaczyć szczegóły
              </span>
            </div>
            {sensorMode ? <SensorRoomDetails id={selectedId} room={room} readings={readings} clock={clock} /> : (
            <div className="room-detail">
              <div className="detail-title">
                <span>
                  <Icon name={roomIcons[selectedId] ?? "home"} size={19} />
                  <strong>{roomName(selectedId)}</strong>
                  <small>Szczegóły pomieszczenia</small>
                </span>
                <span className="detail-occupants">
                  {room?.occupants.length
                    ? room.occupants
                        .map((id) => residentNames[id] ?? id)
                        .join(", ")
                    : room
                      ? "Brak domowników"
                      : "Brak danych"}
                </span>
              </div>
              <div className="device-grid">
                <DeviceValue
                  icon="temperature"
                  label="Nastawa"
                  value={
                    room?.setpoint_c != null
                      ? `${number(room.setpoint_c)} °C`
                      : "—"
                  }
                />
                <DeviceValue
                  icon="bulb"
                  label="Natężenie"
                  value={room ? `${number(room.lux, 0)} lx` : "—"}
                />
                <DeviceValue
                  icon="blinds"
                  label="Rolety"
                  value={
                    !room
                      ? "—"
                      : room.blinds_pos != null
                        ? `${number(room.blinds_pos, 0)}% otwarte`
                        : "Brak urządzenia"
                  }
                />
                <DeviceValue
                  icon="volume"
                  label="Audio"
                  value={
                    !room
                      ? "—"
                      : !room.audio
                        ? "Brak urządzenia"
                        : room.audio.on
                          ? `${room.audio.scene} · ${number(room.audio.volume, 0)}%`
                          : "Wyłączone"
                  }
                />
                <DeviceValue
                  icon="door"
                  label="Drzwi"
                  value={
                    room ? (room.door_open ? "Otwarte" : "Zamknięte") : "—"
                  }
                />
                <DeviceValue
                  icon="temperature"
                  label="Grzejnik"
                  value={
                    !room
                      ? "—"
                      : room.setpoint_c === null
                        ? "Brak urządzenia"
                        : `${number(room.heater_u * 100, 0)}% mocy`
                  }
                />
              </div>
              {room && (
                <div className="detail-foot">
                  <span>
                    Okno:{" "}
                    {room.window_open === null
                      ? "brak okna"
                      : room.window_open
                        ? "otwarte"
                        : "zamknięte"}
                  </span>
                  <span>Ruch: {room.motion_true ? "tak" : "nie"}</span>
                  <span>Rolety: 100% = odsłonięte</span>
                </div>
              )}
            </div>
            )}
          </section>

          <section
            id="events"
            className="panel journal-panel"
            aria-labelledby="events-title"
          >
            <div className="panel-header">
              <h2 id="events-title">
                <Icon name="list" size={19} />
                Dziennik zdarzeń
              </h2>
              <div className="segmented" role="group" aria-label="Widok dziennika">
                <button type="button" aria-pressed={journalView === "events"} onClick={() => setJournalView("events")}>Zdarzenia</button>
                <button type="button" aria-pressed={journalView === "decisions"} onClick={() => setJournalView("decisions")}>Decyzje agentów</button>
                <button type="button" aria-pressed={journalView === "conversations"} onClick={() => setJournalView("conversations")}>Rozmowy agentów</button>
              </div>
            </div>
            <div className="journal-controls">
              <p>
                {journalView === "events"
                  ? "Zmiany zaobserwowane od otwarcia podglądu."
                  : journalView === "decisions"
                    ? "Akcje agentów odebrane na żywo z MQTT."
                    : "Wiadomości między agentami, zgrupowane po rozmowie."}
              </p>
              <label className="sr-only" htmlFor="event-room">
                Filtruj wpisy według pokoju
              </label>
              <select
                id="event-room"
                value={filter}
                onChange={(event) => setFilter(event.target.value)}
              >
                <option value="all">Wszystkie pokoje</option>
                {roomIds.map((id) => (
                  <option key={id} value={id}>
                    {roomName(id)}
                  </option>
                ))}
              </select>
            </div>
            <div hidden={journalView !== "events"}>
            <div className="event-list" aria-label="Ostatnie zmiany stanu">
              {visibleEvents.length ? (
                visibleEvents.map((event) => (
                  <article key={event.id} className="event-row">
                    <span className={`event-icon ${event.kind}`}>
                      <Icon
                        name={
                          event.kind === "fault"
                            ? "alert"
                            : event.kind === "presence"
                              ? "people"
                              : event.kind === "device"
                                ? "bolt"
                                : "check"
                        }
                        size={16}
                      />
                    </span>
                    <div className="event-copy">
                      <div className="event-meta">
                        <span>
                          {event.kind === "fault"
                            ? "Awaria"
                            : event.kind === "presence"
                              ? "Domownicy"
                              : event.kind === "device"
                                ? "Urządzenie"
                                : "Symulator"}
                        </span>
                        <time dateTime={event.simTime}>
                          {time(event.simTime)} · {event.tick}
                        </time>
                      </div>
                      <h3>{event.title}</h3>
                      <p>{event.detail}</p>
                      {event.room && (
                        <span className="room-tag">{roomName(event.room)}</span>
                      )}
                    </div>
                  </article>
                ))
              ) : (
                <div className="empty-journal">
                  <span>
                    <Icon name="list" size={27} />
                  </span>
                  <h3>
                    {message
                      ? "Jeszcze bez zmian"
                      : "Czekamy na pierwszy sygnał"}
                  </h3>
                  <p>
                    {message
                      ? "Nowe zdarzenia w wybranym pokoju pojawią się tutaj."
                      : "Gdy symulator prześle stan domu, zobaczysz tutaj zaobserwowane zdarzenia."}
                  </p>
                </div>
              )}
            </div>
            <div className="journal-footer">
              <span>{visibleEvents.length} zdarzeń · maks. 60</span>
              <span>Najnowsze na górze</span>
            </div>
            </div>
            {journalView === "decisions" && <AgentDecisions decisions={decisions} room={filter} />}
            {journalView === "conversations" && <AgentConversations conversations={conversations} room={filter} />}
          </section>
        </div>

        <section className="residents-strip" aria-label="Obecność domowników">
          <span className="residents-label">
            <Icon name="people" size={17} />
            Domownicy
          </span>
          {world ? (
            Object.entries(world.residents).map(([id, person], index) => (
              <div className="resident" key={id}>
                <span className={`avatar avatar-${index % 3}`}>
                  {(residentNames[id] ?? id).slice(0, 1)}
                  {id.endsWith("1") ? "₁" : id.endsWith("2") ? "₂" : ""}
                </span>
                <div>
                  <strong>{residentNames[id] ?? id}</strong>
                  <span>
                    {person.location === "outside"
                      ? "Poza domem"
                      : `${roomName(person.location)} · ${activities[person.activity] ?? person.activity ?? "—"}`}
                  </span>
                </div>
              </div>
            ))
          ) : (
            <p>Obecność pojawi się po odebraniu danych.</p>
          )}
          <span
            className={`fault-summary ${faults.length ? "has-faults" : ""}`}
          >
            <Icon name={faults.length ? "alert" : "check"} size={16} />
            {!world
              ? "Brak danych o awariach"
              : faults.length
                ? `Aktywne awarie: ${faults.length}`
                : "Brak aktywnych awarii"}
          </span>
        </section>

        {faults.length > 0 && (
          <section className="fault-list" aria-label="Aktywne awarie">
            {faults.map((fault) => (
              <div key={`${fault.target}-${fault.fault}`}>
                <Icon name="alert" size={17} />
                <strong>{faultNames[fault.fault] ?? fault.fault}</strong>
                <span>{fault.target}</span>
                <span>do kroku {fault.until_tick}</span>
              </div>
            ))}
          </section>
        )}

        <section
          className="panel command-panel"
          aria-label="Polecenie dla agentów"
        >
          <form
            onSubmit={(event) => {
              event.preventDefault();
              void submitCommand();
            }}
            className="command-form"
          >
            <label>
              Pokój
              <select
                value={commandRoom}
                disabled={pending}
                onChange={(event) => setCommandRoom(event.target.value)}
              >
                {roomIds.map((id) => (
                  <option key={id} value={id}>
                    {roomName(id)}
                  </option>
                ))}
              </select>
            </label>
            <label className="command-input">
              Polecenie
              <input
                value={command}
                disabled={pending}
                maxLength={2000}
                onChange={(event) => setCommand(event.target.value)}
                placeholder="Na przykład: przygotuj salon na wieczór filmowy…"
              />
            </label>
            <button
              className="send-button"
              disabled={controlsDisabled || !message || !command.trim()}
              title={!message ? "Oczekiwanie na stan symulatora" : undefined}
            >
              Wyślij polecenie
              <Icon name="arrow" size={17} />
            </button>
          </form>
        </section>

        <section className="panel command-panel fault-panel" aria-labelledby="fault-heading">
          <h2 id="fault-heading">Symuluj awarię</h2>
          <form
            className="command-form fault-form"
            onSubmit={(event) => {
              event.preventDefault();
              if (!canSendFault) return;
              void sendFault(
                "control",
                { cmd: "fault", fault: faultType, target, duration_ticks: durationTicks },
                "Polecenie awarii przekazane do brokera. Sprawdź sekcję aktywnych awarii.",
              );
            }}
          >
            <label>
              Pokój
              <select value={faultRoomId} disabled={pending} onChange={(event) => {
                setFaultRoom(event.target.value);
                setFaultTarget("");
              }}>
                {roomIds.map((id) => <option key={id} value={id}>{roomName(id)}</option>)}
              </select>
            </label>
            <label>
              Typ awarii
              <select value={faultType} disabled={pending} onChange={(event) => {
                const type = faultTypes.find((item) => item === event.target.value);
                if (!type) return;
                setFaultType(type);
                setFaultTarget("");
              }}>
                {faultTypes.map((type) => <option key={type} value={type}>{faultNames[type]}</option>)}
              </select>
            </label>
            <label>
              Urządzenie
              <select value={target} disabled={pending || !faultTargets.length} required
                onChange={(event) => setFaultTarget(event.target.value)}>
                <option value="" disabled>{faultRoomState ? "Wybierz urządzenie" : "Oczekiwanie na dane"}</option>
                {faultTargets.map(({ id, label }) => <option key={id} value={id}>{label}</option>)}
              </select>
            </label>
            <label className="fault-duration">
              Czas [min sym.]
              <input type="number" min={1} step={1} required value={faultMinutes} disabled={pending}
                onChange={(event) => setFaultMinutes(event.target.value)} />
            </label>
            <button className="send-button" disabled={!canSendFault}>
              Włącz awarię
              <Icon name="alert" size={17} />
            </button>
          </form>
          <div className="noise-buttons" role="group" aria-label="Szum czujników">
            <span>Szum czujników w całym domu:</span>
            <button type="button" className="control-button" disabled={controlsDisabled}
              onClick={() => void sendFault("control", { cmd: "noise", params: hardNoise },
                "Trudne warunki: polecenie przekazane do brokera. Działają od następnego kroku.")}>
              <Icon name="alert" size={15} />
              Trudne warunki
            </button>
            <button type="button" className="control-button" disabled={controlsDisabled}
              onClick={() => void sendFault("control", { cmd: "noise", params: normalNoise },
                "Normalne warunki: polecenie przekazane do brokera. Działają od następnego kroku.")}>
              <Icon name="check" size={15} />
              Normalne warunki
            </button>
          </div>
          {faultFeedback && (
            <p className={`controls-feedback ${faultFeedback.error ? "is-error" : ""}`}
              role={faultFeedback.error ? "alert" : "status"}>
              <Icon name={faultFeedback.error ? "alert" : "check"} size={15} />
              {faultFeedback.message}
            </p>
          )}
        </section>

        <details className="raw-data">
          <summary>
            <Icon name="code" size={16} />
            Surowe dane symulatora<span>JSON</span>
          </summary>
          <pre>
            {message
              ? JSON.stringify(message, null, 2)
              : "Oczekiwanie na dane…"}
          </pre>
        </details>
        <footer className="page-footer">
          <span>
            <Icon name="leaf" size={15} />
            Stan symulowanego domu · dane syntetyczne
          </span>
          <span>
            Smart Home<span className="footer-divider">/</span>Obliczenia
            Rozpowszechnione
          </span>
        </footer>
      </main>
    </div>
  );
}
