"use client";

import { useRef, useState } from "react";

export function useMqttAction() {
  const [pending, setPending] = useState(false);
  const [feedback, setFeedback] = useState<{
    error: boolean;
    message: string;
  } | null>(null);
  const locked = useRef(false);

  async function send(
    endpoint: "control" | "command",
    payload: object,
    success: string,
  ) {
    if (locked.current) return false;
    locked.current = true;
    setPending(true);
    setFeedback(null);
    try {
      const response = await fetch(`/api/${endpoint}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
        signal: AbortSignal.timeout(8_000),
      });
      const data = await response.json();
      if (!response.ok)
        throw new Error(data.error || "Nie udało się wysłać polecenia.");
      setFeedback({ error: false, message: success });
      return true;
    } catch (error) {
      setFeedback({
        error: true,
        message:
          error instanceof Error
            ? error.message
            : "Błąd połączenia. Spróbuj ponownie.",
      });
      return false;
    } finally {
      locked.current = false;
      setPending(false);
    }
  }

  return { send, pending, feedback };
}
