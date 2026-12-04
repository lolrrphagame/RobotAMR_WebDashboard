# PBL4 AMR · Nghiệm thu cấu hình mạng và vận hành offline

## Tối ưu status và feedback encoder · 05/12/2026

Phạm vi lượt này là giảm STOP do freshness của telemetry từ Pi. Kiến trúc
Goal/session tự phục hồi ở lượt trước được giữ nguyên. Mã nguồn xác nhận
Gate trước đây dùng cùng mốc 230 ms cho command deadman và tuổi
`/amr_bridge/status`. Reader status dùng `command_qos()` (`BEST_EFFORT`,
depth 1, lifespan 230 ms); writer dùng `telemetry_qos()` (`RELIABLE` nhưng
cũng có lifespan 230 ms). Publisher reliable tương thích với reader best
effort, nhưng reader best effort không bảo đảm nhận mẫu. Lifespan 230 ms
có thể loại mẫu telemetry cũ trong lúc jitter. `/joint_states` cũng dùng
`telemetry_qos()` dù encoder là mẫu tích lũy cần ưu tiên giá trị mới nhất.

Log ROS thật xác nhận `/joint_states` đến Laptop có jitter lớn: trong phiên
07:22 ngày 04/12, DDS p50/p95/p99/max là 432,7/1187,4/1762,3/3034,0 ms;
phiên 15:39 có max 2144,4 ms. `Pi_publish_ms` và `odom_executor_ms` trong
phiên 07:22 có p95/max lần lượt 0,8/10,2 ms và 0,4/2,0 ms; `sample_gap`
p95/max là 120,3/419,7 ms. Đây là phép đo đường
joint feedback, không phải phép đo trực tiếp status bridge. Log các lần
`Waiting for Motor Bridge status` không lưu sequence/arrival của status,
nên hiện chưa chứng minh từng STOP do QoS hoặc status; log `STALL` là lỗi
firmware thật và vẫn cần xác nhận người vận hành.

### Đường dữ liệu và chính sách cuối

```text
Nav2 → command Gate → TwistStamped (BEST_EFFORT, 230 ms) → Pi → UART → ESP32
                         ↑                                  │
       status riêng (RELIABLE, latest, không expiry) ←──────┤
       encoder joint (BEST_EFFORT, latest, không expiry) ←──┘
       Pi/ESP32 watchdog và kiểm tra phiên tiếp tục chặn lệnh cũ
```

| Luồng | QoS cuối | Freshness và vai trò |
| --- | --- | --- |
| Velocity command | `BEST_EFFORT`, depth 1, volatile, lifespan 230 ms | Giữ nguyên timestamp nguồn, writer được cấp quyền, latest-only và watchdog Pi/ESP32. Không nới command deadman. |
| Motor Bridge status | `RELIABLE`, depth 1, volatile, không lifespan | Latest state gồm fault, firmware boot ID, Pi session nonce, encoder continuity và quyền. Status age riêng 3,5 s chỉ áp dụng cho nhận Goal mới/tiếp tục sau hold. |
| `/joint_states` | `BEST_EFFORT`, depth 1, volatile, không lifespan | Mẫu encoder tích lũy; bỏ hàng đợi cũ và không tự hết hạn theo command watchdog. Odom chỉ xử lý timestamp tăng và tự rebaseline khi gap vượt 1 s. |
| `/scan` | Sensor-data profile hiện tại | Nav2 costmap/collision và gate vẫn dừng nếu scan hỏng hoặc quá tuổi. |

Khi native Nav2 Goal đang `EXECUTING`, Gate giữ đường command qua mất status
chỉ khi action handle, GID của bridge, Pi nonce, ESP32 boot ID và quyền
Navigation gần nhất vẫn cùng phiên đã xác minh. Không dùng status cũ để
nhận một session mới. Gate cần status mới trong 3,5 s để admit Goal hoặc tự
tiếp tục sau hold; mốc này dựa trên max 3,034 s quan sát được ở joint DDS,
cộng biên khoảng 0,46 s. Nếu trạng thái bị lỗi, Pi/ESP32 từ chối vận tốc
cục bộ và watchdog dừng; khi status báo fault/session mới, Gate vẫn giữ
nhiệm vụ nhưng yêu cầu xác nhận với lỗi thật. Command vẫn dừng sau 230 ms
nếu Nav2 không phát lệnh mới. Không có timestamp nào được làm giả.

Pi dùng vòng serial đồng bộ hiện hữu: đọc lệnh mới nhất, UART `Q`, đọc lại
lệnh depth 1 trước `V`, rồi publish feedback. Không thêm thread hoặc giao
dịch UART đồng thời. Bridge hiện xuất `loop_interval_ms` và
`loop_duration_ms`; Dashboard Motion Analysis lưu cùng `uart_query_ms`,
`joint_gap_ms`, `command_to_uart_ms` và `bridge_status_age_ms` để lấy
phân vị trực tiếp sau khi triển khai. Chưa có bằng chứng UART là nút thắt:
đo trước đây trên robot là 30,4 ms cho `Q`, còn cảnh báo log cho thấy DDS
chiếm phần lớn trễ ở các gap được ghi.

### So với Josh Newans

Ở commit `da6b40b`, Josh nối Nav2 → Twist Mux → `diff_drive_controller`
→ ros2_control hardware interface → serial Arduino. `twist_mux.yaml` đặt
Navigation/joystick 0,5 s, controller manager ở file đó là 30 Hz và Nav2
controller 20 Hz. `diffdrive_arduino` đọc encoder và ghi motor trực tiếp
trong hardware `read()`/`write()`; mã tham chiếu không có một Motor Bridge
status deadline từ xa song song với watchdog command. PBL4 giữ custom
UART bridge trên Pi và laptop Nav2, nhưng bỏ việc dùng tuổi status telemetry
như command freshness khi một native Goal cùng session đang chạy. Không
migrate sang ros2_control và không đổi vận tốc, PI, NavFn hay RPP.

### So sánh kiểm thử cùng kịch bản

Kịch bản `continuous` dài hơn 120 s sẽ chạy trên cùng mock/PTy, cùng một
Goal, cùng tập mất odom/TF/scan/command và một lần status-only gap 3,1 s.
Baseline dùng ESP32_AMR `657ac89`; bản tối ưu giữ nguyên bản đó và chỉ thay
QoS/freshness. Điền bảng sau từ JSON mỗi lượt trước khi chốt nghiệm thu:

| Chỉ số | Baseline `657ac89` | Tối ưu |
| --- | ---: | ---: |
| Status-only gap 3,1 s: hold / STOP / lệnh V trong gap | 1 / 1 / 3 | 0 / 0 / 51 |
| Goal hoàn tất / mất · thời lượng | 1 / 0 · 147,84 s | 1 / 0 · 144,46 s |
| Manual Resume / native cancel | 0 / 0 | 0 / 0 |
| `STOPPING` transitions tổng trong tuyến | 9 | 9 |
| Command watchdog hết hạn | 2 | 2 |
| Status age p50/p95/p99/max (ms) | Không đo trực tiếp | 28,68 / 50,70 / 1644,42 / 3104,48 |
| Pi loop interval p50/p95/p99/max (ms) | Không đo trực tiếp | 60,00 / 60,03 / 60,09 / 72,69 |
| Pi loop duration p50/p95/p99/max (ms) | Không đo trực tiếp | 37,22 / 42,27 / 42,59 / 72,45 |
| UART Q p50/p95/p99/max (ms) | 35,22 / 35,54 / 35,67 / 35,83 | 35,26 / 35,63 / 35,73 / 35,98 |
| Command-to-UART V p50/p95/p99/max (ms) | 40,28 / 64,78 / 65,54 / 107,96 | 29,37 / 53,91 / 54,45 / 179,79 |

Status gap riêng không còn làm ngắt chuyển động; tổng STOPPING transitions
của cả tuyến vẫn là 9 vì các ca command watchdog, TF và LiDAR tiếp tục dừng
an toàn. Vì vậy lượt mock chứng minh giảm đúng một nguyên nhân đã cô lập,
không chứng minh mọi lần dừng hoặc chuyển động sàn đã được khắc phục.

Ca blackout status riêng 4,2 s (vượt status admission bound) cũng qua: native
Nav2 action/session/GID giữ nguyên, Pi tiếp tục nhận lệnh UART mới, không vào
hold, không STOP và không Resume. Regression mock sau QoS change cũng qua:
10 native Goals liên tiếp cùng launch; FollowWaypoints A→B→C qua holds LiDAR
0,2/0,5/1/3/10 s tại B, rồi native Cancel trong LiDAR hold không phát lại
lệnh sau scan hồi phục. Đây là mock/PTy, không phải chạy sàn. ESP32/Bridge
unit suite: 138 pass. Backend suite: 308 pass, 1 skip, 1 flaky TLS/WSS
handshake timeout; chính bài TLS/WSS này pass khi chạy riêng (1 pass). ROS
package `my_amr` build thành công.

Pi đã chạy release `~/amr_uart_navigation-3698f53` (symlink
`~/amr_uart_navigation`), checksum bốn script khớp laptop và remote
`py_compile` qua. Stationary-only thật trong 10 s nhận 164 status, 164 joint
states, 73 scan và 165 lệnh Navigation; cả 165 lệnh bằng zero, requested và
limited RPM đều `[0, 0]`, bridge `READ_ONLY`. Sau đó Laptop dừng trước Pi;
Pi xác nhận `Final STOP and stationary feedback verified`. Không có powered
Goal và không chạy Dashboard service trong lượt triển khai này.

Việc kiểm thử này là mock/PTy, không chứng minh robot chạy sàn mượt. Bài
nghiệm thu thật cần người giám sát, vận tốc thấp, khu vực trống, kiểm tra
verified STOP trước/sau, và thu CSV Motion Analysis. Không chạy powered
Goal trong lượt chỉnh sửa này.

Rollback source trước status QoS: checkout Dashboard, ESP32_AMR và my_amr
đều có nhánh `backup/before-status-qos-20261205`; ESP32_AMR rollback runtime
về Pi release `657ac89` bằng cách chuyển symlink `~/amr_uart_navigation`
nguyên tử. Sau khi dừng các launch và xác minh STOP, lệnh Pi cụ thể là:

```bash
ssh ubuntu@robot1.local
rollback_dir=$(mktemp -d "$HOME/.amr-nav-rollback.XXXXXX")
ln -s "$HOME/amr_uart_navigation-657ac89" "$rollback_dir/link"
mv -Tf "$rollback_dir/link" "$HOME/amr_uart_navigation"
rmdir "$rollback_dir"
```

Khôi phục source Laptop bằng các nhánh backup đã nêu rồi build lại
`my_amr`. Không cần thay firmware; lượt này không sửa firmware.

## Tự tiếp tục trên robot dùng công tắc nguồn tổng

Phần cứng PBL4 dùng một công tắc tổng cắt cả động cơ, Pi và ESP32. Bản
trước yêu cầu tín hiệu E-stop phụ mà robot này không có. Log Pi lúc
07:26:24 ngày 04/12 ghi `NAVIGATION_COMMAND_EXPIRED`. Khoảng 13 ms sau,
Laptop ghi chờ Motor Bridge status. Log không đủ để kết luận từng gói
DDS trễ ở đâu. Code cũ chuyển hold tạm thời thành yêu cầu Resume do
`automatic_enabled` phụ thuộc vào tiếp điểm E-stop.

```text
Nav2 → gate giữ Goal và quyền Operator → DDS TwistStamped → Pi → UART → ESP32
       Gate xác minh cùng GID, phiên bridge và boot ID firmware
       Pi chỉ chạy lệnh khác zero gửi tới phiên bridge hiện tại
```

Pi sinh mã phiên mới mỗi khi tiến trình bridge khởi động. ESP32 cung cấp
boot ID qua UART và bridge latch lỗi nếu ID thay đổi hoặc encoder mất
tính liên tục. Gate so sánh hai thông tin này cùng writer DDS. Lệnh
khác zero được gắn mã phiên để Pi mới từ chối cả lệnh còn mới gửi cho Pi
cũ trong lúc Laptop chưa thấy việc khởi động lại. Các mẫu zero vẫn
dùng ngay để dừng. Cơ chế này dùng chung status và topic vận tốc hiện
có. Watchdog, timestamp nguồn và kiểm tra va chạm giữ nguyên.

Hết watchdog, mất scan hoặc mất DDS tạm thời chỉ giữ nhiệm vụ. Gate
chờ trạng thái Pi mới, xác minh phiên, STOP và điều kiện Navigation
trước khi tiếp tục bằng lệnh mới. Nếu Nav2 đã thất bại, gate thử lại
cùng nhiệm vụ hoặc phần waypoint còn lại. Đổi writer thật, mất quyền,
restart, lỗi phần cứng, STOP của người vận hành và trạng thái phiên
không thể xác minh chặn chuyển động. Gián đoạn discovery đơn lẻ chưa
xác minh được phiên thì robot đứng yên cho tới khi có bằng chứng.
Tiếp điểm E-stop trên cấu hình khác vẫn được giám sát và latch lỗi.

Ca bridge tạm thời không cấp quyền tái hiện native đang phát vận tốc
trong lúc gate phát zero và Pi xác minh STOP. Trạng thái cấp quyền Pi
độc lập với việc đã nhận lệnh khác zero. Khi dữ liệu hợp lệ trở lại và
phiên giữ nguyên, gate tự tiếp tục. Bằng chứng ghi nhận lỗi chính là
điều kiện xác nhận cũ, chưa ghi nhận vòng chờ lẫn nhau còn tồn tại.

### Nghiệm thu có người giám sát

Khởi động ba Terminal theo Quick Start, đặt Initial Pose và xác nhận
scan khớp map. Chạy một Goal ngắn ở khu vực trống. Theo dõi trạng thái
Recovering, giữ nguyên Goal và tự trở lại Running sau gián đoạn
thông thường. Thử Request STOP và Cancel dưới giám sát. Kiểm tra bật
lại công tắc nguồn tổng khi robot đã đứng yên, khởi động lại Terminal
Pi và xác minh nhiệm vụ cũ chờ xác nhận. Giữ robot đứng yên nếu định
vị hoặc trạng thái phần cứng chưa xác minh được.

### Kết quả kiểm thử

- Profile chính báo `estop_monitored=False`. Goal dài 147,53 giây đã
  hoàn thành qua 13 lần gây gián đoạn. Giữ cùng native action 12 lần.
  Có ba lần watchdog hết hạn, 0 lần Resume, 0 Goal mất và 0 lần gate
  hủy native action. UART V p50/p95/p99/max là
  35,77/60,75/63,09/187,70 ms trong PTY mock.
- Lượt lặp 147,54 giây giữ gián đoạn lệnh cho tới khi Pi báo
  `NAVIGATION_COMMAND_EXPIRED` và verified STOP. Native action vẫn
  executing. Khi mở lại luồng lệnh, Goal hoàn thành với 0 lần Resume,
  0 Goal mất và 0 lần hủy native action.
- Đã chạy 10 Goal liên tiếp, tuyến A → B → C với gián đoạn tại B,
  Cancel, thay Goal Web và kiểm tra yêu cầu Go Home ở trình duyệt.
- Mô phỏng cắt nguồn bằng cách dừng bridge đột ngột và thay phiên ESP32,
  khởi động lại Pi/bridge với
  boot ESP32 cũ, và khởi động lại supervisor. Các ca giữ đầu ra ở
  zero trong khoảng kiểm tra trước khi có quyền mới. Firmware đổi
  boot ID giữa hai lượt đọc UART sẽ latch lỗi kể cả giữ cùng GID.
  Cấu hình E-stop tùy chọn được kiểm tra riêng và vẫn latch khi nhấn.
- Trên robot thật ở chế độ đứng yên, thu được 65 scan, 134 joint state,
  133 odometry và 182/182 lệnh Navigation bằng zero. Pi xác nhận hai
  bánh 0 RPM, firmware disarmed và verified STOP, kể cả khi tắt stack.
  Nghiệm thu chuyển động tự động trên sàn vẫn cần người giám sát.

### Rollback phiên nguồn tổng

Dừng các tiến trình sau khi xác minh STOP. Trỏ lại symlink Pi
`~/amr_uart_navigation` tới `~/amr_uart_navigation-2747483` bằng
phương pháp đổi tên nguyên tử bên dưới. Chuyển cả ba checkout Laptop
về `backup/before-session-recovery` và build lại overlay my_amr.
Hai đầu DDS cần chạy cùng một phiên bản. Bản đồ và cấu hình Web đã lưu
giữ tại đường dẫn hiện tại.

## Đường Navigation trước lượt nhận diện phiên robot

**Trước lượt bỏ timeout dư thừa**

```text
Nav2 → gate Laptop kiểm song song odom, TF, AMCL, scan và footprint
     → DDS TwistStamped → Pi nhận zero để mở lại phiên → UART → ESP32
```

**Sau lượt bỏ timeout dư thừa**

```text
Nav2 quản lý pose, costmap, va chạm, controller và recovery
     → gate Laptop giữ quyền điều khiển và Goal, chặn scan LiDAR không dùng được
     → DDS TwistStamped → Pi kiểm writer, tuổi lệnh, encoder và STOP → UART → ESP32
```

Gate đã bỏ các hạn riêng cho `/odom`, `odom → base_link`, TF AMCL,
footprint local/global và khoảng trống lệnh controller. Feasible RPP dùng
pose mà Nav2 thực sự đưa vào lượt tính lệnh. Plugin từ chối pose encoder
đã cũ trong cache TF, dùng `transform_tolerance` 0,30 s và cùng biên đồng
hồ 20 ms. Mất riêng bản tin `/odom` vẫn cho phép chạy khi pose encoder qua
TF còn mới và Nav2 vẫn có lệnh hợp lệ. Chỉ dùng TF chain ở gate để xác nhận
Initial Pose khi nhận nhiệm vụ. [Mã lấy pose của costmap Humble](https://github.com/ros-navigation/navigation2/blob/humble/nav2_costmap_2d/src/costmap_2d_ros.cpp#L594), [Xử lý lớp costmap trong controller Humble](https://github.com/ros-navigation/navigation2/blob/humble/nav2_controller/src/controller_server.cpp#L368).

LiDAR vẫn được kiểm tra theo thời điểm quét và nội dung bản tin tại Laptop.
Humble `ObservationBuffer` đánh dấu current theo lúc buffer nhận dữ liệu,
nên một mẫu tới muộn với timestamp cũ có thể làm costmap trông như mới.
Scan hỏng hoặc quá tuổi làm gate phát zero và giữ Goal. Khi phục hồi sau
một lần cắt chuyển động, gate chờ verified STOP, một lượt cập nhật local
costmap và lệnh Nav2 mới. Footprint chỉ dùng làm mốc cập nhật khi phục hồi.
[Mã ObservationBuffer Humble](https://github.com/ros-navigation/navigation2/blob/humble/nav2_costmap_2d/src/observation_buffer.cpp#L154).

Pi đã bỏ điều kiện phải nhận một mẫu zero mới để mở phiên. Sau khi STOP đã
được xác minh, bridge chỉ cho chạy bằng lệnh mới hơn mốc STOP và mốc nhận
DDS writer. Watchdog 230 ms, giới hạn RPM/gia tốc, kiểm tra encoder, E-stop
và firmware đi cùng đường này. Việc nhận zero khi rảnh giúp duy trì link và
zero khi cần STOP vẫn có hiệu lực. Khe hở lệnh với cùng writer và vẫn có
trạng thái Pi hợp lệ do watchdog xử lý. Mất giám sát trạng thái Pi, đổi
writer, mất lease, STOP, E-stop và lỗi phần cứng thuộc luồng xác nhận.
Chỉ có khoảng 230 ms kiểm độ mới trạng thái Pi. Mốc 460 ms dành
cho trường hợp chính vòng supervisor trên Laptop bị đình trệ. Lease Web
250 ms và xác nhận Action 3 s giữ chức năng ranh giới. Progress checker
25 s của Nav2 xử lý thiếu tiến độ. Số tiến trình và node bringup giữ ở
15 và 26 như phép đo phía dưới.

Đường mặc định giữ nhiệm vụ xuyên suốt các lần chờ và thử lại của Nav2.
Thời hạn lệnh không kết thúc Goal. Thời gian thực hiện Goal và thời gian
giữ nhiệm vụ không có giới hạn tổng. Auto Resume sau lần cắt an toàn vẫn
cần tiếp điểm E-stop được giám sát, E-stop không latch và xác minh STOP.
Profile Pi hiện trường chưa có tiếp điểm đó trong ROS.

### Log thật và kiểm thử phục hồi

Log 04:24 ghi joint gap 60,0 ms, DDS 194,5–358,4 ms và executor odometry
0,3 ms. Gate đổi sang lý do mất supervision rồi Nav2 hủy Goal. Log xác
nhận gói đến muộn, chưa xác định nguyên nhân ở DDS transport hay Wi-Fi.
Ở 04:27, gate báo chờ lệnh/STOP cùng một đợt DDS đến muộn. Native sau đó
ghi thành công waypoint đầu. Chưa xác nhận deadlock kéo dài ở lượt thật.
Code cũ dùng tuổi lệnh trên Pi để suy ra mất supervision và coi GID
controller tạm thời rỗng như writer mới. Bản hiện tại phân biệt writer
thực sự đổi, trạng thái giám sát trễ và watchdog lệnh. Trạng thái
`navigation_authorized` dựa vào writer và phần cứng; watchdog vẫn kiểm
từng lệnh. Zero có thể đi xuống trong lúc chưa đủ điều kiện cấp lệnh chạy.

Resume trước đây có thể đã được Web nhận rồi bị xóa ở tick kế tiếp khi
`safe` tạm thời false. Bản hiện tại giữ yêu cầu cùng nhiệm vụ và lease,
hiển thị bước còn thiếu, và vô hiệu hóa xác nhận cũ khi có sự kiện an
toàn mới. Costmap chỉ phải cung cấp mốc cập nhật mới khi hold liên quan
LiDAR. Khoảng trống riêng bản tin trạng thái hoặc command không cần
thêm một lần chờ footprint. Lỗi scan quá tuổi với mẫu 1,3444 s vẫn dừng.

Ở 04:03, Feasible RPP cấu hình thành công trước cảnh báo phản hồi
`/controller_server/change_state` bị timeout. Mock cold start cũng tái
hiện lỗi phản hồi `get_state`. Launcher mới chờ service trả lời rồi gửi
`STARTUP` một lần qua Lifecycle Manager chuẩn. Gate thử lại truy vấn
read-only nếu thiếu phản hồi và chỉ báo sẵn sàng khi cả sáu server Active.

| Mock PTY và Nav2 | Bản `2412ae4` | Lượt sửa |
| --- | --- | --- |
| Hoàn thành Goal / mất Goal | 1/1 · 0 | 1/1 · 0 |
| Thời gian | 146,75 s | 148,91 s |
| Gián đoạn có trạng thái giữ nhiệm vụ | 10/11 | 8/13 |
| Xác nhận Resume / hủy native / số native attempts | 1 / 1 / 3 | 0 / 0 / 2 |
| STOPPING / command expired / feedback expired | 11 / 2 / 0 | 10 / 3 / 0 |
| Đổi dấu vận tốc góc | 44 | 34 |
| DDS command p50/p95/p99/max (ms) | 0,05 / 0,09 / 0,09 / 0,13 | 0,06 / 0,09 / 0,10 / 0,14 |
| Command tới UART V p50/p95/p99/max (ms) | 34,63 / 64,49 / 203,58 / 223,53 | 39,15 / 64,61 / 205,34 / 205,34 |
| Joint interval p50/p95/p99/max (ms) | 55,37 / 65,10 / 65,36 / 95,88 | 55,21 / 65,34 / 65,61 / 95,72 |
| Odom interval p50/p95/p99/max (ms) | 55,39 / 65,10 / 65,36 / 684,51 | 55,23 / 65,34 / 65,63 / 684,35 |
| Scan interval p50/p95/p99/max (ms) | 150,00 / 150,06 / 150,14 / 10050,02 | 150,00 / 150,08 / 150,17 / 10050,03 |

Lượt cuối có thêm mất status 0,6 s và mất thông tin discovery 0,4 s so
với lượt đối chứng. Cùng native action qua 12/13 gián đoạn. Mất riêng
`/odom` 393,4 ms và footprint 1,2 s vẫn có lệnh UART. Mất TF encoder
0,55 s làm robot mock dừng và giữ native action. Nhịp UART Q p95 là
35,58 ms. Cột UART V cuối chỉ đo các lần ghi đã được ESP32 mock xác
nhận. Code baseline lấy mẫu trước khi watchdog quyết định gửi hoặc
bỏ lệnh, nên hai số max có cách lấy mẫu khác nhau. Độ trễ và độ mượt
ngoài hiện trường cần đo tiếp khi chạy sàn.

Mười lượt cold start mock đã đạt Active và STOP đứng yên. Tuyến A → B → C
đã hoàn thành sau năm lần ngắt LiDAR ở B, giữ đúng waypoint và hủy được
tuyến kế tiếp trong lúc giữ. Đã chạy 10 Goal liên tiếp, thay Goal Web khi
đang chạy và tạm dừng, E-stop latch, mất giám sát local khi tiến trình
gate bị treo, STOP của người vận hành và mock thiếu giám sát E-stop.
Mock riêng xác nhận native vẫn phát lệnh khác zero khi gate chỉ chuyển
zero tới Pi. Khi mất cả LiDAR và TF cùng lúc, nhiệm vụ được giữ cho tới
khi tín hiệu phục hồi. Manual keyboard giữ 30 s, SLAM lưu map, chặn ghi
đè và Nav2 nạp lại map. Tất cả 36 bài frontend, 9 bài production, 4 bài
LAN TLS và 309 bài backend đã qua. Một bài backend được skip.

Kiểm tra thực tế ở chế độ đứng yên ghi 71 scan, 176 joint state và
175 odometry trong 11 s. RPLIDAR khởi động mode Sensitivity và graph hiện
đủ các node. Tất cả 175 báo cáo bridge xác minh STOP, hai bánh
0,0 RPM, firmware disarmed và 179/179 mẫu lệnh Navigation bằng zero.
Launcher Laptop đã nạp bản đồ `my_home_01` 122 × 247 ô và Feasible RPP.
HTTPS health trả 200 ở chế độ ROS thật. Pi xác minh STOP lần nữa trước
khi thoát. Nghiệm thu AMCL và chạy theo Goal trên sàn cần người giám sát.
Phiên bản Pi cuối được xác nhận lại qua checksum và một lượt đứng yên
riêng, với 65 scan và 139 trạng thái xác nhận hai bánh bằng 0 RPM.

Để đủ điều kiện tự chạy lại sau một lần cắt an toàn, kiểm tra model và sơ
đồ E-stop đang dùng trước. Nếu có tiếp điểm phụ xác nhận trạng thái thì
dùng kênh giám sát fail-safe cách ly. Nếu cụm hiện tại thiếu tiếp điểm,
cần phần tử an toàn có ngõ phản hồi phù hợp. Xác minh nhấn E-stop, đứt
dây và mất nguồn đều làm ngõ vào mất trạng thái healthy. Chọn GPIO và
giao tiếp 3,3 V theo sơ đồ đã kiểm tra trước khi bật `auto_resume`.

### Hồ sơ tốc độ Web

| Mode | Vận tốc thẳng hỗ trợ | Vận tốc xoay hỗ trợ | Mặc định |
| --- | --- | --- | --- |
| Manual | 0,045 và 0,050 m/s | 0,20 và 0,25 rad/s | 0,045 m/s · 0,25 rad/s |
| Navigation | 0,045 và 0,050 m/s | 0,20 và 0,25 rad/s | 0,050 m/s · 0,25 rad/s |

Bridge báo danh sách preset qua trạng thái runtime. Manual chỉ chấp nhận
giữ tiến/lùi hoặc xoay. Nav2 áp dụng hai tham số atomic và Dashboard đọc
lại trước khi lưu. Feasible RPP áp giới hạn cong, mức sàn 5,55 RPM và mức
trần 14 RPM tiến để chừa trim. Ví dụ 0,050 m/s với 0,25 rad/s nếu đưa
thẳng vào động học sẽ cần 2,74 và 19,21 RPM. Feasible RPP hạ thành phần
góc rồi kiểm tra va chạm cho lệnh sau giới hạn. Bridge vẫn giữ trần
15 RPM và ramp 15 RPM/s. Dashboard hiện riêng cấu hình đã xác nhận, lệnh
yêu cầu, lệnh sau giới hạn, odometry, RPM mục tiêu và RPM đo qua encoder.

Web đã Apply hai cặp tốc độ Navigation vào Nav2 thật trong giàn PTY, đọc
lại tham số, quan sát lệnh tiến và xoay, hoàn tất hai Goal và kiểm tra mọi
lệnh UART đều dưới hoặc bằng 15 RPM. Ca test cũng xác minh Apply bị từ
chối khi giữ Goal và Restore Defaults được đọc lại. Manual Web kiểm tra
mức tiến và xoay qua lệnh RPM gửi bridge, giữ liên tục 31,47 s, nhả nút,
mất kết nối và vật cản. Lưu và áp dụng lại hồ sơ lúc verified STOP được
kiểm tra riêng. Thay đổi tốc độ khi robot thật chạy cần nghiệm thu trên sàn.

### Rollback lượt này

Dừng ba Terminal sau verified STOP. Trên Pi chuyển symlink
`~/amr_uart_navigation` về `~/amr_uart_navigation-2412ae4` bằng lệnh
đổi tên nguyên tử trong mục rollback dưới đây. Trên Laptop chuyển cả ba
checkout về nhánh `backup/navigation-before-timeout-override` rồi build
lại my_amr và Dashboard. Ba commit gốc lần lượt là ESP32_AMR `2412ae4`,
my_amr `cf1be1b`, Dashboard `874c38f`. Map, Home và dữ liệu tài khoản
vẫn thuộc các đường dẫn cũ.

## Navigation liên tục · nghiệm thu lượt trước

### Audit và đối chiếu Josh Newans

Đã đối chiếu phần chạy RViz/Gazebo, chạy robot thật và cấu hình mux trong video
ở 06:19, 09:04 và 18:50 với bài viết của tác giả và các file tại commit được yêu
cầu. Video mở được metadata, chương và khung hình storyboard. Endpoint phụ đề
trả rỗng trong môi trường kiểm tra. [Video của Josh](https://www.youtube.com/watch?v=jkoGkAd0GYk), [Bài hướng dẫn Nav2](https://articulatedrobotics.xyz/tutorials/mobile-robot/applications/nav2/), [articubot_one tại commit hướng dẫn](https://github.com/joshnewans/articubot_one/tree/da6b40b0b08e87d2cf12ae07703bc0b226aa05d7)

`twist_mux.yaml` phân xử Navigation ưu tiên 10 và joystick ưu tiên 100, đều có
timeout 0,5 s. `launch_robot.launch.py` nối mux tới `cmd_vel_unstamped` của
diff-drive. `my_controllers.yaml` đặt controller manager 30 Hz.
`navigation_launch.py` khởi động các lifecycle node của Nav2 và
`nav2_params.yaml` đặt controller 20 Hz, progress checker 10 s. Xacro giao
vận tốc bánh và phản hồi position/velocity cho driver `DiffDriveArduino`.
Mỗi lượt controller gọi `read()` để đọc encoder qua serial và `write()` để
gửi setpoint hai bánh. [Driver DiffDriveArduino trên Humble](https://github.com/joshnewans/diffdrive_arduino/blob/e5eddd2982f4eda21a88835f98bb2ea59e59ab6a/hardware/diffbot_system.cpp#L199)

PBL4 dùng nguyên lý phân xử tại một ranh giới và giữ thời hạn vòng điều khiển
riêng cho UART. [QoS Humble](https://github.com/ros2/ros2_documentation/blob/humble/source/Concepts/Intermediate/About-Quality-of-Service-Settings.rst), [SimpleProgressChecker Humble](https://github.com/ros-navigation/navigation2/blob/humble/nav2_controller/plugins/simple_progress_checker.cpp)

**Đường cũ**

```text
Dashboard/RViz → NavigationTasks → native Nav2 → Feasible RPP
 → gate Laptop gắn epoch + hạn command + min(odom, odom TF, scan, AMCL)
 → DDS /amr/cmd_vel → Pi kiểm tra lại các hạn, UART Q/ARM/V → ESP32
Pi báo feedback expired/đổi epoch → gate cancel native → điều kiện Resume
```

**Đường mới**

```text
Dashboard/RViz → NavigationTasks → native Nav2 → Feasible RPP
 → gate Laptop kiểm tra quyền, feedback, costmap → DDS TwistStamped
 → Pi kiểm tra writer + tuổi command, chốt mẫu mới nhất trước V → ESP32
Gián đoạn dữ liệu → gate phát zero; native giữ Goal hoặc tự Wait/replan
Khi dữ liệu và STOP đã xác minh → chỉ nhận lệnh controller phát sau phục hồi
```

Đường phản hồi đi từ ESP32 qua UART Q tới `/joint_states`, rồi DDS tới node
wheel odometry trên Laptop. Node này phát `/odom` và `odom → base_link` với
timestamp của mẫu encoder. Dời odometry lên Pi sẽ gửi cả odom và TF qua Wi-Fi,
trong khi Nav2 trên Laptop vẫn cần hai dữ liệu đó. LiDAR đi thẳng từ Pi qua DDS
tới AMCL và costmap. Gate sở hữu quyền chuyển động và nhiệm vụ còn tồn tại.
Nav2 sở hữu kết quả native và kiểm tra đường. Pi sở hữu UART, RPM, encoder,
watchdog, E-stop được đấu và verified STOP.

Hai bản dùng 15 tiến trình launch headless, 13 Laptop và 2 Pi. Tổng cộng có
26 ROS node khi graph chạy đủ, gồm 15 node chính, 2 node đọc DDS và 9 node
nội bộ của Nav2/TF. Danh sách này tính riêng bringup, ngoài Dashboard và test
client. Đường vận tốc có hai tầng trung gian, gate và bridge, trong cả hai bản.
Gate bỏ lần xác nhận đường phụ bằng `/is_path_valid` và cơ chế hủy native
action cho từng hold. Bốn cơ chế định thời đã bỏ gồm feedback deadline trên Pi,
zero sớm 115 ms, chờ ổn định 350 ms và hạn 250 ms cho lần hỏi `IsPathValid`
phụ. Hai cơ chế chờ phục hồi được thêm ở tầng nhiệm vụ và Nav2, gồm khoảng
nghỉ 2 s giữa các native attempt và tối đa ba lần Wait 1 s trong BT.

Cả hai bản dùng quyền Operator và zero mới khi startup, thay writer hoặc
sau watchdog. Epoch/token tùy biến trên đường vận tốc được thay bằng DDS
writer GID. UART/firmware tiếp tục xác minh liên kết, STOP và ARM. Pi đọc lại
hàng đợi DDS sâu một mẫu sau Q/ARM, ngay trước V, qua cùng executor và cùng
luồng UART.

### Nguyên nhân đã tái hiện

Log thật khoảng 01:40:25–01:40:26 ngày 04/12 cho thấy Pi báo feedback expired
khi bản ghi odom/TF mới nhất đã 16,7 ms trên Laptop. Native bắt đầu hủy gần
41 ms sau khi gate ghi nhận sự kiện. Đây là hai quan sát khác thời điểm.
Deadline trên Pi thuộc lệnh đã gửi cùng mẫu feedback cũ. Laptop đã nhận mẫu
mới trước khi xử lý báo cáo STOP từ Pi. Cặp số 393,4 ms, 591,1 ms và 1344,4 ms
của người vận hành được tái hiện bằng gián đoạn và mẫu scan có timestamp cũ
trong mock. Thời gian giữa các sample tại hai máy và thời gian xử lý UART
phải được đo riêng khi phân tích các lượt Wi-Fi thật.

| Cơ chế | Baseline | Refactor và tác động |
| --- | --- | --- |
| DDS velocity · `DEADMAN_S`, `CLOCK_OFFSET_NS` | Depth 1, best effort, volatile, lifespan 230 ms. Frame mang epoch và hai hạn. | Cùng QoS. `TwistStamped` mang timestamp nguồn controller trong header. Pi dùng DDS source timestamp ban đầu khi cập nhật watchdog và chỉ nhận một writer. Tuổi tối đa 230 ms, trừ biên đồng hồ 20 ms. Watchdog dừng V khi mất lệnh. |
| Feedback Navigation · `NavigationFeedback.lifetime` | Odom/odom TF 280 ms, scan/AMCL 500 ms hữu dụng trên Laptop sau biên đồng hồ. Pi còn nhận min-deadline của các nguồn. | Ngưỡng Laptop giữ nguyên. Pi kiểm tra tuổi lệnh, UART, encoder và E-stop cục bộ. Feedback thiếu → zero, giữ Goal. |
| Costmap và TF · `COSTMAPS` | Local/global footprint 500/900 ms, TF chain, kiểm tra path thêm ở gate khi restart. | Giữ freshness và TF chain. Chờ local footprint xuất bản sau khi điều kiện phục hồi. Nav2 BT/collision projection xác minh đường cho lệnh mới. |
| Dự phòng zero | Gate gửi zero sớm ở nửa watchdog, ~115 ms. | Khi controller thực sự hết hạn 230 ms hoặc mất điều kiện an toàn, gate phát zero và Pi giữ watchdog. Không chốt Goal bằng timeout lệnh. |
| Link và nguồn | Epoch và neutral handoff, trễ trạng thái bridge 230 ms, mất link khoảng 460 ms. | Giữ mốc độ tin cậy 230/460 ms để phân biệt hold và mất liên kết thực sự. GID writer và zero mới chốt biên vật lý. |
| Phục hồi gate | 350 ms ổn định, sample scan/costmap mới, native retirement, kiểm tra path riêng. | Gộp sự kiện phục hồi vào một chu kỳ healthy → local costmap mới → verified STOP. Native đang chạy tiếp tục cùng action. Khi native abort, thử lại với khoảng chờ tối thiểu 2 s. |
| ROS native · `ACK_TIMEOUT_S`, `failure_tolerance`, `movement_time_allowance` | Acknowledgement 3 s, controller 20 Hz, controller patience 0,3 s, progress checker 25 s. | Giữ các mốc này. BT có tối đa ba lượt Wait/retry 1 s cho một đợt lỗi plan/control. 25 s là giới hạn thiếu tiến độ. |
| Kết nối BT · `default_server_timeout`, `wait_for_service_timeout` | Nav2 chờ phản hồi Action Server 20 ms và chờ Service/Action Server sẵn sàng 1000 ms. | Giữ hai mốc của BT. |
| Vận hành và UART · `UART_TIMEOUT_S`, `SETTLE_S`, `SETTLE_TIMEOUT_S` | Browser lease 250 ms, heartbeat Web 1 s, RViz 800 ms. UART reply 75 ms, tick 60 ms, startup 5 s, đứng yên 250 ms trong tối đa 2 s để xác nhận STOP. Watchdog firmware 300 ms. | Giữ các bảo vệ. STOP, mất quyền, restart bridge, lỗi UART/encoder/firmware hoặc E-stop latch cần người vận hành. |

`auto_resume` chỉ khả dụng khi Pi được cấu hình giám sát tiếp điểm E-stop.
Một lần mất feedback thông thường vẫn giữ native action trên Pi hiện trường.
Nếu gate phải cắt chuyển động vì feedback thực sự hết hạn, cấu hình hiện
trường cần xác nhận Resume. Để nghiệm thu tự phục hồi vật lý, đấu tiếp điểm
phụ fail-safe vào ngõ GPIO phù hợp, xác minh hở dây/nhấn E-stop đều mở latch
và thử có người giám sát trước khi bật `estop_gpio` và `auto_resume` trong
profile Pi. Việc mất một bản tin trạng thái ngắn trên cùng link không tự
làm mất quyền phục hồi khi tiếp điểm vẫn được giám sát.

### So sánh cùng mock và phạm vi vật lý

Giàn test hiện có dùng PTY ESP32, UART Q giả lập 30–35 ms, odom bị chặn
0,2 và 0,3934 s, command 0,4 s, đường chuyển lệnh 0,3 s, scan 0,5911 s với
một mẫu có tuổi 1344,4 ms, rồi các khoảng 0,6 / 1,5 / 3 / 10 s. Tất cả
được áp lên cùng một Goal dài, với E-stop mô phỏng được giám sát. Đã tái
hiện riêng baseline mặc định thiếu giám sát bằng ca `recovery` và nhận
yêu cầu Resume sau các lần thực sự mất feedback.

| Chỉ số mock | Baseline | Refactor đường lệnh |
| --- | --- | --- |
| Goal hoàn thành / mất / Resume tay | 1/1 · 0 · 0 | 1/1 · 0 · 0 |
| Cancel native / số lượt native | 9 / 10 | 0 / 2 |
| Command / feedback expired | 1 / 7 | 2 / 0 |
| STOPPING / đổi dấu vận tốc góc | 10 / 20 | 10 / 22 |
| Thời gian đến verified STOP | 88,54 s | 87,55 s |
| Tuổi command tại subscriber mock, p50/p95/p99/max (ms) | 18,12 / 19,29 / 19,39 / 130,15 | 13,51 / 16,74 / 16,95 / 129,72 |
| UART Q, p50/p95/p99/max (ms) | 30,31 / 35,31 / 35,35 / 35,62 | 35,24 / 35,34 / 35,38 / 35,80 |
| Joint interval, p50/p95/p99/max (ms) | 55,25 / 65,11 / 90,31 / 95,54 | 55,25 / 65,11 / 90,44 / 95,66 |
| Odom interval, p50/p95/p99/max (ms) | 55,26 / 65,11 / 90,31 / 544,97 | 55,25 / 65,11 / 90,43 / 545,01 |
| Scan interval, p50/p95/p99/max (ms) | 150,00 / 150,08 / 150,17 / 10200,02 | 150,00 / 150,08 / 150,18 / 10200,08 |
| DDS hop và tuổi lệnh trước UART V, p50/p95/p99/max (ms) | Chưa có trường cùng cách lấy mẫu trên baseline | DDS 0,05 / 0,07 / 0,08 / 0,10. Tuổi lệnh tới V 37,81 / 57,39 / 187,54 / 222,62. |

UART V mock có p50/p95/p99/max 6,21/6,25/6,28/7,38 ms. Lệnh góc đổi dấu
thêm hai lần trong lượt dài. Bản mới giữ cùng native action qua tám trong
chín gián đoạn. Khi scan mất 10 s và Nav2 tự ABORTED, gate dùng Goal người
vận hành đã gửi và lập đường từ pose hiện tại. Runtime dùng NavFn, Feasible
RPP với lookahead 0,30 m, tiếp cận tối thiểu 0,03 m/s và rotate-to-heading
0,25 rad/s. Mức sàn bánh trong Feasible RPP là 5,55 RPM. Goal checker dùng
0,12 m và 0,20 rad. AMCL lấy cấu hình riêng với `update_min_d=0.05` m và
`update_min_a=0.10` rad. Nhánh giảm góc để giữ cung khả thi tiếp tục được
chiếu va chạm trước khi phát lệnh. Bridge giới hạn ramp 15 RPM/s và ESP32
điều khiển PI.
Các số mock trên dùng loopback DDS và tỷ lệ hoàn thành đo trên một Goal
cho mỗi phiên bản. Khoảng trống có chủ ý làm tăng max interval. Tỷ lệ mất
gói DDS vật lý cần đối chiếu hai đầu theo sequence hoặc capture riêng.

Hồi quy mock đã chạy với vật cản xuất hiện, khu vực hẹp, góc 90° và 180°,
thay Goal hợp lệ và từ chối Goal không hợp lệ, Cancel, Waypoint A→B→C,
mất quyền, mất DDS, E-stop và callback cũ tới muộn. Đã chạy 10 Goal liên
tiếp. Hai bài 90° và 180° có cập nhật vật cản hoàn thành trong 73,02 s và
76,90 s. Bộ Web tích hợp chạy tuyến native, mất backend, hủy nhiệm vụ
còn giữ và STOP khi mất phiên. Go Home được kiểm tra ở luồng Playwright.
Web Manual hold-to-drive
và keyboard hold đều được thử đủ 30 s. Kiểm thử mapping bao gồm lưu, chặn
ghi đè và nạp lại map. Bộ kiểm thử Dashboard có 307 backend pass và một
skip, 36 Playwright dev pass, 9 Playwright production pass và 4 LAN TLS
pass. my_amr có 20 unit pass và ESP32_AMR có 136 unit pass.

Kiểm tra đứng yên với ESP32_AMR `2412ae4` trên Pi và overlay my_amr
`cf1be1b` trên Laptop ghi được 184 mẫu trạng thái bridge. Bridge báo
`LINK_READY`, verified STOP, firmware disarmed và hai bánh 0,0 RPM. Cả
185 mẫu lệnh Navigation quan sát được đều bằng zero. Pi xác minh STOP
và encoder đứng yên lần nữa khi tắt.

| Quan sát trên LAN khi đứng yên | Số mẫu | p50 / p95 / p99 / max (ms) |
| --- | --- | --- |
| Chu kỳ joint state | 184 | 59,99 / 60,27 / 60,40 / 60,87 |
| Chu kỳ odometry | 200 | 59,99 / 60,53 / 62,78 / 67,92 |
| DDS joint state từ Pi đến Laptop | 184 | 0,89 / 1,31 / 3,74 / 8,53 |
| Từ stamp encoder đến publish odometry | 200 | 1,76 / 2,25 / 7,83 / 36,77 |

UART Q ở mẫu trạng thái cuối đo 30,39 ms. Launcher Pi với RPLIDAR báo
`Can not start scan: 80008002`, rồi báo `SL_RESULT_OPERATION_TIMEOUT`
khi thử lại với revision cuối. Mỗi lần bringup đều dừng và xác minh STOP. Lượt đo
đứng yên dùng bridge Pi ở chế độ chỉ đọc encoder để kiểm chứng phần UART
và ROS. Laptop nạp được map `my_home_01` 122 × 247 ô, độ phân giải
0,05 m. Scan, hội tụ AMCL, chạy Goal, độ mượt và sai số đích trên sàn
còn cần nghiệm thu vật lý có người giám sát.

### Vận hành, giao diện và rollback

Ảnh kiểm tra Playwright dùng telemetry fixture ở trạng thái có xác minh STOP.
[Light Mode](acceptance/navigation-continuous/resume-cancel-light.png), [Dark Mode](acceptance/navigation-continuous/resume-cancel-dark.png)

Vận hành theo [ba Terminal trong Quick Start](QUICK_START.md). Pi dùng topic
`/amr/navigation_cmd_vel` cho Navigation. Web tiếp tục cho phép thay Goal
đang chạy hoặc pause sau khi xác minh đích và STOP. Đường cũ trong lúc pause
hiển thị đứt nét, marker và tiến độ tiếp tục lấy từ nhiệm vụ đã nhận.
Thay Goal khi nhiệm vụ đang chạy dùng Web Control. RViz gửi Goal mới khi
Action Server đang rảnh. Task tồn tại trong NavigationTasks trên Laptop.
Restart bridge Pi giữ Goal đang theo dõi ở Laptop và cần xác nhận. Restart
chính NavigationTasks làm mất ROS action handle. Sau khi kiểm tra lại vị trí
và trạng thái STOP, người vận hành cần gửi lại đích.

Điểm quay lại là nhánh local `backup/navigation-before-continuous` tại mỗi
repo. SHA cũ là ESP32_AMR `d549bb5`, my_amr `543488a`, Dashboard `29fbaa7`.
Stop và xác minh RPM 0 trước khi dừng ba Terminal. Trên Pi qua
`./amr-network.sh ssh`, trỏ symlink lại thư mục `amr_uart_navigation-d549bb5`.
Quay lại cả hai đầu của đường Navigation vì hai phiên bản dùng topic khác.

```bash
rollback_dir=$(mktemp -d "$HOME/.amr-nav-rollback.XXXXXX")
ln -s "$HOME/amr_uart_navigation-d549bb5" "$rollback_dir/link"
mv -Tf "$rollback_dir/link" "$HOME/amr_uart_navigation"
rmdir "$rollback_dir"
```

Trên Laptop dùng `git switch backup/navigation-before-continuous` tại từng
checkout sau khi kiểm tra thay đổi riêng, rồi build lại my_amr bằng
`colcon build --symlink-install --packages-select my_amr` và Dashboard bằng
`npm --prefix frontend run build`. Dùng bản đồ theo đường dẫn đang vận hành.

## Navigation ngày 04/12/2026

### Bằng chứng và nguyên nhân

- Log Pi ngày 03/12 ghi `NAVIGATION_FEEDBACK_EXPIRED` lúc 23:18:56.580 với UART Q 33,78 ms và joint gap 59,92 ms. Khoảng 121 ms sau xuất hiện `NAVIGATION_COMMAND_EXPIRED`. Log Laptop kết thúc tuyến `NavigateThroughPoses` lúc 23:18:56.773. Bridge thu hồi epoch để dừng an toàn, gate cũ coi đổi epoch là mất quyền, rồi `block()` và `finish()` trả kết quả terminal và xóa nhiệm vụ. Mock baseline gây mất DDS cũng tái hiện kết quả terminal. Các nhánh ABORTED/CANCELED của native action cũng có thể kết thúc nhiệm vụ khi đang chạy.
- CSV gốc `~/Documents/pbl4-ros2.csv` có 600 mẫu từ 23:21:49.440 đến 23:23:49.240 giờ Việt Nam. Có 232 mẫu lệnh và 12 lần đổi dấu lệnh góc khi bỏ giá trị 0. RPM trái/phải đổi dấu lần lượt 2/3 lần theo cùng cách đếm. Lần command expired 23:22:23.758 nằm trong CSV. Mẫu gần nhất cách 81 ms có hai RPM bằng 0 và ô lệnh trống. Cặp feedback/command expired 23:18:56 nằm trước khoảng thu CSV. Dữ liệu cung cấp pose ước lượng và chưa có Goal đồng bộ hoặc đo ground truth.
- Feasible RPP cũ có thể chuyển một cung khả thi sau giới hạn độ cong sang xoay tại chỗ. Với lệnh 0,042 m/s và 0,14 rad/s, bánh trong khoảng 4,61 RPM. Giữ nguyên cong bằng cách tăng cả hai thành phần cần hơn 0,050 m/s nên nhánh cũ chọn xoay. Bản mới giữ 0,042 m/s và hạ lệnh góc xuống khoảng 0,111 rad/s để bánh trong đạt 5,55 RPM. Mọi lệnh đã sửa được kiểm tra lại với footprint và thời gian chiếu va chạm của RPP. Mock xác nhận ít lần đổi dấu lệnh góc hơn trong ca cung. Nguyên nhân từng lần đảo chiều của lượt robot thật còn cần ghi đồng bộ lệnh, pose, plan và STOP.
- RPP Humble lấy quyết định xoay hướng đích từ carrot. Plugin giờ lấy endpoint thật của path để bắt đầu và giữ pha hướng cuối trong plan hiện hành, dùng `rotateToHeading` và `SimpleGoalChecker` hiện có. Nav2 reset goal checker khi nhận plan mới. Vai trò của replan/costmap và dao động AMCL trong ca hiện trường còn cần đối chiếu thời gian. [RPP Humble](https://github.com/ros-navigation/navigation2/blob/humble/nav2_regulated_pure_pursuit_controller/src/regulated_pure_pursuit_controller.cpp), [Controller Server Humble](https://github.com/ros-navigation/navigation2/blob/humble/nav2_controller/src/controller_server.cpp)

### Đường điều khiển, hệ tọa độ và giới hạn

Dashboard → action công khai `NavigationTasks` → action native `/amr/native/…` → NavFn/Behavior Tree → `FollowPath` và Feasible RPP → `/amr/nav2_cmd_vel` → gate Laptop → `/amr/cmd_vel` → Pi Motor Bridge → UART → ESP32-S3. Action công khai giữ nhiệm vụ và quyền điều khiển, gate kiểm tra DDS stamp và nguồn lệnh, bridge xác minh firmware/encoder và STOP. Watchdog 230 ms và deadline feedback tiếp tục giới hạn chuyển động. Hai mốc auto-hold 1 s và 3 s cũ được bỏ. Vẫn có mốc 3 s kiểm tra acknowledgement hoặc đường phục hồi, 350 ms ổn định feedback và một lần thử native sau khi lỗi vận hành được chẩn đoán. Hết thời gian thử giữ nhiệm vụ ở trạng thái pause. Gián đoạn DDS đủ dài, mất phiên, STOP, E-stop, UART/firmware fault hoặc nguyên nhân chưa rõ yêu cầu Resume. Cấu hình Pi thực tế chưa giám sát E-stop nên phục hồi hiện trường mặc định cần Resume.

`NavigateThroughPoses` giữ API ROS công khai và dùng `FollowWaypoints` native khi chạy qua gate. Node follower dừng khi lỗi và chỉ tăng chỉ số sau khi action con và tác vụ waypoint hoàn thành. Kết quả còn waypoint bỏ lỡ giữ nhiệm vụ. Mỗi điểm bắt buộc dùng cả vị trí và heading. Nhánh launch legacy dùng BT ThroughPoses hiện có với `RemovePassedGoals`. [Waypoint Follower Humble](https://github.com/ros-navigation/navigation2/blob/humble/nav2_waypoint_follower/src/waypoint_follower.cpp)

| Hạng mục | Baseline và bản mới |
| --- | --- |
| Tọa độ | `map → odom → base_link → laser_frame`. ROS +X tiến, +Y trái, yaw dương ngược chiều kim đồng hồ. SVG đảo Y và góc quay. OccupancyGrid áp dụng origin, yaw và resolution trước khi đọc cell. Map `my_home_01` có resolution 0,05 m, origin (-3,17, -7,53, 0). Thử round-trip map → màn hình → map và 0°, +90°, −90°, 180°. Marker Web lấy đúng gốc trục bánh, thân lệch trước 85 mm. URDF để LiDAR ở x=0,085 m, z=0,278 m, yaw 0. |
| Odometry | Bán kính danh nghĩa 0,0435 m, separation 0,300 m, encoder 3960 counts/vòng. Odom tích phân trung điểm với `ds=(dr+dl)/2` và `dyaw=(dr-dl)/0.300`. Giữ hiệu chỉnh dấu hiện có và timestamp đo encoder. |
| AMCL | `update_min_d=0.05`, `update_min_a=0.10`, `transform_tolerance=0.5`. Chưa có chuỗi ground truth hoặc kết quả tải thật để chọn 0,025 m và 0,05 rad. |
| Controller | 20 Hz, 0,050 m/s mặc định, 0,045 m/s qua Dashboard, lookahead 0,30 m, approach 0,030 m/s trên 0,40 m, xoay tối đa 0,25 rad/s. Goal checker stateful với XY 0,12 m và yaw 0,20 rad. Floor 5,55 RPM, trần 14 RPM khi tiến có dự phòng 1 RPM cho trim, trần bánh 15 RPM. |
| Freshness | Gate tick 20 ms và watchdog lệnh 230 ms. Deadline áp dụng đến Pi lấy từ sample gốc, trừ biên đồng hồ 20 ms. Ngưỡng odom/odom TF hiệu dụng 280 ms và LiDAR/localization 500 ms. Gate kiểm tra footprint update local/global 500/900 ms. CSV bổ sung timestamp thu hồi command, feedback STOP, UART Q và joint gap để phân biệt các tầng. |

### Kiểm thử và triển khai

| Ca | Baseline | Bản mới |
| --- | --- | --- |
| Cung đến (0,85 m, 0,45 m), yaw 0 | 25,16 s, 5 lần đổi dấu lệnh góc, sai số TF ước lượng 0,120 m / 0,172 rad | 25,31 s, 3 lần đổi dấu lệnh góc, sai số TF ước lượng 0,117 m / 0,179 rad |
| Cùng ca cung | Đảo chiều bánh trái/phải 1/1, chuyển tiến/xoay 2, STOPPING 3, command/feedback expired 0/0 | Đảo chiều bánh trái/phải 1/1, chuyển tiến/xoay 2, STOPPING 3, command/feedback expired 0/0 |
| Xoay 180° rồi đi vòng vật cản | 82,0 s, đổi bên 1 lần, đảo hướng xoay 0, STOPPING 4 | 77,5 s, đổi bên 0 lần, đảo hướng xoay 1, STOPPING 3. Kết quả các lượt đổi bên dao động theo cập nhật costmap. |
| Lối hẹp mock | Chưa lấy mẫu đối chiếu | Đi 34,61 s, chuyển tiến/xoay 0, đảo chiều hai bánh 0, một STOPPING khi kết thúc |
| Mất feedback giữa A → B → C | Mất DDS trong mock baseline kết thúc tuyến | Giữ chặng B qua khoảng giữ 0,2/0,5/1/3/10 s, tiếp tục cùng action công khai khi an toàn, kết thúc C. Cancel trong hold giữ UART ở STOP. |
| Web và quyền điều khiển | Một Goal mới cần rảnh, STOP kết thúc nhiệm vụ | Mock ROS/WebSocket kiểm tra thay A đang chạy và đang pause, đích sai, yêu cầu liên tiếp, STOP, Resume, Cancel và reconnect. Kết quả cũ được kiểm tra theo attempt/handle. |

Các số sai số trên là ước lượng TF của mock. Số lần chạy mỗi cột ca cung là một. Thời gian pha căn hướng cuối và tỷ lệ thành công trên robot thật cần nhiều lượt có giám sát.

- File đổi trong `ESP32_AMR` gồm `amr_navigation_task.py`, `amr_navigation_velocity.py`, `amr_navigation_link.py` và `amr_navigation_bridge.py`. Baseline `434b3fb`, bản triển khai `d549bb5d06ac881af5eb80f8a4d5e688ebdb6244`.
- File đổi trong `my_amr` gồm `src/feasible_rpp.cpp`, `launch/navigation_servers.launch.py`, `tests/bringup_mock.py` và `tests/ros_web_client.py`. Baseline `2f2b83e`, bản triển khai `543488a63168dfe5da82c1991dcb4de24f3aa670`.
- Dashboard sửa `backend/app/{ros_control,ros_monitor,main}.py`, `NavigationMap.tsx`, `NavigationPage.tsx`, `RosMissionControls.tsx`, `useRosRobot.ts`, `mapGeometry.ts` và test tương ứng. Baseline `3f98482`. Hai nhánh `phase6f1-bringup` phục vụ ESP32_AMR và my_amr, Dashboard dùng `main`.

### Kiểm tra trên Laptop và Pi4

- Laptop build bằng Colcon ở `~/dev_ws/install` và dùng plugin Feasible RPP mới. Dashboard build production và HTTPS cổng 8443 trả health OK với CA hiện có. ROS xác nhận AMCL active, các action công khai và native, map 122 × 247 ở 0,05 m, footprint/TF tĩnh `base_link → laser_frame` tịnh tiến (0,085, 0, 0,278) m. Truy vấn runtime thấy controller 20 Hz, 0,050 m/s, lookahead 0,30 m, XY 0,12 m và yaw 0,20 rad. AMCL đọc 0,05 m, 0,10 rad và transform tolerance 0,50 s.
- Pi `~/amr_uart_navigation` trỏ đến bản `d549bb5`, có đối chiếu SHA-256 các file runtime. UART và firmware 3.3 báo `LINK_READY`, `READ_ONLY`, hai RPM 0, firmware disarmed, `stop_verified=true`. Laptop nhận cùng trạng thái qua DDS và `/odom` báo vận tốc tiến/góc bằng 0. Nhật ký thoát bridge xác nhận STOP. Pi dùng overlay ROS cũ cho các phần Pi giữ nguyên, phần controller C++ chạy trên Laptop.
- Hai lượt bringup trên Tenda với scan mặc định báo RPLIDAR `80008000` và `80008002` rồi thoát. Lượt chẩn đoán Standard báo không hỗ trợ scan mode và cũng thoát. Nguồn `/scan` và chuỗi `map → odom` từ AMCL còn chờ nghiệm thu khi LiDAR phát scan và người vận hành đặt Initial Pose. Thử nghiệm ngày 04/12 ở chế độ chỉ đứng yên.
- Regression tự động bao gồm 135 pytest ESP32_AMR, 20 pytest my_amr, 307 pytest Dashboard backend (1 skip), 35 Playwright dev, 9 production và 4 HTTPS LAN. Mock xác minh Web Manual giữ liên tục hơn 30 s, Keyboard giữ liên tục 30 s, nhả nút, lưu SLAM, từ chối ghi đè và nạp lại map. Các ca Navigation đã chạy gồm đi ngắn, đi 134,9 s, cua, lối hẹp, có vật cản, giữ Route và Goal, ABORTED, hủy native nội bộ, mất DDS, restart Dashboard và E-stop giả lập. UART/firmware fault có test đơn vị riêng.
- Nhiệm vụ thuộc RAM của gate. Khởi động lại riêng Dashboard có thể kết nối lại nhiệm vụ đang pause bằng thao tác rõ ràng của Operator. Khi khởi động lại gate, người vận hành cần đặt Initial Pose và gửi nhiệm vụ mới.

### Nghiệm thu chuyển động có giám sát

1. Ghi Goal X/Y/yaw trong Dashboard và đặt Initial Pose gần đúng. So LiDAR với hai mặt tường vuông góc, kiểm tra hướng marker khớp đầu robot và đo độ trôi TF khi đứng yên trong 30 s.
2. Đánh dấu tâm trục bánh và hướng robot bằng băng dính. Chạy thẳng 1–2 m, đo dịch chuyển tâm trục bằng thước và ghi encoder/odom. Lặp theo hai chiều. Tính bán kính ứng viên từ tỷ lệ quãng đường đo được trên quãng đường odom.
3. Sau bước bán kính, quay tại chỗ một vòng mỗi chiều trên nền bằng. Đánh dấu góc thật theo vạch sàn và so với tổng góc odom đã unwrap. Tính separation ứng viên từ separation hiện tại nhân tỷ lệ góc odom đã cập nhật bán kính trên góc đo được. Đối chiếu encoder tiến cùng dấu, quay hai bánh ngược dấu. Lặp và ghi riêng trái/phải.
4. Chạy lại cùng map, Goal và hướng ở hai bản, ghi đủ CSV và pose thực bằng vạch sàn. Thử hướng 0/90/180°, cung, lối hẹp, vật cản, Home, ba waypoint và STOP. Đồng bộ thời gian trước khi kết luận quan hệ giữa DDS, UART, TF và từng lần đảo dấu. Kiểm tra E-stop có người giám sát trước khi cân nhắc bật auto-recovery vật lý.

### Rollback Navigation

Xác minh STOP rồi dừng ba Terminal. Trên Pi qua `./amr-network.sh ssh`, kiểm tra đích hiện tại của `amr_uart_navigation` và chuyển symlink sang bản đã dùng trước triển khai.

```bash
readlink -f "$HOME/amr_uart_navigation"
rollback_dir=$(mktemp -d "$HOME/.amr-nav-rollback.XXXXXX")
ln -s "$HOME/amr_uart_navigation-manual" "$rollback_dir/link"
mv -Tf "$rollback_dir/link" "$HOME/amr_uart_navigation"
rmdir "$rollback_dir"
```

Trên Laptop, kiểm tra `git status` và lưu các thay đổi riêng trước khi đổi revision.

```bash
git -C "$HOME/amr_phase_v3_work/ESP32_AMR" switch --detach 434b3fb
git -C "$HOME/dev_ws/src/my_amr" switch --detach 2f2b83e
git -C "$HOME/Projects/PBL4_Dashboard" switch --detach 3f98482
source /opt/ros/humble/setup.bash
cd "$HOME/dev_ws"
colcon build --symlink-install --packages-select my_amr
cd "$HOME/Projects/PBL4_Dashboard"
npm --prefix frontend run build
```

Kiểm tra lại bằng [ba Terminal trong Quick Start](QUICK_START.md). Bản đồ, cấu hình riêng, tài khoản và CA dùng đường dẫn ngoài checkout.

## Refactor Manual Control trên robot thật

### Chẩn đoán

Lượt Mapping mới nhất trên Pi, log `~/.ros/log/2026-12-03-06-00-20-*-2483/launch.log`
(06:00 UTC, 13:00 giờ Việt Nam), xác nhận `Stationary-only=False` và các cặp
`NAVIGATION_FEEDBACK_EXPIRED` → `NAVIGATION_COMMAND_EXPIRED`. Các lần
`Q` ghi 30.34–31.53 ms. Log Laptop có joint gap 139–140 ms. Kiểm tra SHA-256
xác nhận bốn file Manual, Bridge, Ground Protocol và Navigation Link trên Pi
trùng mã Laptop trước sửa. Log hiện trường dùng nhãn feedback chung nên chưa
xác định được nhánh nào hết hạn trong từng sự kiện.

Đường cũ gửi `min(LiDAR deadline, thời điểm giữ nút + 150 ms)` như deadline
feedback của Nav2. Lần bấm Web đi qua timer backend 50 ms, selector 40 ms và
chu kỳ Pi 60 ms. Pi trừ biên đồng hồ 20 ms và kiểm tra lại sau UART `Q`.
Khi bắt đầu còn có `ARM_CONT` và một lần `Q` nữa trước `V`. Mock chạy mã
cũ với `Q` 30–31 ms và jitter DDS tái hiện hai mã lỗi và dừng giữa lượt
giữ. Khi link quá hạn, epoch đổi và selector bỏ lượt giữ đang chờ.

### Đường truyền và ROS graph

| | Đường điều khiển |
| --- | --- |
| Trước | Keyboard hoặc Web → `/amr/manual_intent` → selector Manual kiểm tra scan và gộp deadline → `/amr/cmd_vel` với epoch, token và deadline → Pi dùng tiếp nhận kiểu Nav2 → UART → ESP32 |
| Sau | Keyboard qua `/amr/manual_intent` hoặc Web qua `/amr/manual_web_intent` → một selector chọn nguồn Laptop → `/amr/manual_cmd_vel` dùng `TwistStamped` → Pi kiểm tra scan và vận tốc → UART → ESP32 |

| Vai trò | Node trước | Node sau |
| --- | --- | --- |
| Nguồn lệnh đã chọn | `amr_manual_keyboard` hoặc `pbl4_web_monitor` cùng một topic | Hai topic nguồn riêng, chọn bằng `web_control` ở Laptop. Web có thể giám sát trong phiên Keyboard. |
| Selector | `amr_navigation_velocity` chạy Manual | `amr_manual_velocity` |
| Lấy GID của mẫu DDS trên Humble | `amr_manual_intent_reader` và `amr_motor_velocity_reader` | Hai reader giữ nhiệm vụ xác định publisher của chính mẫu đọc |
| UART trên Pi | `amr_serial_bridge` | `amr_serial_bridge`, dùng nhánh tiếp nhận Manual riêng |
| Phản hồi | `/scan`, `/amr_bridge/status`, `/amr/navigation_state` | Pi đọc `/scan` và TF tĩnh của laser, Laptop vẫn xuất trạng thái Mapping qua cùng topic báo cáo |

Đường mới dùng một dấu thời gian cho mỗi lần chủ động nhấn. Các mẫu
`TwistStamped` của cùng lần nhấn giữ marker đó và timestamp gốc riêng
của từng mẫu. Manual bỏ epoch cấp lại từ Pi, token ngẫu nhiên theo lượt giữ,
bản tin neutral đầu epoch và deadline feedback ghép. Selector chỉ chuyển
mẫu mới từ nguồn đã chọn, giữ kiểm tra 150 ms ở đầu vào. Pi dùng deadman
230 ms hiện có, đọc lại DDS trước `V`, kiểm tra tuổi scan Pi 500 ms riêng
và kiểm tra vùng quét theo hướng. Nếu mất input, DDS hoặc vùng an toàn, cùng
marker cũ không được cấp chuyển động lại. Pi cần STOP đo được và lượt nhấn mới.

Lệnh tiến/lùi kiểm tra nửa vùng quét đang tiến vào. Xoay tại chỗ cần các
góc có giao với vùng quay của thân xe. Vùng chuyển động có dữ liệu chưa đủ
hoặc có vật cản thì bị chặn. Giữ footprint 0.28 m, phần quét thêm 0.10 m,
giới hạn vận tốc, RPM, ramp, UART STOP, encoder và firmware watchdog.
Pi kiểm tra đúng một DDS writer có tên mong đợi và GID của mẫu. Selector
kiểm tra nguồn Web/Keyboard nằm cùng Laptop. Đây là phân quyền publisher
trong LAN tin cậy. Tiếp điểm E-stop về GPIO được kiểm thử trong mock, dây
E-stop vật lý sử dụng cấu hình robot hiện có.

Manual hoạt động cùng SLAM và odometry với các node hiện hữu. AMCL, Goal,
Waypoint, localization và quy trình resume thuộc đường Nav2.
`/amr/cmd_vel` và logic điều hướng hiện hành vẫn phục vụ Nav2. Cách bố trí
một đường vận tốc cho mỗi nguồn và một điểm chọn nguồn theo hướng triển khai
teleop ROS 2. [Articulated Robotics Teleoperation](https://articulatedrobotics.xyz/tutorials/mobile-robot/applications/teleop/)

### Kết quả ngày 03/12/2026

| Kiểm thử | Kết quả |
| --- | --- |
| UART PTY + LiDAR + DDS | `Q` 30–31 ms, LiDAR mỗi 129 ms, jitter phát DDS 2–12 ms và Pi có lượt trễ lịch để tạo khoảng 136 ms giữa cập nhật. |
| Keyboard Tk thật trên X11 cô lập | W giữ **31.35 s**, 524 lệnh UART `V`, khoảng cách lớn nhất **136.5 ms**. Đã chạy W/A/S/D và kiểm tra thả phím, mất focus. |
| WebSocket xác thực | **31.47 s** liên tục có UART `V`. Kiểm tra bốn hướng, chọn tốc độ khi STOP, thả rồi nhấn lại, mất kết nối và vật cản. Giữ tiếp input cũ khi vật cản biến mất vẫn đứng yên. |
| Bảo vệ Manual | Các bài kiểm tra Bridge kiểm tra writer khác, lệnh quá tuổi, hết hạn scan, hết hạn lệnh, đổi hướng khi đang giữ, vùng mù phía sau và E-stop giả lập. Mock chặn riêng DDS Manual khi người lái vẫn giữ nút. Pi STOP theo watchdog và giữ STOP khi DDS trở lại với lượt giữ cũ. |
| Nav2 | 10 Goal native thành công, FollowWaypoints ba điểm và STOP trên PTY. Bản đồ do SLAM mock lưu được nạp vào Nav2. |
| Regression | 135 test ESP32/Bridge, 20 test ROS bringup và 305 test backend Dashboard pass. |
| Deploy | Đã build ROS Laptop và Pi, build frontend và đối chiếu SHA-256 các file Manual/Bridge. Launcher dùng overlay `install-navigation-manual` và control directory `amr_uart_navigation-manual` trên Pi. |
| Robot thật trên VNPT | `READ_ONLY`, scan 1080 tia, map 111 × 232, UART `Q` 30.91 ms và RPM gửi `[0, 0]`. Graph có publisher/reader của `/amr/manual_web_intent` và `/amr/manual_cmd_vel`. Tính vùng quét trên 16 bản scan khi đứng yên đều đủ dữ liệu cho tiến, lùi và xoay. Dashboard HTTPS trả health Real ROS 2. Pi in `Final STOP and stationary feedback verified` lúc tắt. |
| Cần nghiệm thu trực tiếp | Bánh quay thực tế, thả nút và E-stop khi có tải, rồi chạy bốn hướng dưới sàn có người giám sát. |

Backup của lượt Manual tại `~/amr-backups/manual-control-pdL4Xh`. Hai đích
rollback trên Pi là `~/robot_ws/install-navigation-recovery` và
`~/amr_uart_navigation-recovery`. Chuyển hai symlink cùng nhau sau khi
đã xác minh STOP. Xem [ba lệnh Mapping](QUICK_START.md#3-ba-terminal-chính--mapping)
để nghiệm thu.

## Kết quả ngày 03/12/2026 (giờ Việt Nam)

| Phạm vi | Kết quả |
| --- | --- |
| Đổi địa chỉ, LAN cô lập | **PASS.** Hai Linux network namespace nối qua veth, không có default route. Laptop/Pi mô phỏng đổi từ `192.168.201.20` và `192.168.201.30` sang `10.36.4.20` và `10.36.4.30`. Fast DDS domain 42 nhận dữ liệu ở cả hai chiều tại mỗi subnet. Cùng bản build và cấu hình `auto` được dùng ở hai lượt. |
| HTTPS offline, địa chỉ mới | **PASS.** Caddy phục vụ hai IP thử với chứng chỉ có SAN tương ứng. Client xác minh bằng bản sao của CA đang dùng từ Laptop. Đã kiểm tra login, cookie phiên, WSS, Host sai và assets cùng origin trên cả hai IP. Tài khoản thử dùng lại từ cùng một file qua hai lượt. Kết quả backend kiểm tra riêng việc giữ SQLite và JSON qua restart. |
| Đồng bộ giờ offline | **PASS trong LAN cô lập.** Chrony client chọn Laptop làm nguồn `^*`, báo `Leap status: Normal` và last offset khoảng `+0.0027 ms`. Hai tiến trình kiểm thử không điều chỉnh đồng hồ Laptop. Trên VNPT, phép đo SSH Pi–Laptop sau cập nhật cấu hình có khoảng lệch `+2.32` đến `+5.31 ms`, trong ngưỡng `±20 ms`. |
| Robot thật trên VNPT, đứng yên | **PASS.** SSH qua `robot1.local`, LiDAR Sensitivity có `/scan` với 1080 beam và `range_max=12 m`. Đã đọc `/odom`, TF `map → odom`, `/map` và `/amr_bridge/status`. Graph tại Pi và Laptop thấy command topics. Node Laptop publish và Motor Bridge Pi subscribe `/amr/cmd_vel` với lifespan 230 ms. Bridge chạy `READ_ONLY`, báo RPM 0 và xác minh STOP khi tắt cả hai chế độ. |
| Lưu, nạp và AMCL trên VNPT | **PASS đứng yên.** SLAM tạo bản đồ 111 × 232 ở độ phân giải 0.05 m, lưu thành YAML/PNG trong thư mục tạm và nạp qua Map Server. AMCL nhận Initial Pose và publish pose trong frame `map`. Graph quảng bá `NavigateToPose`, `NavigateThroughPoses` và `FollowWaypoints`. Kiểm tra graph và định vị không gửi Goal chuyển động. |
| Dashboard Real Robot trên VNPT | **PASS.** Bản chạy chính mở trên `https://192.168.1.9:8443` bằng CA đang dùng. Một bản staging HTTPS dùng tài khoản thử Observer nhận scan và STOP qua `/ws/ros`, đọc occupancy grid thật và tải CSV có dòng dữ liệu. File tài khoản, cấu hình robot, SQLite và CA của bản chính trùng từng byte với backup. `integrity_check` của SQLite trả về `ok`. |
| Dữ liệu từ trình duyệt | **PASS trên Playwright.** Export/import qua hai origin khác nhau bằng cùng tài khoản. Bản đồ thứ hai không hiển thị waypoint của bản đồ thứ nhất. Import giữ các mục đã có ở nơi nhận. Các bài kiểm thử desktop, mobile viewport và hai theme chạy bằng trình duyệt. |
| Regression | `my_amr`: **20 test**. `ESP32_AMR`: **130 test**. Dashboard: build production thành công, **305 pytest backend** (gồm HTTPS/WSS trên interface private), **34 Playwright dev** và **9 Playwright production**. Backend báo cảnh báo AnyIO hiện có. Vite dev có `ECONNRESET` trong các lượt đóng socket kiểm thử, 34 test dev đều pass. |
| Tenda thật, điện thoại thật và chuyển động có tải | **CHƯA NGHIỆM THU.** Lần đổi router, độ phủ Wi-Fi/multicast thực tế, truy cập từ điện thoại, Manual có tải, Goal và waypoint có tải cần thử với người giám sát. Luồng camera CSI Dashboard hiện ở trạng thái placeholder. |

## Rà soát ba repository và runtime

| Nơi kiểm tra | Kết quả và cách vận hành mới |
| --- | --- |
| `my_amr` (`0e8b040` trước thay đổi tài liệu) | `config/bringup.yaml` chứa default `192.168.1.11` và `192.168.1.9` cho lệnh `ros2 launch` trực tiếp. Launcher vận hành truyền `pi:=`, `laptop:=` và `public_domain:=` vào overlay đang cài, dùng cấu hình LAN. Đã kiểm tra overlay Laptop và Pi. [Repository ROS 2](https://github.com/lolrrphagame/my_amr/tree/phase6f1-bringup) |
| `ESP32_AMR` (`9c06dd2` ở Laptop) | Không tìm thấy IP VNPT cố định trong code vận hành được theo dõi. Bridge và Keyboard lấy DDS từ môi trường ROS. Đã đối chiếu SHA-256 file Bridge chạy trên Pi với bản Laptop. Patch Keyboard có sẵn được giữ trong workspace và sao lưu riêng. [Repository ESP32](https://github.com/lolrrphagame/ESP32_AMR/tree/phase6f1-bringup) |
| Dashboard (`bba5602` trước thay đổi) | Cấu hình riêng trước đây ép IP, Host và Origin cũ. `LAN_HOST=auto` và `LAN_BIND_IP=auto` dùng IPv4 từ interface đã chọn. Caddy chỉ bind địa chỉ private đó, backend chỉ bind loopback, Host/Origin khớp chính xác URL. Dashboard sử dụng API và WebSocket cùng origin và tài nguyên production đi kèm bản build. [Repository Dashboard](https://github.com/lolrrphagame/RobotAMR_WebDashboard/tree/main) |
| Fast DDS | Không tìm thấy XML Fast DDS gắn IP cũ trong cấu hình đã khảo sát. Launcher tạo profile UDPv4 theo địa chỉ từng máy, giữ loopback, dùng discovery multicast và chọn profile qua `FASTRTPS_DEFAULT_PROFILES_FILE`. DDS Dashboard/ROS không kế thừa Discovery Server cũ từ shell. Các kiểm tra freshness, quyền điều khiển và watchdog được thực thi bởi stack đang triển khai. [Fast DDS 2.6 cho ROS 2](https://fast-dds.docs.eprosima.com/en/2.6.x/fastdds/ros2/ros2_configure.html) |

`~/.config/pbl4/lan.env` trên Laptop đã chuyển sang `auto`, chọn `wlp4s0` và
`wlan0`, ưu tiên `robot1.local`, dùng `192.168.1.11` làm fallback của mạng hiện
tại và giữ domain 42. Launcher Pi chạy profile tạm qua SSH, dùng overlay
`~/robot_ws/install-navigation` và control directory `~/amr_uart_navigation`.
Router, netplan, Wi-Fi và firewall giữ cấu hình hiện có.

Home và waypoint Real Robot giữ trong `localStorage` theo username và định
danh của đường dẫn map YAML trên Laptop. **Browser backup** chuyển những mục
này và theme qua file JSON. Mục legacy trước khi có map ID chỉ được dùng với
map Home gốc. Lệnh lưu map yêu cầu tên mới. Danh sách map lấy từ file map trên
Laptop và lựa chọn map nằm ở launch argument. Mission, Home và waypoint của
Simulation dùng persistence backend. Trạng thái nhiệm vụ ROS đang chạy và
buffer telemetry thuộc phiên runtime. Xuất CSV trước khi dừng nếu cần lưu
dữ liệu đo của phiên.

## Backup và phục hồi

Backup riêng tại `~/amr-backups/network-portability-pJiqgU`. Archive
`laptop-runtime.tgz` chứa `lan.env` trước cập nhật, accounts, Caddy CA,
SQLite/JSON, map và các file install Laptop. `pi-deployed-overlay-control.tgz`
lưu nội dung overlay và control directory dùng trên Pi. Các file `.head`
và `.patch` ghi revision và diff trước thay đổi. Thư mục backup chứa dữ liệu
riêng và khóa CA, chỉ dùng ở máy triển khai.

Để quay lại cấu hình mạng cũ, thực hiện STOP và tắt ba Terminal trước. Phục
hồi riêng `lan.env` từ archive sau khi lưu bản đang dùng. Các map, accounts,
SQLite và CA hiện hành tiếp tục dùng các đường dẫn đang cấu hình. Đối với
Tenda, thực hiện quy trình STOP, đổi LAN, kiểm tra giờ, Mapping và chạy
Navigation trong [Quick Start](QUICK_START.md).
