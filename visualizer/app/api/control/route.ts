import { isSameOrigin, publishMqtt } from "@/lib/mqtt-publish";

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
  const { cmd, factor } = data;
  if (cmd !== "pause" && cmd !== "resume" && cmd !== "speed") {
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
  try {
    await publishMqtt(
      "or/sim/control",
      cmd === "speed" ? { cmd, factor } : { cmd },
    );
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
