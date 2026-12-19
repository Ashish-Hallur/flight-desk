# Testing and release guide

## Checks that run without internet

From the extracted folder after the first launch, open a command prompt and run

```bat
.runtime\python\python.exe -B tests\run.py
```

The runner can also use a separate Python 3.11+ interpreter. It inserts the source directory explicitly so the isolated Windows interpreter can discover the modules. No pip or third-party test framework is needed. One test opens a temporary loopback HTTP port. All provider payloads in this suite are local.

| Area | What the checks establish |
|---|---|
| Trip input | JFK/KJFK, SFO/KSFO, Alaska, Hawaii, territories, case and whitespace, unknown/foreign/metro codes, duplicate endpoints, missing, malformed and out-of-range dates, invalid times and request types |
| Time | Overnight arrival, optional times, origin/destination offsets, equality rejection, elapsed intervals, spring and fall clock changes, every bundled zone |
| Adapters | Real payload parsing, missing station or groups, temporary probability, vertical visibility, exact thresholds, invalid fields, malformed bodies, HTTP failures, retries, stale cache and untrusted URL rejection |
| Screening | Exact interval boundaries, holes, contiguous risk grouping, conditionality, direction, general delays, ground stops, closure scope, partial coverage, FAA snapshot coverage, future exclusions and explicit future intervals |
| AI | Valid ID pairing, rank and action checks, fabricated numbers, unsupported statements, first-pass rejection, successful retry, repeated failure and model outage |
| HTTP | UI and airport routes, health, unlisted files, Host, Origin, body size, content type and schema |

The original fixtures are actual public responses captured around 19:42 UTC on 17 December 2026. `nws.json` is the hourly grid for JFK, `taf.json` is the KJFK/KSFO batch, and `faa.xml` is a NAS snapshot. Two responses from 19 December 2026 cover SFO/JFK terminal validity and an FAA snapshot containing an Airspace Flow Program. Tests freeze the clock and create small variations in memory to exercise boundary conditions. The application never reads these files. To rehearse an expired live scenario, see [the captured example](Example.png) and the assertions in [test_program_scope](../tests/test_desk.py).

## Browser and live tests

Manual reviewers need only Start.cmd and a browser. For automated developer checks, use Node with Playwright and installed Chrome, then run `node tools/ui.cjs` in the project root while the app is running. This is a development-only dependency. The script opens a temporary headless browser profile, uses the clipboard, and writes screenshots to .work. It connects to the port recorded by the current extracted copy. Check clipboard contents before running if you need to preserve them.

The script checks keyboard access to help, live demo submission, visible progress, validated AI output, copy text including provider URLs, source panels, narrow layout, invalid-code handling, a second timed airport, mixed coverage, reset during an in-flight assessment and browser-mode inference outage. The intentional invalid-code and simulated outage cases can log HTTP 400 and 503. A browser-side exception or failed assertion fails the run. No fixed live weather or disruption verdict is asserted because conditions change. For a different active FAA destination set the DEST environment variable to an appropriate U.S. airport. Default MIA works with the example screenshots. Near local midnight verify the selected travel dates manually.

## Observed verification

The coverage fix passed all **21 offline tests**. A live Chrome run around 21:11 UTC on December 19, 2026 returned partial AWC coverage for SFO → JFK on December 20 and **Outside forecast window** for December 25. FAA showed **Covered** for both airports on both dates. The OCA → LAX check confirmed that AWC can still be **Unavailable** at a station with no forecast. The forecast row and expanded explanation were also checked at 375px. The live run used the rules-only path to isolate coverage behavior.

The typography update was verified in Chrome at 1366×768 and 375×800 on December 18, 2026 UTC. Chrome reported Tahoma as the font actually drawn for representative text. The browser suite checked font size and weight in the form, toolbar, help dialog, status bar and live results. The 19 offline tests also passed after the update.

Windows x64 development host, build 26300, Windows PowerShell, embedded CPython 3.14.6 and headless Chrome 159.0.8154.107. The live session occurred on 17 December 2026 UTC.

- **19 offline tests passed.** Parser and HTTP errors were injected deliberately. The native server request/validation branch was tested with controlled responses.
- **Browser CPU inference passed.** Verified local Qwen weights produced schema-constrained JSON through wllama. JFK → SFO tomorrow returned partial TAF periods and complete NWS coverage. The answer remained qualified and referenced coverage gaps. The real model returned an empty risk list and normal guidance.
- **Active disruption passed.** LAX → MIA near the report time produced a real Miami ground stop, thunderstorms and conditional low visibility. The validated model ranked the stop first. A general-aviation-only LAX notice and a Miami departure-only delay were visible but excluded. The captured screenshot is illustrative.
- **Multiple risks and missing coverage passed.** OCA → MIA produced ranked citations for the ground stop and weather with unavailable OCA terminal coverage. A simulated failed model load retained evidence, six coverage rows and a visible rules-only label.
- **UI passed.** Checked 1366×768 and 375×800 viewports, clipboard text, help via keyboard, source details, error states, reset and refresh.
- **Bootstrap recovery passed.** A fresh folder with spaces started with a partial Python download and corrupt native ZIP. The launcher replaced both, fetched and verified all three files, and extracted the runtimes. Follow-up runs verified the local cache. A separate listener occupied an old port. The app acquired a free port and a duplicate launch returned the existing URL. Ctrl+C in an isolated test console closed the service and released the port.

**Verification limits.** This was a fresh extraction on an existing Windows installation. A separate clean Windows VM and the full Windows 10/11 matrix were unavailable. Smart App Control rejected a native llama.cpp DLL on this host. The launcher automatically selects the tested browser CPU path when that policy is active. Native end-to-end generation remains unverified on a permissive host. Browser tests navigated to the printed URL with automatic browser opening suppressed. Explorer double-click and the default-browser association still merit a manual check on a second machine. The tests do not establish reliability for all possible outages, changing provider schemas or Windows policies.

## Rebuild and acceptance checklist

1. Run the offline tests. Launch and check the model lamp and provider detail panels. Check that an unavailable source does not erase healthy evidence.
2. To rebuild reference files from pinned public inputs, use `.runtime\python\python.exe tools\vendor.py` from this folder. This optional step overwrites the bundled data and requires network access. Review any data changes, licenses and timestamps before release.
3. Run `.runtime\python\python.exe tools\package.py` to build **Aleph-Assessment-Ashish-Hallur.zip**. The packager writes explicit relative paths from an allowlist, normalizes Windows launcher line endings and checks archive integrity. It excludes downloaded runtime files, working outputs, environment files, private correspondence and logs.
4. Extract to a new writable folder containing a space. Ensure the top level contains Start.cmd, README.md and the source directories. Run Start.cmd from outside the project directory to exercise path handling. Wait for model readiness, submit the demo route, inspect the result, copy the handoff and open a source.
5. Relaunch while running, compare URLs, stop with Ctrl+C and confirm the previous port closes. Relaunch offline to verify cached startup. Live sources will show failures without internet. Restore connectivity and assess again.
6. Before distribution check the receiving organization’s approved delivery method. Script-bearing archives may be restricted by email gateways.
