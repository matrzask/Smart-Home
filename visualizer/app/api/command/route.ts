import { isSameOrigin, publishMqtt } from "@/lib/mqtt-publish";
import { roomNames } from "@/lib/simulator";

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

  if (
    !data ||
    typeof data !== "object" ||
    Array.isArray(data) ||
    typeof data.room !== "string" ||
    !Object.hasOwn(roomNames, data.room) ||
    typeof data.text !== "string" ||
    !data.text.trim() ||
    data.text.length > 2000 ||
    !Number.isInteger(data.tick) ||
    data.tick < 0
  ) {
    return Response.json(
      {
        error:
          "Wybierz pokój i wpisz polecenie (maks. 2000 znaków). Wymagany jest aktualny krok symulacji.",
      },
      { status: 400 },
    );
  }
  try {
    await publishMqtt("or/user/command", {
      room: data.room,
      text: data.text.trim(),
      tick: data.tick,
      source: "live",
    });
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
