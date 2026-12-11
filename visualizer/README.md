# Smart Home visualizer

Minimal live viewer built with Next.js. The server connects to MQTT and subscribes
to `or/viewer/state`; the browser receives updates through Server-Sent Events at
`/api/state` and displays the full message as formatted JSON.

## Run

From this directory:

```sh
npm install
npm run dev
```

Open http://localhost:3000. The MQTT broker defaults to `mqtt://127.0.0.1:1883`.
To change it, set `MQTT_URL` in an ignored `.env.local` file in this directory:

```dotenv
MQTT_URL=mqtt://127.0.0.1:1883
```

Restart the Next.js server after changing the environment variable. The browser
does not connect to MQTT directly, so no broker WebSocket listener is required.
Each open viewer establishes one MQTT subscription; closing it disconnects that
client. Broker and browser connections automatically retry after disconnection.

Run the simulator from the repository root in another terminal, with the broker
already running:

```sh
.venv/Scripts/python.exe simulator/sim.py --seed 1 --run-id viewer-demo
```

On Linux/macOS, use `.venv/bin/python` instead. Do not pass `--offline`, which
disables MQTT publication. The simulator's `publish_viewer_state` setting must be
`true` (the default).

The page distinguishes broker connectivity from receiving simulation state. A
connected broker may have no running simulator. State messages are not retained
by the simulator, so a newly opened page waits for the next published tick. The
latest received JSON and its receipt time remain visible when simulation stops;
the page does not infer a running or paused status from broker connectivity.

## Checks

```sh
npm run lint
npm run build
```

## Dashboard

The Polish dashboard renders live temperatures, occupants, lighting, blinds,
heating, audio, weather, energy, cost, and active faults from the received state.
Select a room to inspect its devices, or switch between light and temperature
layers. The JSON payload is still available in an expandable diagnostic section.

The event journal shows observed state changes during the current browser session
(up to 60 entries), not agent decisions or inferred reasons. Room filtering works
locally. A warning appears after 10 seconds without fresh state; this does not
claim the simulator is paused or stopped.

Pause, speed, reset, and command submission are intentionally disabled for now.
Room selection, command drafting, and suggested command text work locally and do
not publish MQTT messages. The feed does not identify the active MAS variant.
