import { Icon, type IconName } from "./ui-icon";
import { number, roomName, type Room } from "@/lib/simulator";
import { available, outdated, readingAge, roomSensors, type Clock, type Readings, type RoomSensor, type Sample } from "@/lib/sensor-readings";

type RoomReadings = { id: string; room?: Room; readings: Readings; clock: Clock | null };
const mapSensors: RoomSensor[] = ["temp", "motion", "lux", "light_level", "blinds", "audio_volume"];

export function SensorRoomTile({ id, room, readings, clock, layer, selected, icon, faulty, onSelect }: RoomReadings & {
  layer: string; selected: boolean; icon: IconName; faulty: boolean; onSelect: () => void;
}) {
  const sample = (kind: RoomSensor) => readings[`${kind}_${id}`];
  const temp = sample("temp")?.value;
  const lamp = sample("light_level")?.value;
  const motion = sample("motion");
  const motionOld = motion && outdated("motion", clock, motion);
  const detected = motion?.value === 1 && !motionOld;
  const motionLabel = motionOld ? "Nieaktualny odczyt ruchu" : sensorValue("motion", motion);
  const heat = temp === undefined ? 0 : Math.min(1, Math.max(0, (temp - 16) / 12));
  const old = mapSensors.flatMap((kind): [RoomSensor, Sample][] => {
    const value = sample(kind);
    return value && available(room, kind) && outdated(kind, clock, value) ? [[kind, value]] : [];
  });

  return (
    <div className="sensor-tile-wrap">
      <button className={`room-tile ${selected ? "is-selected" : ""} ${layer === "light" && lamp !== undefined && lamp > 0 ? "is-lit" : ""}`}
        style={layer === "temperature" && temp !== undefined ? { backgroundColor: `hsl(${45 - heat * 35} 70% ${97 - heat * 9}%)` } : undefined}
        onClick={onSelect} aria-pressed={selected}>
        <div className="room-heading">
          <span className="room-symbol"><Icon name={icon} size={22} /></span>
          <span className={`occupancy pir-reading ${detected ? "pir-active" : ""}`} title={motionLabel}>
            <Icon name="motion" size={16} />
            <span className="sr-only">{motionLabel}</span>
            <span aria-hidden="true">{motionOld || !motion ? "—" : detected ? "!" : ""}</span>
          </span>
        </div>
        <h3>{roomName(id)} {faulty && <span className="room-fault" title="Aktywna awaria" aria-label="Aktywna awaria"><Icon name="alert" size={14} /></span>}</h3>
        <div className="room-temperature">{number(temp)}<span>°C</span></div>
        <div className="room-devices sensor-tile-values">
          <span><Icon name="bulb" size={15} />{lamp === undefined ? "—" : sensorValue("light_level", sample("light_level"))}</span>
          {available(room, "blinds") && <span><Icon name="blinds" size={15} />{sample("blinds") ? sensorValue("blinds", sample("blinds")) : "—"}</span>}
          {available(room, "audio_volume") && <span><Icon name="volume" size={15} />{sample("audio_volume") ? sensorValue("audio_volume", sample("audio_volume")) : "—"}</span>}
        </div>
        <div className="room-bottom"><span>{sample("lux") ? sensorValue("lux", sample("lux")) : "— lx"}</span><Icon name="chevron" size={14} /></div>
      </button>
      <ReadingTimes samples={old} clock={clock} />
    </div>
  );
}

export function SensorRoomDetails({ id, room, readings, clock }: RoomReadings) {
  return (
    <div className="room-detail">
      <div className="detail-title"><span><Icon name="home" size={19} /><strong>{roomName(id)}</strong><small>Odczyty czujników</small></span></div>
      <div className="device-grid">
        {(Object.keys(roomSensors) as RoomSensor[]).map((kind) => {
          const sample = readings[`${kind}_${id}`];
          const installed = available(room, kind);
          return (
            <div className="device-value sensor-detail" key={kind}>
              <span>{roomSensors[kind]}</span>
              <strong>{installed ? sensorValue(kind, sample) : "Brak urządzenia"}</strong>
              {installed && sample && outdated(kind, clock, sample) && <ReadingTimes samples={[[kind, sample]]} clock={clock} />}
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function sensorValue(kind: RoomSensor, sample?: Sample) {
  if (!sample) return "Brak odczytu";
  if (kind === "motion") return sample.value === 1 ? "Wykryto ruch" : "Nie wykryto ruchu";
  if (kind === "door" || kind === "window") return sample.value === 1 ? "Otwarte" : "Zamknięte";
  const unit = kind === "temp" || kind === "setpoint" ? "°C" : kind === "lux" ? "lx" : "%";
  return `${number(sample.value, unit === "°C" ? 1 : 0)} ${unit}`;
}

export function ReadingTimes({ samples, clock }: {
  samples: [RoomSensor, Sample][];
  clock: Clock | null;
}) {
  if (!samples.length) return null;
  return (
    <details className="reading-times">
      <summary aria-label="Nieaktualne odczyty — pokaż czasy pomiarów">
        <Icon name="clock" size={14} />
      </summary>
      <ul>
        {samples.map(([kind, sample]) => (
          <li key={kind}>
            {roomSensors[kind]}: <time dateTime={sample.sim_time}>{sample.sim_time.replace("T", " ")}</time>
            {clock && ` · wiek: ${readingAge(clock, sample)} kroków`}
          </li>
        ))}
      </ul>
    </details>
  );
}
