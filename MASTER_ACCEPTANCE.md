# PBL4 AMR · Nghiệm thu cấu hình mạng và vận hành offline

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
