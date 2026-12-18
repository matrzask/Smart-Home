import { isSameOrigin, publishMqtt } from "@/lib/mqtt-publish";
import { faultTypes } from "@/lib/simulator";

export async function POST(request: Request) {
  if (!isSameOrigin(request))
    return Response.json(
      { error: "Niedozwolone źródło żądania." },
      { status: 403 },
    );
  let data;
  try {
    data = await request.json();
  } catch {
    return Response.json({ error: "Nieprawidłowy JSON." }, { status: 400 });
  }

  if (!data || typeof data !== "object" || Array.isArray(data)) {
    return Response.json(
      { error: "Nieprawidłowe polecenie." },
      { status: 400 },
    );
  }
  const { cmd, factor, fault, target, duration_ticks } = data;
  if (cmd !== "pause" && cmd !== "resume" && cmd !== "speed" && cmd !== "fault") {
    return Response.json(
      { error: "Nieobsługiwane polecenie symulacji." },
      { status: 400 },
    );
  }
  if (
    cmd === "speed" &&
    (typeof factor !== "number" ||
      !Number.isFinite(factor) ||
      factor < 0.1 ||
      factor > 20)
  ) {
    return Response.json(
      { error: "Tempo musi mieścić się w zakresie 0,1–20×." },
      { status: 400 },
    );
  }
  if (
    cmd === "fault" &&
    (!faultTypes.some((type) => type === fault) ||
      typeof target !== "string" || !target.trim() ||
      !Number.isSafeInteger(duration_ticks) || duration_ticks < 1)
  ) {
    return Response.json(
      { error: "Podaj typ awarii, urządzenie i dodatnią, całkowitą liczbę minut symulacji." },
      { status: 400 },
    );
  }
  const payload = cmd === "fault"
    ? { cmd, fault, target, duration_ticks }
    : cmd === "speed" ? { cmd, factor } : { cmd };
  try {
    await publishMqtt("or/sim/control", payload);
    // PUBACK confirms broker delivery, not execution by the simulator.
    return Response.json({ delivered: true });
  } catch {
    return Response.json(
      {
        error:
          "Nie udało się przekazać polecenia do brokera MQTT. Spróbuj ponownie.",
      },
      { status: 502 },
    );
  }
}
