# Known limitations and optimization candidates

## Evidence limits

- No Raspberry Pi 4, physical ESP32-S3, serial bus, LiDAR USB path, powered
  robot or real wheel motion was used in Phase 7A.6.
- The host benchmark is synthetic Python/mock-UART on an Ubuntu 22.04 x86_64
  laptop with AMD Ryzen 9 8945HX and ROS 2 Humble. It is not Pi performance.
- Bridge receive median rose 0.0071→0.0214 ms; Bridge tick median
  0.0416→0.1057 ms and ON p95 was 0.1532 ms. Relative increases exceed
  provisional 5%/10% investigation thresholds. Absolute tick p95 is under
  0.3% of the existing 60 ms period, which supports local release preparation
  only. It does not establish CPU margin or scheduling safety.
- The Gate measurement is GateTrace hook cost (0.0012 ms OFF/0.0024 ms ON),
  not complete NavigationVelocity.tick() duration or 20 ms scheduling.
  Paced timer intervals, jitter, p99 deadline miss rate and executor
  starvation were not measured.
- The benchmark's CPU totals include subprocess workloads and graph sampling;
  they are not callback CPU utilization. The mock invocation interval is not
  a timer interval.
- Graph API timings are laptop-local synthetic endpoint counts. No causal
  link between graph cost and a real missed Gate deadline is established.
- One million synthetic analyzer records used about 2,040 MiB peak RSS and
  15.721 seconds. The analyzer retains records and deduplication fingerprints
  in memory; it is an offline Laptop-side tool.
- Writer queue saturation/drop handling and mocked disk/path failures are
  covered, but real filesystem-full/permission loss, SD-card behavior, flush
  durability and power-loss recovery are not.

## Diagnostic/data limitations

- No formal schema_version; deployments are identified by repository commit.
  Event names are currently a mix of uppercase task events and lowercase
  subsystem events. Unknown fields are tolerated, but cross-version consumers
  need tests and revision awareness.
- process_instance is per writer process; task, native Goal, Bridge session
  and firmware boot identifiers are event-specific. Events without shared
  identifiers stay separate.
- Wall timestamps are UTC; monotonic timestamps are host-local. Do not compare
  monotonic values across hosts. Cross-host one-way latency remains null unless
  offset and uncertainty are verified.
- Pi scan source/receipt DDS metadata is unavailable on the native callback
  path. Header timestamp does not prove USB sweep completion.
- ESP32 firmware does not timestamp encoder measurements. Pi timestamps Q
  response parse/receipt, and UART round-trip includes transport and firmware
  work that is not separately measured.
- The Pi cannot identify whether a zero came from Nav2 or the Laptop Gate.
- AUTO_RECOVERY, HOLD_EXIT, Gate ALLOW and fresh UART frames are not proof of
  physical wheel motion. Real encoder and action evidence is still needed.
- The Dashboard diagnostics UI is not wired to the offline analyzer. JSONL
  analysis is a separate Laptop CLI workflow.
- No writer schema version, host clock proof or runtime Pi package version is
  presently guaranteed by the release.

## Deployment and safety limitations

- amr_diagnostics.py is an unconditional import and settings.py preflight
  dependency even with tracing disabled.
- The actual Pi branch, source/install/control directories, profile, map,
  package versions, interface/IP and device paths have not been queried.
- Checked-in bringup.yaml values differ from Phase 6F.3's example phase paths.
  The operator must verify the active profile before deployment; no Pi match
  is assumed.
- Master switch powers/disconnects motors, Pi and ESP32 together. There is no
  separate motor-only isolation or independent physical E-stop. A stationary
  powered check has motors powered and requires direct supervision at the
  switch. Physical movement requires a separate approved procedure.
- Firmware source did not change; reflashing is not required for this release.
- Dashboard pytest plugin autoload needs missing lark on this host; selected
  tests passed with plugin autoload disabled. This does not replace running
  the intended deployment's complete suite.
- The system test interpreter lacked pyserial; PTY tests used an already
  installed compatible Python module. Install declared runtime dependencies
  on both target hosts before launch.

## Candidates, only after target evidence

1. Measure paced Pi 4 Bridge receive/tick and full Gate callback duration,
   expected-deadline interval, p95/p99, CPU, RSS, queue drops and storage
   latency under equivalent OFF/ON stationary workloads.
2. Measure scan and odometry callback intervals and timestamp quality on the
   actual ROS/RMW/driver versions.
3. Consider streaming analyzer/deduplication only if real log sizes or laptop
   memory require it; preserve session boundaries and exact correlation rules.
4. Version the event schema only when a compatibility consumer or migration
   need exists; document stable fields and event aliases before doing so.
5. Optimize only a demonstrated bottleneck. Do not add graph queries,
   subscriptions, executor changes or control-path work speculatively.
