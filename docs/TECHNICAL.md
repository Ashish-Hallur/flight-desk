# Technical guide

## System boundaries

A travel coordinator needs enough context to decide whether to contact a traveler and what to verify. The application accepts two airports, one origin-local travel date and optional local times. It never requests an airline login, a passenger identity or authority to act. Its only external operations are public data reads and the first-run software downloads.

```text
Start.cmd → start.ps1 → verified Python → launch.py
                                  ├─ native llama.cpp when available
                                  └─ server.py on 127.0.0.1 → browser
trip.py → feeds.py → assessment.py → brief.py → validated briefing
             │                           └─ optional browser CPU inference
             ├─ NWS hourly × two grids
             ├─ AWC terminal forecasts × one batch
             └─ FAA NAS status × one snapshot
```

Reference data stays on disk. Feed results are in memory. The UI uses the local API, local CSS, original SVG artwork and system fonts. No front-end build, CDN or hosted inference service is involved.

## Inputs and chronology

`tools/vendor.py` filters the pinned airport catalog to U.S. and territory rows with usable codes and zone data. The bundled CSV has 2,760 entries. Airport names, IATA, ICAO/catalog identifiers, FAA location IDs, coordinates and 31 time zones are resolved offline. The interface accepts exact three- or four-letter codes, trimmed and case-insensitive. It excludes ambiguous metro codes such as NYC. It does not infer K-prefixed ICAOs for Hawaii, Alaska or territories. A recognized airport can still lack a terminal forecast or a scheduled passenger service.

`trip.py` uses Python ZoneInfo.from_file with bundled IANA files. The browser asks the server for today, tomorrow and the last valid date in the chosen origin zone. The server independently enforces the range on submission. All instants are compared in UTC. Each user-entered wall time is converted with both possible folds and round-tripped. Zero valid instants means a skipped time. Two means an ambiguous time. Both cases require another input. Arrival defaults to the departure calendar date in the destination zone. Next day adds one calendar day there. The check for arrival strictly after departure applies when both times are known. Actual flight duration, seat availability and route service are outside the input model.

- A timed endpoint screens one hour before through one hour after the supplied instant. This two-hour window is a prototype assumption. An untimed endpoint screens the local calendar day. Converting both midnights separately handles 23- and 25-hour days.
- Intervals are half-open. Overlap requires `max(starts) < min(ends)`. A notice ending at 15:30 does not apply to a window beginning at 15:30.
- For active windows, the lower bound is clipped to assessment time. A supplied time at or before now is marked passed. If the date alone was supplied, the endpoint passes at the next local midnight. Each endpoint is treated separately. The screen describes the future portion of the chosen windows, not a historical replay.

## Three source contracts

NWS and AWC are distinct NOAA products with different endpoints, schemas, spatial scales and purposes. Related observations can underlie both. Neither is counted as an independent vote for a hazard. The airport catalog and time zones are infrastructure.

| Product | Inputs and normalization | Operational use |
|---|---|---|
| [National Weather Service](https://www.weather.gov/documentation/services-web-api) | GET https://api.weather.gov/points/{lat},{lon} rounded to four decimals. Follow only its HTTPS api.weather.gov/gridpoints/... hourly link. Parse offset-aware period boundaries, updateTime, shortForecast, wind and probabilityOfPrecipitation. | Public hourly forecasts over a grid near each airport. The exact returned periods govern coverage. Broad forecast text explains expected weather beyond the TAF horizon. |
| [Aviation Weather Center](https://aviationweather.gov/data/api/) | GET https://aviationweather.gov/api/data/taf?ids=KJFK,KSFO&format=json with the available four-letter codes. Choose the newest issue per airport, clip decoded groups to validity and retain rawTAF. | A terminal-specific forecast, often around 24–30 hours. A missing station, empty segment list or 204 response is a gap. Only prevailing groups count toward continuous coverage. |
| [FAA NAS status](https://nasstatus.faa.gov/api/airport-status-information) | Parse XML update time in GMT, airport code, program type, direction, reason, times, delay statistics and scope. Match catalog FAA IDs exactly. See the [FAA FAQ](https://www.fly.faa.gov/fly/FAQ/faq). | This is a snapshot. Programs may change or disappear before travel. A successful feed with no matching entry differs from a failed request. |

The server sends an identifying user agent. Lookup URLs are constructed from reference data. Redirects are restricted to the same approved HTTPS host. Responses have a 3 MB cap. Four jobs share a bounded pool. Requests have five-second socket timeouts, up to one retry for network/transient server errors, a 12-second adapter budget and a 13-second overall collection wait. A budget overrun becomes a coverage error. A thread already in an OS network call can finish later. Request time and source update time are recorded separately.

A process-local cache holds up to 128 successful results, keyed by source and request URL. TTLs are 10 minutes for NWS, five for AWC and two for FAA. If a refresh fails, an older cached result can appear as stale context. Independently, the product-age limits are 12 hours for NWS, eight hours for TAF and 20 minutes for FAA. A timestamp over ten minutes in the future also fails freshness checks. These are prototype tolerances. Stale context never generates a finding. A missing timestamp is displayed as unavailable where the format permits it. Compare gaps with the assessment instant, since revisiting a source URL later can show a different product.

AWC uses **Outside forecast window** when a fresh terminal forecast exists but its published validity does not overlap the trip window. **Partial** indicates incomplete periods within the requested window. Both labels show the forecast's local start and end directly in the row. **Unavailable** covers missing forecasts and cases with no usable decoded period for the window. These outcomes depend on the published terminal forecast and can differ from the NWS hourly result.

## Evidence and decision rules

Each evidence row includes an ID, airport, endpoint, provider, source URL, condition, facts, applicable interval, update/fetch times and relevance. Each coverage row describes an airport/provider pair. Sorted prevailing intervals are merged to find uncovered time, including internal holes. Malformed sections produce partial or failed coverage. A source can contribute a valid positive finding despite other gaps.

**Weather.** Hourly forecast terms for thunderstorms, freezing precipitation, heavy snow/blizzard, dense fog and strong winds trigger screening. Explicit gusts at least 35 mph also qualify. Ordinary rain probability and sustained wind text provide context. TAF flags visibility below 3 statute miles, minimum broken/overcast/vertical ceiling below 1,000 feet, gusts at least 30 knots, thunderstorms/cumulonimbus or freezing weather codes. A visibility value of 6+ clears the low-visibility check. TEMPO, probability and intermittent groups are identified separately. This is a screening heuristic. It does not model aircraft minima, runway configuration, carrier procedures or delay probabilities.

**FAA.** Ground stops and ground-delay programs constrain arrivals into the listed airport. General delays have direction. Without a reliable end, only a timed window containing the current report can qualify. An undated stop clock is interpreted only for recognized offsets on the same date within eight hours of the report. The observation time is the earliest supported instant, never an invented start time. Date-only same-day programs generally remain context. A later window requires explicit overlap. A program average describes the program as a whole.

Closure text is handled conservatively. Explicit non-scheduled, transient general aviation or particular aircraft restrictions are excluded from the passenger verdict. Only a plain unconditional airport closure with a parseable UTC date range qualifies as a confirmed closure. Recurring and complex notices retain the text and may warrant a scope check. The parser cannot interpret every NOTAM. Programs outside the window or in the other direction stay visible with their exclusion reason.

The XML may include an `Airspace_Flow_List` for FAA Airspace Flow Programs. Flight Desk skips this section during airport screening. A fresh, successfully parsed airport snapshot is labeled **Covered**, including when it has no matching airport entry. The source update time and scope remain in the details. Unknown XML sections and unreadable airport records still flag partial coverage. [FAA program descriptions](https://www.fly.faa.gov/ois/help)

**Combining.** Contiguous or overlapping weather records are grouped by airport, condition and conditionality. All contributing IDs remain available. FAA records stay distinct, with cross-references to coincident weather matching the stated cause. Priority is reported airport disruption, then potential disruption, then a no-signal result only if every active endpoint has a complete weather product, otherwise insufficient coverage. All elapsed also yields insufficient coverage. Gaps remain visible independently. This avoids false confidence from two correlated forecasts or a clean current snapshot for next week.

## AI responsibilities and limits

The verdict, thresholds, provider facts and eligibility rules are computed before inference. Qwen2.5-0.5B-Instruct Q4_K_M runs on CPU at temperature zero with a 2,048-token context. The prompt supplies trip windows, gap identifiers, the verdict, up to six candidate findings with representative evidence IDs and permissible actions. It contains no raw external instructions. The model cannot call tools. The small candidate bound keeps local inference practical.

The model ranks up to three finding/evidence pairs, selects an eligible action and composes a two-sentence explanation from allowed grounded clauses. The grammar limits the possible facts and wording. This is intentionally constrained generation. In the absence of findings the ranked list is empty. When an FAA disruption applies, a reported finding must lead. An example response shape follows.

```json
{"ranked":[["F4","E22"],["F1","E19"],["F2","E20"]],"action":"buffer","why":"The FAA reports a ground stop at MIA. The impact on your flight is uncertain."}
```

The backend validates the exact keys, ranking length, pair membership, uniqueness, priority, action, explanation length and permitted clauses. It rejects new numerical claims. Dates, times, measurements and links are always rendered from backend records. Invalid output gets one shorter retry. On failure the UI explicitly labels deterministic guidance. A local model is useful for prioritization and phrasing. Its output is neither an independent observation nor a calibrated prediction. Operators should review the suggested action.

**Two execution paths.** By default the launcher attempts a local native server with a private loopback port and a bounded readiness wait. A Windows job object ties its lifetime to Python. Active Smart App Control or an incompatible binary selects a browser worker using the same verified GGUF, a bundled WebAssembly build of llama.cpp and CPU-only execution. A browser tab loads the weights from loopback, with no second internet download. A model loaded in another tab consumes additional RAM. The browser sends the structured proposal back for validation against the original in-memory assessment. No model answer overrides the risk classifier.

## API and safety boundaries

| Local endpoint | Contract |
|---|---|
| GET / | Local UI. Static files are explicitly allowlisted. |
| GET /api/health | App readiness, native readiness, selected runtime and availability of local weights. Actual worker readiness is shown per tab. |
| GET /api/airports?code=JFK | Resolved metadata and origin-local date bounds. Invalid input returns 400. |
| POST /api/assess | JSON with origin, destination, date and optional departure, arrival and nextDay. Returns trip, assessed instant, status, findings, evidence, coverage, gaps and briefing. In browser mode a provisional fallback and an inference task are included. |
| GET /model.gguf | Verified local model bytes for browser execution. |
| POST /api/brief | Browser-only second step. A short-lived token associates the proposed JSON with its facts. Success returns a validated briefing. A failed first proposal returns one retry task. |

Example request using the **origin-local** travel date in YYYY-MM-DD format. Set the date at runtime.

```js
const a = await fetch('/api/airports?code=JFK').then(r => r.json())
const r = await fetch('/api/assess', {
  method: 'POST', headers: {'Content-Type':'application/json'},
  body: JSON.stringify({origin:'JFK', destination:'KSFO', date:a.tomorrow,
                        departure:'10:00', arrival:'13:30', nextDay:false})
}).then(r => r.json())
console.log(r.status, r.coverage)
```

The app binds to 127.0.0.1, validates Host and Origin, caps JSON requests at 4 KB and limits concurrent assessments to three. Pending browser validations are bounded to 16 with four-minute expiry. DOM text uses textContent. There is no arbitrary URL proxy or general directory serving. Logs use short request IDs, stages, durations and coverage states. The server has no user database or trip history. It is a single-user desktop prototype. Do not expose it via public tunnels or shared network interfaces. Public services can see request IP addresses and the coordinates or station codes used. Local users on the machine may reach loopback ports.

## Moving toward production

1. Partner with Operations to review missed disruptions, overly broad warnings, appropriate actions and the cost of false positives. Measure recall for urgent cases, operator acceptance, time saved and coverage by airport and lead time.
2. Add approved flight-specific schedule and status data before making carrier or flight-specific claims. Evaluate itinerary feasibility, connection windows and downstream travel independently.
3. Establish provider agreements, monitored freshness targets, schema drift alerts, bounded background refresh, backoff, incident handling and privacy-aware audit trails. Benchmark validated briefing quality and latency against a deterministic baseline.
4. For shared deployment add authentication, authorization, tenant isolation, signed installers or managed hosting, dependency scanning, release signing, telemetry controls and accessibility testing with real users. Keep an operator in charge of rebooking and passenger communications.
