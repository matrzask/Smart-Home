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

Pause and resume send commands through `POST /api/control` to `or/sim/control`.
The speed selector accepts 0.1–20× and initially selects 1× without sending a
command; changing the selection sends the new speed. The simulator does not report
its current speed or paused state. Separate
pause and resume buttons allow recovery after reloading a paused simulation.
Reset is omitted because the simulator has no MQTT reset command.

The command form sends `POST /api/command` to `or/user/command`, with the displayed
tick and `source: "live"`. The server validates rooms, nonempty text (up to 2000
characters), and tick values. Agent processes must be running to execute commands.

Both endpoints wait for the broker's QoS 1 acknowledgment and return errors for
invalid requests or unavailable brokers. Success means broker delivery, not
simulator execution. Messages are not retained, and failed requests are not
automatically retried. Room selection and display layers remain local. The feed
does not identify the active MAS variant.
