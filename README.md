# Flight Desk

**A local travel-disruption briefing for U.S. operations teams**

Ashish Hallur · Aleph Forward Integration Engineer assessment

## Start in one step

**Use the existing project folder** if you already have it on your machine. Open it in File Explorer and double-click **[Start.cmd](Start.cmd)**. The launcher reuses its verified downloads.

**Set up from the ZIP** if you want to test the reviewer experience.

1. On Windows 10 or 11 x64, use File Explorer’s **Extract All** to unpack the entire ZIP to a writable local folder. Keep at least 2 GB of free disk space and an internet connection available.
2. Open the extracted folder and double-click **Start.cmd**. The first run downloads about **531 MB** into `.runtime` and verifies each file. Give it a few minutes. Later launches reuse the verified cache. The launcher handles Python and the local model setup.
3. Leave the console open. The launcher opens your default browser. If it stays closed, paste the printed `http://127.0.0.1:…` address into current Chrome or Edge. Wait for **Local AI ready** in the toolbar. Windows may use a browser worker for local CPU inference.
4. When you finish testing, press **Ctrl+C** in the launcher console. If Windows asks whether to terminate the batch job, answer **Y**.

![Flight Desk showing the route form, local times control and three public data sources](docs/FlightDesk.png)

[See a live JFK → SFO result with the current typography](docs/Results.png).

## A two-minute demo

1. Choose **Try JFK → SFO**. The app uses tomorrow in New York and submits a live request. Look for a verdict, suggested next action and the **Local AI briefing** label. Scroll to **Sources & coverage** and check for six rows, one for each airport and source. Expand a terminal forecast to inspect the raw TAF and any uncovered hours. Compare its horizon with the hourly forecast.
2. Open **Local flight times**. For the same date enter 10:00 AM in New York and 1:30 PM in San Francisco, then click **Assess trip**. Check for the 09:00–11:00 and 12:30–14:30 local screening windows. **Next day arrival** moves the destination date ahead one day.
3. To demonstrate an active program, look at [FAA NAS status](https://nasstatus.faa.gov/) for a current ground stop or ground delay. Use that airport as the **destination**, select today at the origin, and set arrival about 15 minutes ahead in destination local time. Leave departure time blank. Choose next day if local dates differ accordingly. Check the direction, scope and timestamp. Programs change and can expire between requests.
4. Change the origin to **OCA** for an example of limited coverage. Ocean Reef has no four-letter terminal forecast identifier in this catalog. Its other checks can still run. Alternatively, try a trip five days out to see the difference between hourly and terminal horizons.
5. Select **Copy briefing** and paste into Notepad. Check the route, local windows, assessment time, guidance and source links.
6. To check validation, select **New trip**, enter `NYC` as the origin and `SFO` as the destination, and click **Assess trip**. The origin field should ask for a specific airport. Replace it with `JFK`, select a date and try again.

A live LAX → MIA run at 20:02 UTC on December 17, 2026 surfaced a Miami ground stop, thunderstorms and conditional low visibility. The app excluded a restriction for non-scheduled transient general aviation at LAX and a Miami departure delay. Live conditions change. The saved payloads are used only by tests. [View the captured result from before the typography update](docs/Example.png).

## Reading the decision

NWS hourly forecasts support planning several days ahead. AWC terminal forecasts add airport-specific ceiling, visibility and wind detail close to departure, typically over a 24–30 hour validity period. FAA reports airport programs in its latest snapshot. [NWS hourly forecasts](https://www.weather.gov/documentation/services-web-api) · [Terminal forecast details](https://www.weather.gov/box/product_descriptions)

| Verdict | Interpretation |
|---|---|
| Disruption reported | A time- and direction-relevant airport program was reported. Confirm individual flight status with the carrier. |
| Potential disruption | A forecast threshold or notice with uncertain applicability warrants attention. |
| No material signal in covered windows | At least one weather product fully covered each active endpoint and no applicable risk was found. Check any other gaps. |
| Insufficient coverage | At least one active endpoint lacks a complete weather product and there is no stronger finding, or both endpoint times have passed. |

**Scope** — Enter airport codes for a domestic trip and a departure date from today through six days ahead. Local times are optional. The tool screens endpoint conditions. It cannot verify a particular flight, predict a personal delay, evaluate connections or en-route conditions, or change a booking. No individual flight schedules or passenger details are needed.

## If something goes wrong

| Symptom | What to do |
|---|---|
| Setup fails or a checksum differs | Check space, network and the host printed by setup. Relaunch to retry. Incomplete files are replaced. Never skip verification. |
| Windows blocks a script | Extract fully into a local folder. Use an environment where your administrator permits reviewed scripts. Keep system protections enabled. |
| Native inference unavailable | The browser loads a packaged WebAssembly build of llama.cpp and the same verified local model. Use a current browser and leave the tab open. |
| AI briefing unavailable | The UI shows matched evidence and rule-based guidance. Close extra tabs, check memory, refresh and retry. |
| AWC shows Outside forecast window | The latest terminal forecast starts after your selected window or ends before it. Read the local validity times beside the label and recheck nearer departure. A date-only search checks the whole remaining local day. Entering a flight time checks a narrower window. |
| FAA shows Covered | The airport snapshot was read successfully. Expand the row to see its update time and whether it lists a matching airport entry. The badge describes the snapshot. |
| Partial, stale or unavailable data | Inspect the source row and date. Check internet access or reassess nearer departure. A missing report is never a clearance. |
| Damaged installation | Stop Flight Desk and extract a fresh copy to another folder. This avoids changes to your existing files. |

## Review and reproduce

- [Technical guide](docs/TECHNICAL.md) explains the workflow, time model, feed contracts, AI guardrails, trade-offs and production work.
- [Test and release guide](docs/TESTING.md) includes commands, observed results and unverified environments.
- [Dependency and data notices](docs/NOTICES.md) lists versions, provenance and license files.
- Run `.runtime\python\python.exe -B tests\run.py` after setup for the offline suite. The application and tests use the Python standard library. Browser automation is a separate developer tool.
