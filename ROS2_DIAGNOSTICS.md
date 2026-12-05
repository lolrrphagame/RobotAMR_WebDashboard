# ROS 2 Diagnostics · Phase 7A.2

Diagnostics trên Laptop dùng ngay subscription, executor, bộ đọc lệnh và action callback đang phục vụ Navigation. Mặc định tắt. Để ghi trace trong lần chạy được giám sát tiếp theo, thêm biến môi trường vào Terminal 2 trong quy trình hiện tại.

```bash
AMR_DIAGNOSTICS=1 ./amr-network.sh laptop navigation \
  web_control:=true rviz:=false map:="$HOME/dev_ws/maps/my_home_01.yaml"
```

Log nằm ở `~/.ros/amr-bringup/diagnostics/` trên Laptop. Có thể đổi thư mục qua `AMR_DIAGNOSTICS_DIR`. Mỗi tiến trình có ID riêng, queue tối đa 1.024 dòng, file xoay theo ngưỡng 4 MB với ba bản sao cho mỗi tiến trình. `dropped_events` là số lỗi ghi hoặc sự kiện bị bỏ quan sát được tính đến lúc xếp dòng hiện tại vào queue. Writer chạy riêng và các hook chỉ xếp hàng trong callback. Khi queue đầy, writer lỗi hoặc thư mục không tạo được, quyết định điều khiển vẫn dùng các đầu vào hiện tại. Tắt trace bằng cách bỏ biến `AMR_DIAGNOSTICS` hoặc đặt bằng `0` trước khi launch.

## Cách đọc log

| Event | Dữ liệu |
| --- | --- |
| `scan_sample` | Header, DDS source/receipt, thời điểm bắt đầu/kết thúc callback, khoảng cách giữa callbacks, thời gian xử lý, tuổi header, validity, frame, scan time, time increment và số phần tử. |
| `gate_tick`, `gate_state` | Mẫu mỗi giây và snapshot khi quyết định hoặc nhóm điều kiện thay đổi. Có 25 tick trước sự kiện, thời gian tick và DDS graph lookup, lifecycle, freshness, session, footprint timestamp, native Goal và FollowPath status. `causes` ghi các điều kiện đồng thời. |
| `gate_nonzero_blocked`, `controller_command_rejected` | Lệnh khác zero hợp lệ đầu tiên bị Gate chặn trong mỗi nhóm điều kiện, hoặc lỗi đọc/kiểm tra command ở mức validation. Mẫu command chứa source/receipt, tuổi, khoảng thời gian giữa mẫu nhìn thấy, linear/angular và GID. `command_state` phân biệt không có mẫu mới, zero của Nav2, mẫu bị loại, hoặc lệnh khác zero bị chặn. `output=gate_zero` đánh dấu zero do Gate phát. |
| Event của `NavigationTasks` | UUID của task và native Goal, phase, lý do, waypoint, Pause/Resume/Cancel, Hold và auto recovery. `RECOVERY_STAGE_END.duration_ms` đo từng giai đoạn chờ bằng monotonic. `HOLD_EXIT.hold_duration_ms` đo từ khi vào Hold. |

`scan_header_age_ms` là tuổi dữ liệu Gate nhìn thấy. `publisher_minus_header_ms` là khoảng cách giữa header và timestamp publish DDS, có ý nghĩa khi publisher đóng dấu header trên cùng đồng hồ. `callback_delay_ms` là từ DDS receipt tới callback hoặc tới lúc Gate lấy command, gồm thời gian chờ được xử lý. ROS 2 Humble Fast DDS lấy các giá trị này từ metadata DDS. [Mã rmw_fastrtps Humble](https://github.com/ros2/rmw_fastrtps/blob/humble/rmw_fastrtps_shared_cpp/src/rmw_take.cpp)

`dds_delivery_bounds_ms` có thể tính từ timestamp khi đã biết biên offset đồng hồ. Command từ writer cục bộ đã xác minh dùng cùng đồng hồ Laptop. Đường scan Pi–Laptop chưa có bằng chứng offset gắn với từng mẫu trong runtime, vì vậy delay DDS xuyên máy và số scan bị mất được ghi `null`. Giá trị header quá cũ hoặc đi trước đồng hồ là triệu chứng về timestamp. Để quy nguyên nhân cho publisher, mạng hoặc sai đồng hồ cần thêm bằng chứng. `local_costmap_footprint_source_ns` là timestamp của publication footprint. Nội dung costmap từng layer cần nguồn quan sát riêng.

## Kết quả chạy mock/PTy

Local mock capture from the diagnostics-enabled `auto-recovery` run on ROS domain 194 used a PTY UART. Its raw JSONL is intentionally excluded from the release; the compact regression in `tools/test_amr_diagnostics_report.py` preserves the analyzer checks without shipping a raw capture. An excerpt used one task UUID and native Goal:

| Thời điểm từ Hold | Sự kiện |
| ---: | --- |
| 0 ms | `HOLD_ENTER` khi tuổi header LiDAR 512,3 ms. |
| +0,27 ms | `gate_state` chuyển BLOCK, `stale_scan_header` và `task_holding`, đầu ra `gate_zero`. |
| +219,9 ms | Thoát chờ đầu vào an toàn, bước sang chờ STOP đo được. |
| +240,2 ms | Gate nhận command hợp lệ khác zero trong lúc chờ STOP và ghi `gate_nonzero_blocked`. |
| +340,0 ms | `AUTO_RECOVERY`, `HOLD_EXIT` sau 340,0 ms, Gate trở về ALLOW. |

Suite ESP32/Bridge chạy 145 bài và đều qua. Kịch bản `auto-recovery` cho cùng kết quả khi bật và tắt trace, gồm TF, localization, scan và scan + TF. Kịch bản `waypoint-resume` đi đủ ba waypoint qua hai lần Pause/Resume có gián đoạn 0,2 và 3,2 giây. Log chứa hai cặp Pause/Resume, hai lần khởi tạo lại native action và không có sự kiện auto recovery trong kịch bản này. Kiểm tra Python compile và `git diff --check` qua.

Bộ phân tích JSONL tổng quát vẫn là bản sơ bộ của giai đoạn trước. Với định dạng 7A.2, dùng `HOLD_ENTER`, `HOLD_EXIT`, `gate_state.causes` và ID task để dựng timeline. Một dòng `gate_state` có thể là chuyển sang ALLOW hoặc thay đổi điều kiện trong khi đang đứng yên.

## Phạm vi thay đổi

- ESP32_AMR `amr_navigation_velocity.py` instrument `scan()`, `tick()`, `control_tick()` và trạng thái action qua `actions()`.
- ESP32_AMR `amr_navigation_task.py` instrument nhận Goal, dispatch, feedback, kết quả, Hold, Cancel, dịch vụ STOP/Resume và nhánh phục hồi của `update()`.
- ESP32_AMR `amr_diagnostics.py` mở rộng writer hiện có với cấu hình bật/tắt, timing, bộ đếm drop, lịch sử và snapshot.
- ESP32_AMR `tests/test_laptop_diagnostics.py` kiểm tra timing giả lập, các trạng thái scan và command, nguyên nhân đồng thời, tương đương đầu ra, lỗi logger và phục hồi.

## Phase 7A.3 · Pi Bridge, UART, LiDAR và odometry

### Runtime đã xác minh từ source

Native bringup trong `my_amr/amr_bringup/launching.py` khởi chạy `amr_navigation_bridge.py` và node `rplidar_ros/rplidar_composition` trên Pi. Bridge đi theo class chain `NavigationBridge → ContinuousBridge → BridgeV33 → BridgeV32`; các phiên bản `amr_ros2_bridge_v3.py` đến `_v3_2.py` chỉ cung cấp base implementation. `/joint_states` được xuất từ Bridge. `amr_odom_from_joints.py` chạy như process `wheel_odometry` trên Laptop, nhận `/joint_states` và xuất `/odom` cùng TF.

`rplidar.launch.py` và launch action native đều đặt frame `laser_frame`, serial port/baud từ cấu hình và scan mode được cấu hình. Môi trường dev hiện tại không có package `rplidar_ros`, nên chưa xác minh được version package hay trạng thái USB trên Pi. Không sửa firmware hoặc deploy thiết bị.

### Bật log và truyền môi trường

Mỗi tiến trình dùng cùng `amr_diagnostics.py`, mặc định tắt. Đặt `AMR_DIAGNOSTICS=1` trong môi trường lệnh bringup; `AMR_DIAGNOSTICS_DIR` đổi thư mục. Native launch tạo Pi Bridge và Laptop odometry bằng `ExecuteProcess` kế thừa môi trường launch. Nhánh worker hiện có cũng sao chép `os.environ`. `my_amr/amr_bringup/settings.py` kiểm tra `amr_diagnostics.py` cùng entrypoint trên mỗi host để tránh thiếu import khi bringup sau này.

```bash
AMR_DIAGNOSTICS=1 ./amr-network.sh pi navigation
```

Mặc định log ở `~/.ros/amr-bringup/diagnostics/` trên từng host; tiến trình có tên file và process instance riêng. Queue bounded 1.024 event, writer riêng, rotation 4 MB với ba bản sao. Event trong control loop chỉ xếp hàng; không ghi file đồng bộ. Nếu logger không tạo được hoặc queue đầy, quyết định Bridge không phụ thuộc diagnostics.

### Event và giới hạn timestamp

| Event | Dữ liệu |
| --- | --- |
| `navigation_command_received`, `navigation_command_rejected`, `navigation_command_inhibited` | Source và DDS timestamps, processing time trên Pi, command interval, publisher GID/session, vận tốc, RPM yêu cầu/giới hạn và cause code. Bao gồm zero bình thường, stale, invalid DDS/session, writer, low-speed và đổi hướng. |
| `uart_transaction`, `uart_response_invalid`, `encoder_feedback` | Từng transaction đã có (`Q`, `V`, `ARM_CONT`, `STOP`, `T`, startup commands), thời điểm đầu/cuối, round trip, timeout/protocol validity, boot ID, RPM đo được và trạng thái encoder/firmware. Không phát sinh query bổ sung. |
| `stop_begin`, `measured_stop_verified`, `bridge_fault_latched` | Cause, trạng thái trước/sau, command gần nhất, RPM, UART STOP và thời gian tới measured STOP. STOP bình thường như Nav2 zero vẫn được ghi như một sự kiện bình thường. |
| `bridge_tick`, `control_loop_overrun`, `joint_states_published` | Timer interval/duration, DDS graph và command read, UART query/velocity, publish duration, encoder gap, wheel positions/velocities và loop overrun cùng thành phần tại thời điểm đó. |
| `pi_scan_sample` | Chỉ khi bật diagnostics: header, DDS source/receipt nếu có, callback timing, local interval, header age, validity và số ranges; không ghi ranges. Observer chỉ subscribe `/scan`, không relay/republish và không tham gia control. Dùng nguyên SingleThreadedExecutor hiện có; không đổi executor hoặc scheduling. Callback scan trên native bridge path không có DDS MessageInfo nên source/receipt timestamps hiện unavailable; header và local callback timing vẫn được ghi. |
| `odometry_sample`, `odometry_published` | Joint header timestamp, DDS metadata, callback timing, delta encoder, integration dt, velocity, publish time cho `/odom` và TF, cùng nguyên nhân drop/zero/rebaseline. |

`dds_delivery_bounds_ms` của Pi-local scan observer chỉ dùng timestamp cùng host. Với command Laptop→Pi, log giữ raw source/receipt/processing timestamps nhưng `cross_host_one_way_latency_ms=null`; `command_age_ms` và `command_to_uart_source_age_unverified_ms` không được coi là one-way latency khi clock offset chưa được xác minh. Firmware không gửi encoder sample timestamp: Pi đóng dấu `JointState` tại lúc parse Q response, và log ghi rõ đây là thời điểm nhận/parse trên Pi chứ không phải thời điểm encoder đo. UART round trip gồm Pi write/read, firmware response và transport; không tách được ESP32 internal processing latency. Header LiDAR cũng không chứng minh thời điểm USB hoàn tất sweep. Pi không thể biết một zero được phát bởi Nav2 hay Gate; correlation cần đối chiếu timestamp với log Laptop.

### Fixture JSONL và timeline

Local Bridge fixture with UART/firmware mock delayed the Q response by 25 ms and recorded 126 lines covering normal zero, command acceptance, command timeout, STOP, UART STOP verification and measured STOP. The raw JSONL is intentionally excluded from the release; compact synthetic regression records cover the same classification boundaries. From normal zero:

| Thời điểm | Sự kiện |
| ---: | --- |
| 0 ms | `NORMAL_ZERO` được nhận, không gắn với mất command. |
| +0,038 ms | Lệnh khác zero được nhận. |
| +50,635 ms | `stop_begin`, cause `NAVIGATION_COMMAND_EXPIRED`. |
| +227,392 ms | `measured_stop_verified`; xác minh STOP mất 176,755 ms. |

Q round trip lớn nhất trong fixture là 25,158 ms do delay mock. Đây là UART mock timing, không phải đo latency ESP32 thật.

### Test và overhead sơ bộ

- 8 test Phase 7A.3, gồm command categories, UART timeout/delay, STOP verification, control-loop overrun, scan observer, odometry baseline/gap/integration và diagnostics enabled/disabled: PASS.
- 139 ESP32_AMR diagnostic và regression tests liên quan, gồm Humble DDS metadata test: PASS.
- 20 `my_amr` activation/supervision tests: PASS.
- Python compile và `git diff --check`: PASS.
- Không chạy trên robot hoặc Pi; không thay đổi hành vi điều khiển, QoS, timer period, timeout, UART baud hay firmware.

Trên host dev, năm mock run mỗi chế độ mất median 1.419 s khi tắt log và 1.425 s khi bật log (chênh 5,1 ms, 0,36%); cùng một fixture và UART sequence. Observer kiểm tra 720 range mẫu mất median 0,058 ms, p95 0,065 ms mỗi callback trong 1.000 lần gọi, không dropped event. Đây là overhead Python trên host dev, không thay cho benchmark CPU/DDS thực tế trên Pi.

### File Phase 7A.3

- ESP32_AMR: `amr_navigation_bridge.py`, `amr_odom_from_joints.py`, `amr_diagnostics.py` and `tests/test_pi_diagnostics.py`. Raw mock captures are retained only in the local workspace and are not part of the release.
- `my_amr`: `amr_bringup/settings.py` thêm dependency diagnostics vào kiểm tra entrypoint.
- Dashboard: tài liệu này and the compact analyzer test; raw JSONL remains local only.

## Phase 7A.4 · Offline end-to-end report

`tools/amr_diagnostics_report.py` đọc schema thực tế ở Phase 7A.2/7A.3, không import ROS 2 hoặc `rclpy`. Hỗ trợ file lẻ, nhiều file, thư mục JSONL đã rotate, Laptop/Pi riêng hoặc chung, lọc `--session`, `--since`, `--until`, summary terminal và báo cáo JSON/Markdown. Exact duplicate JSON object được loại bỏ; dòng malformed được đếm và bỏ qua. Event `dropped_events` là bộ đếm tích lũy nên báo cáo lấy mức lớn nhất theo process, không cộng lặp từng dòng.

Run the compact portable analyzer regression (which writes synthetic records to a temporary file) with:

```bash
python3 -B -m unittest discover -s tools -p 'test_amr_diagnostics_report.py' -v
```

Các file được giữ làm báo cáo tóm tắt là [AMR_DIAGNOSTIC_REPORT.md](acceptance/phase7a4/AMR_DIAGNOSTIC_REPORT.md), [AMR_DIAGNOSTIC_REPORT.json](acceptance/phase7a4/AMR_DIAGNOSTIC_REPORT.json) và [STOP_TIMELINE.md](acceptance/phase7a4/STOP_TIMELINE.md). Báo cáo ghi rõ đây là fixture/mock, không phải dữ liệu robot thật. Các đầu vào JSONL gốc đã được loại khỏi release; báo cáo vẫn giữ phân tích từ 144 dòng fixture, gồm hai session độc lập, không kết hợp thành cùng một chuyến chạy và không tính latency Laptop–Pi. Trong dữ liệu chạy thật, hai STOP record chỉ gộp khi có cùng command source timestamp và publisher GID; nếu thiếu khóa này, báo cáo giữ các episode riêng. Ghép bằng ID không cấp phép so sánh wall/monotonic clock giữa host.

Ví dụ dùng log rotate:

```bash
python3 tools/amr_diagnostics_report.py \
  --laptop-dir "$HOME/.ros/amr-bringup/diagnostics" \
  --pi-dir /path/to/copied-pi-diagnostics \
  --output-dir /path/to/report
```

Có thể truyền `--laptop FILE`, `--pi FILE`, `--laptop-dir DIR`, `--pi-dir DIR` nhiều lần; mỗi host có thể bỏ qua nếu chưa thu log. `--session ID` lọc session/bridge session/task/native Goal ID. Ví dụ thời gian: `--since '2026-12-05T03:00:00+00:00' --until '2026-12-05T04:00:00+00:00'`. Không truyền `--output-dir` để xem báo cáo Markdown trên terminal; thêm `--json` để in JSON.

### Kết quả fixture và phân loại STOP

| Episode | Phân loại | Trigger / STOP cause | Bằng chứng | Hold / recovery |
|---|---|---|---|---:|
| Laptop `STOP-001` | SAFETY STOP | LiDAR unavailable, header age 512,3 ms | `HOLD_ENTER`, Gate block và nonzero command bị chặn | Hold 340,032 ms; Automatic Recovery sau 339,973 ms |
| Bridge `STOP-002` | SAFETY STOP | `NAVIGATION_COMMAND_EXPIRED` | Trước đó có `NORMAL_ZERO`, tiếp đến nonzero được nhận, `command_link_interrupted`, `stop_begin`, UART verification và `measured_stop_verified` | STOP verification 176,755 ms; không có dữ liệu hold/recovery tiếp nối |

`NORMAL_ZERO` là lệnh bình thường và không được đếm là STOP hay mất kết nối. Chuỗi zero → nonzero → command expiry → measured STOP là một episode của bridge session `base_link/71b4afd22ba9a5213e543284e501718f`. STOP preflight và sự kiện shutdown ở fixture không bị coi là nguyên nhân của episode này. Fixture Laptop có một LiDAR hold; nó không được liên kết với STOP bridge vì định danh session không khớp.

Gate tick interval có 4 mẫu duy nhất sau khi loại tick lặp giữa `gate_state` và `gate_tick`: mean 19,730 ms, p95 20,016 ms, max 20,020 ms. Gate timer period 20 ms lấy từ `node.create_timer(.02, self.tick)` trong runtime `amr_navigation_velocity.py`; với `--gate-period-ms 20`, 1/4 mẫu vượt period. Gate execution max 0,535 ms; graph inspection max 0,209 ms, khoảng 40,6% mean Gate execution trong các mẫu có sẵn. Bridge period 60 ms lấy từ `LOOP_PERIOD_S = 0.06` trong `amr_ros2_bridge_v3.py`; fixture không có bridge tick sample nên không thể tính overrun. UART round trip có 66 mẫu (max 25,158 ms), do fixture mock đã trì hoãn phản hồi Q 25 ms. LiDAR callback interval có hai mẫu; scan header age có 6 mẫu; encoder feedback interval suy ra từ timestamp nhận Pi có 43 khoảng. Percentile dưới 20 mẫu được đánh dấu không đại diện.

Metric `N/A` trong báo cáo vì schema/fixture không có mẫu tương ứng: LiDAR publish interval; Pi bridge loop interval/duration; odometry callback duration; executor starvation; thời gian costmap/native action/recovery blocker riêng trên bridge; và thời điểm động cơ thực sự chạy lại. DDS delivery có hai mẫu bounded ở đường command nội bộ Laptop; không có cross-host one-way sample. Command-to-UART duration có một mẫu 0 ms trong fixture mock; không đại diện phần cứng. Encoder feedback interval có 43 khoảng nhận/parse trên Pi, không phải timestamp đo encoder. Callback scheduling, callback execution, Gate execution, UART RTT và scan/header age được giữ thành các đại lượng riêng. Không gọi chúng chung là network latency. Không có clock offset và uncertainty được xác minh, vì vậy one-way Laptop↔Pi latency unavailable. Dữ liệu chỉ là mock/fixture, không kết luận custom architecture gây gián đoạn.

### Kiểm tra settings và đóng gói deployment

Thay đổi `my_amr/amr_bringup/settings.py` của Phase 7A.3 thêm `amr_diagnostics.py` vào danh sách file kiểm tra ở control directory cho Pi native và Laptop. Đây là kiểm tra tồn tại/đọc được trước launch; không thay đổi tham số, node graph, QoS, timer, Gate, STOP hay recovery. Khi helper được staged đầy đủ, diagnostics vẫn mặc định tắt nếu `AMR_DIAGNOSTICS` không bật. Nếu helper thiếu, preflight sẽ từ chối khởi chạy ngay cả khi diagnostics tắt; đó là kiểm tra dependency bổ sung được chủ đích.

Đã kiểm tra và cập nhật hướng dẫn release hiện có trong `my_amr/docs/PHASE_6F3.md`: bước backup có lưu helper nếu đã tồn tại trên Pi, và danh sách `rsync` đưa `amr_diagnostics.py` vào cùng Pi control directory với bridge. Helper chỉ dùng Python standard library, không có dependency diagnostics bên ngoài. Lệnh staging được ghi trong hướng dẫn là:

```bash
rsync -a -e "$amr_ssh" "$amr_control/amr_diagnostics.py" \\
  "$amr_pi:amr_uart_v33_phase6f1/"
```

Laptop phải dùng cùng helper trong `control_dir` cho Navigation Gate, task và odometry. `settings.py` sẽ bắt lỗi thiếu file trước launch; vì vậy preflight kiểm tra cả hai phía. Phase 7A.4 chỉ cập nhật hướng dẫn backup/staging, không thực thi lệnh `rsync`, kết nối hoặc triển khai Pi.

### Kiểm thử Phase 7A.4

`python3 -m unittest discover -s tools -p 'test_*.py' -v`: 12 PASS. Test bao gồm normal zero, LiDAR Hold/Gate block, command expiry/verified STOP, automatic recovery, manual Pause/Resume, nhiều điều kiện đồng thời, dedup, missing host/metadata, clock verification, rotated files, malformed/out-of-order rows, session/process/boot boundaries, exact cross-host command correlation, overrun threshold và percentile kỳ vọng. `python3 -m py_compile tools/amr_diagnostics_report.py tools/test_amr_diagnostics_report.py`: PASS. `git diff --check`: PASS. Không chạy ROS 2 hoặc phần cứng.

## Phase 7A.5 validation snapshot (2026-12-05)

The full acceptance record and benchmark summary are in [`acceptance/phase7a5/`](acceptance/phase7a5/). Large raw synthetic benchmark samples and mock JSONL captures are intentionally excluded from publication. Phase 7A.5 status is **PASS for local validation**, not hardware acceptance. Local runs used Humble, isolated ROS domains and mocked UART/firmware. No Pi connection, deployment, physical ESP32, motor command or robot movement occurred.

Phase 7A.5 found and corrected two defects. First, the unreachable logger-construction path in `optional_log()` meant `AMR_DIAGNOSTICS=1` did not create the JSONL writer. It now initializes only for exact value `1`, while unset/`0` returns no logger. Initialization errors are reported on stderr. Second, ON startup exposed duplicate clock fields in the periodic Bridge event; its event fields now merge before emission rather than passing duplicate kwargs. The Pi diagnostics scan observer is only instantiated when a logger exists. The helper remains an unconditional import and preflight dependency even with tracing off; `PHASE_6F3.md` stages and backs it up alongside the Pi control files.

Local regression snapshot: ESP32 control/diagnostics 160 tests passed in the final run; `my_amr` 24 passed; analyzer 15 passed; selected Dashboard backend tests 103 passed; diagnostics UI E2E 1 passed; isolated `my_amr` colcon build succeeded. Full details and commands are in the acceptance report. The first bringup mock attempt found system `/usr/bin/python3` lacked `pyserial`; the rerun used the compatible pure-Python module already present in local ESP-IDF tools, without installing a package. Local startup-only runs with diagnostics unset, `0` and `1`, single-goal recovery, waypoint recovery/cancellation and manual-resume PTY scenarios passed. The initial ON run failed at the periodic event, was corrected, and the ON rerun passed.

Synthetic OFF/ON Bridge medians: receive callback 0.0071 ms OFF / 0.0214 ms ON; tick 0.0416 ms OFF / 0.1057 ms ON. ON p95 tick was 0.1532 ms against the source-configured 60 ms Bridge period. Relative changes exceed provisional review targets and require a paced Pi 4 measurement. The Gate source timer is 20 ms; the benchmark measured only its `GateTrace` hook, not full Gate callback scheduling. Existing graph endpoint checks run once per existing Gate/Bridge timer callback; instrumentation adds no graph query.

Analyzer scaling on synthetic logs: 10k records 0.138 s/34 MiB, 100k 1.568 s/218 MiB, 1M 15.721 s/2,040 MiB peak RSS. Queue saturation and disk-full simulation are covered with bounded queues and mocked I/O. Mock automatic motion resumption was checked through active action progression, fresh UART velocity frames and simulated encoder tick changes after recovery. This does not establish physical movement. See `STOP_RECOVERY_TEST_MATRIX.md` and `KNOWN_LIMITATIONS_AND_PHASE7B_CHECKLIST.md`.

Reproduce analyzer checks and scale locally:

```bash
python3 -B -m unittest discover -s tools -p 'test_amr_diagnostics_report.py' -v
python3 -B tools/benchmark_amr_diagnostics_report.py
```

The automatic recovery fixtures explicitly compare mock encoder tick counts before and after data recovery and operator Resume. Ticks are generated by the PTY firmware model, not physical encoders. Phase 7A.6 final local acceptance is recorded in [acceptance/phase7a6/PHASE_7A_FINAL_ACCEPTANCE.md](acceptance/phase7a6/PHASE_7A_FINAL_ACCEPTANCE.md). The 160 ESP host tests, 24 bringup tests, 15 analyzer tests, 103 selected backend tests, one diagnostics UI E2E, isolated package build and documented mock/PTy scenarios passed. One waypoint-resume PTY attempt had a transient mock UART Q/STATUS timeout and passed unchanged on retry; it remains in the regression report. No physical hardware was accessed. The report set includes the release manifest, deployment/rollback procedure and Phase 7B plan. Diagnostic events have no formal schema_version; timestamps and identifiers must be interpreted within the limits documented there. Phase 7B hardware validation remains separate.
