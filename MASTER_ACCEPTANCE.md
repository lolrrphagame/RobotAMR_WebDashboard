# PBL4 AMR · Nghiệm thu cấu hình mạng và vận hành offline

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
