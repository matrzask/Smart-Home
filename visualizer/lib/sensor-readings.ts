import type { Room } from "./simulator";

export type Clock = { tick: number; sim_time: string };
export type Sample = Clock & { value: number; unit: string };
export type Readings = Record<string, Sample>;

export function isClock(data: unknown): data is Clock {
  const clock = data as Partial<Clock> | null;
  return !!clock && Number.isSafeInteger(clock.tick) &&
    typeof clock.sim_time === "string" && Number.isFinite(Date.parse(clock.sim_time));
}

export function isSample(data: unknown): data is Sample {
  const sample = data as Partial<Sample>;
  return isClock(data) && Number.isFinite(sample.value) && typeof sample.unit === "string";
}

export function storeSample(readings: Readings, id: string, sample: Sample) {
  return readings[id]?.tick > sample.tick ? readings : { ...readings, [id]: sample };
}

export const roomSensors = {
  temp: "Temperatura", motion: "Ruch (PIR)", lux: "Natężenie światła",
  door: "Drzwi", window: "Okno", light_level: "Jasność lampy",
  blinds: "Pozycja rolet", setpoint: "Nastawa termostatu", audio_volume: "Głośność",
};
export type RoomSensor = keyof typeof roomSensors;

export function available(room: Room | undefined, kind: RoomSensor) {
  if (!room) return true;
  switch (kind) {
    case "window": return room.window_open != null;
    case "blinds": return room.blinds_pos != null;
    case "setpoint": return room.setpoint_c != null;
    case "audio_volume": return room.audio != null;
    default: return true;
  }
}

export function readingAge(clock: Clock | null, sample: Sample) {
  return clock ? Math.max(0, clock.tick - sample.tick) : null;
}

export function outdated(kind: RoomSensor, clock: Clock | null, sample: Sample) {
  return (readingAge(clock, sample) ?? 0) > (kind === "door" || kind === "window" ? 12 : 3);
}
