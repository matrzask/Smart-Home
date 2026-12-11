"use client";

import { useEffect, useState } from "react";

type BrokerStatus = { connected: boolean; message: string };

export default function Home() {
  const [broker, setBroker] = useState<BrokerStatus>({
    connected: false,
    message: "Łączenie z brokerem…",
  });
  const [state, setState] = useState<unknown>(null);
  const [receivedAt, setReceivedAt] = useState<string | null>(null);
  const [warning, setWarning] = useState<string | null>(null);

  useEffect(() => {
    const stream = new EventSource("/api/state");
    stream.addEventListener("broker", (event: MessageEvent<string>) => {
      setBroker(JSON.parse(event.data));
    });
    stream.addEventListener("state", (event: MessageEvent<string>) => {
      setState(JSON.parse(event.data));
      setReceivedAt(new Date().toLocaleTimeString("pl-PL"));
      setWarning(null);
    });
    stream.addEventListener("warning", (event: MessageEvent<string>) => {
      setWarning(JSON.parse(event.data).message);
    });
    stream.onerror = () => {
      setBroker({
        connected: false,
        message: "Utracono połączenie z serwerem. Ponawianie…",
      });
    };
    return () => stream.close();
  }, []);

  return (
    <main className="mx-auto w-full max-w-5xl space-y-6 p-6 sm:p-10">
      <header className="space-y-2">
        <h1 className="text-2xl font-semibold">Smart Home — stan symulatora</h1>
        <p className="text-sm" role="status">
          MQTT: {broker.connected ? "połączony" : "niepołączony"} · {broker.message}
        </p>
        <p className="text-sm">Temat: <code>or/viewer/state</code></p>
      </header>
      {warning && <p role="alert">{warning}</p>}
      {receivedAt ? (
        <section className="space-y-3" aria-label="Ostatni stan symulatora">
          <p className="text-sm">
            Ostatnio odebrany stan: {receivedAt}. Dane pozostają widoczne po
            zatrzymaniu symulatora; czas odbioru zmienia się przy nowej wiadomości.
          </p>
          <pre className="overflow-x-auto rounded-lg border border-current/20 p-4 text-xs leading-relaxed sm:text-sm">
            {JSON.stringify(state, null, 2)}
          </pre>
        </section>
      ) : (
        <p>
          Oczekiwanie na stan symulatora. Uruchom symulator z MQTT i włączonym
          publikowaniem stanu dla wizualizatora.
        </p>
      )}
    </main>
  );
}
