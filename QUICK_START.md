# PBL4 AMR · Chuyển sang LAN Tenda và chạy offline

Thực hiện trên Laptop. Ba Terminal chính đều mở tại `~/Projects/PBL4_Dashboard`.
Launcher dùng bản ROS 2 Humble và frontend production đã cài. Đổi IP chỉ cần
cập nhật `~/.config/pbl4/lan.env` khi cần và khởi động lại.

## 1. STOP trước khi chuyển mạng

Nếu dùng địa chỉ Dashboard mới hoặc đổi trình duyệt, đăng nhập tại địa chỉ cũ
và chọn **Settings → Browser backup → Export browser backup**. Lưu JSON từ
từng trình duyệt có Home/waypoint cần chuyển. Có thể làm bước này khi Pi đang
tắt, miễn là Dashboard cũ còn truy cập được.
Nếu đã đổi mạng trước khi export, quay lại LAN cũ và mở đúng URL cũ trong
trình duyệt đã lưu dữ liệu để lấy file backup.

Nhả điều khiển Manual hoặc nhấn **Request STOP** trong Dashboard/RViz, chờ
Bridge xác nhận STOP và kiểm tra bánh đứng yên. Đóng Keyboard Teleop nếu đang
dùng. Nhấn Ctrl+C ở Terminal 3, Terminal 2 rồi Terminal 1. Chờ Pi in
`Final STOP and stationary feedback verified` trước khi tắt Pi hoặc chuyển Wi-Fi.

## 2. Kết nối Tenda và kiểm tra địa chỉ

Kết nối Pi, Laptop và điện thoại vào cùng LAN Tenda. Xem IPv4 Laptop bằng
`ip -4 -br addr`. Trên Pi dùng cùng lệnh, hoặc xem danh sách DHCP của Tenda.
Thử với cổng WAN của Tenda rút ra để xác nhận đường mạng thực tế.

```bash
cd ~/Projects/PBL4_Dashboard
./amr-network.sh check
```

Nếu check thành công, dùng luôn cấu hình hiện tại. Nếu cần, sửa đúng file sau.

```bash
nano ~/.config/pbl4/lan.env
```

| Khóa | Giá trị mặc định gợi ý | Khi chuyển mạng |
| --- | --- | --- |
| `LAN_HOST` | `auto` | Dùng IPv4 Laptop làm địa chỉ HTTPS. Có thể đặt hostname nếu Laptop và điện thoại đều phân giải đúng tới Laptop. |
| `LAN_BIND_IP` | `auto` | Lấy IPv4 của `DDS_LAPTOP_INTERFACE`. Có thể đặt IPv4 Laptop nếu muốn chọn thủ công. |
| `DDS_LAPTOP_INTERFACE` | `wlp4s0` | Đổi khi dùng card mạng/cổng Ethernet khác. Chọn đích danh interface để chạy cả khi LAN không có default route. |
| `PI_HOSTNAME` | `robot1.local` | Ưu tiên mDNS nếu phân giải duy nhất trên LAN. Đặt rỗng để buộc dùng `PI_IP`. |
| `PI_IP` | IPv4 của Pi | Cập nhật theo bảng DHCP nếu mDNS không hoạt động. |
| `DDS_PI_INTERFACE` | `wlan0` | Đổi khi Pi chuyển sang Ethernet. `auto` dùng interface có địa chỉ Pi đã chọn. |
| `ROS_DOMAIN_ID` | `42` | Dùng cùng domain cho Pi, Laptop, Dashboard và công cụ dòng lệnh. |
| `HTTPS_PORT` | `8443` | Cổng Dashboard trên Laptop. |

Khi nâng cấp từ cấu hình cũ, bỏ hai dòng tĩnh `ALLOWED_HOSTS` và
`ALLOWED_ORIGINS` để chúng được suy ra từ URL. Giữ `LAN_STATE_DIR`,
`ACCOUNT_STORE_PATH`, các đường dẫn dữ liệu và `TLS_MODE=internal` đã triển khai.
Caddy dùng CA hiện tại để cấp chứng chỉ có SAN của IPv4/hostname mới. Điện
thoại đã tin CA này có thể dùng URL mới sau khi đăng nhập lại. Điện thoại mới
cần cài chứng chỉ công khai `root.crt` ở đường dẫn Terminal 3 in ra.

SSH dùng khóa máy đã biết của `robot1.local`, kể cả khi kết nối bằng `PI_IP`.
Nếu Laptop mới chưa lưu khóa, đối chiếu fingerprint với
`ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` trên console Pi rồi xác nhận
trong phiên SSH đầu tiên. `./amr-network.sh ssh` mở phiên SSH bằng cấu hình chung.

### Đồng bộ giờ qua LAN khi rút WAN

Giữ ngày giờ Laptop đúng với giờ thực. Nếu kết quả `check` cho thấy đồng hồ
lệch, hoặc cần giữ đồng bộ suốt buổi diễn offline, dùng Chrony đã cài sẵn. Sau
khi dừng robot, chọn Laptop làm nguồn giờ LAN. Dùng hai IPv4 được `check` in ra.

```bash
# Laptop. Thay PI_IPV4 bằng địa chỉ Pi vừa xác định.
sudo chronyc local stratum 8
sudo chronyc allow PI_IPV4/32
```

```bash
# Trong phiên ./amr-network.sh ssh. Thay LAPTOP_IPV4 bằng địa chỉ Laptop.
sudo chronyc add server LAPTOP_IPV4 iburst prefer
sudo chronyc burst 4/4
chronyc -n sources
chronyc waitsync 30 0.010
```

Chờ Pi liệt kê nguồn Laptop với `^*`. Chạy lại `./amr-network.sh check` trên
Laptop và chờ kết quả đo lệch nằm trong ±20 ms. Nếu địa chỉ Laptop đã khai báo
trong Chrony phiên trước, kiểm tra `sources` để dùng nguồn hiện có. Sau buổi
diễn có thể gỡ cấu hình runtime bằng `sudo chronyc delete LAPTOP_IPV4` trên Pi,
`sudo chronyc deny PI_IPV4/32` và `sudo chronyc local off` trên Laptop. Làm lại
sau khi reboot nếu cần chạy offline. Các lệnh này dùng Chrony qua UDP/123 trên
LAN và không ghi file cấu hình hệ thống.
[Chrony 4.2](https://chrony-project.org/doc/4.2/chrony.conf.html)

## 3. Ba Terminal chính · Mapping

Mở cả ba Terminal trên Laptop. Terminal 1 tự SSH vào Pi. Khi kiểm tra đứng
yên, thay `manual_motion:=true` bằng `stationary_only:=true` ở Terminal 1 và
2. Chỉ chạy Manual có công suất sau khi đã nghiệm thu chuyển động với người
giám sát và người vận hành đứng cạnh công tắc nguồn tổng. Robot không có
E-stop vật lý độc lập; công tắc tổng đồng thời ngắt động cơ, Pi và ESP32.

```bash
# Terminal 1. Đợi LiDAR Sensitivity và UART startup complete.
cd ~/Projects/PBL4_Dashboard
./amr-network.sh pi mapping manual_motion:=true
```

```bash
# Terminal 2. Bản đồ SLAM và Web Manual.
cd ~/Projects/PBL4_Dashboard
./amr-network.sh laptop mapping manual_motion:=true web_control:=true rviz:=false
```

```bash
# Terminal 3. Dashboard HTTPS.
cd ~/Projects/PBL4_Dashboard
./start-dashboard-ros.sh
```

Mở URL `PBL4 HTTPS LAN dashboard` từ Terminal 3 trên Laptop hoặc điện thoại.
Đăng nhập Operator hiện có. Nếu cần, chọn **Settings → Browser backup → Import
browser backup** và chọn file đã lưu bằng cùng tài khoản. Import giữ dữ liệu
đã có cho từng map ở nơi nhận. Mỗi map khác tên có bộ Home/waypoint riêng.
Để dùng lại dữ liệu cũ, giữ nguyên file YAML ở đường dẫn đã dùng và file ảnh
đi kèm. Dùng tên mới khi quét bản đồ khác.

Trong **Navigation**, chờ bản đồ và scan cập nhật và các nút hướng trong
**Manual control** được bật. Dùng hold-to-drive để quét phòng. Nhả điều khiển,
chờ STOP đã xác minh, sau đó mở
một Terminal ngắn hạn để lưu map với tên mới. Nếu muốn giữ đúng ba Terminal,
dùng lệnh lưu ở Terminal 3 sau khi dừng riêng Dashboard bằng Ctrl+C.

Nếu Pi báo `MANUAL_PATH_BLOCKED` hoặc mất dữ liệu, nhả nút và chờ STOP.
Sau khi vùng di chuyển thông thoáng và hệ thống sẵn sàng, nhấn lại để chạy.

```bash
cd ~/Projects/PBL4_Dashboard
./amr-network.sh ros -- ros2 run my_amr amr_save_map tenda_phong_bao_ve
```

Kết quả in đường dẫn `~/dev_ws/maps/tenda_phong_bao_ve.yaml`. Giữ cả file YAML
và ảnh bản đồ. Lệnh lưu chỉ thành công khi SLAM đang chạy và Bridge xác nhận STOP.

## 4. Nạp map và chạy Navigation

Sau khi lưu và xác minh STOP, dừng Terminal 2 rồi Terminal 1. Có thể giữ
Terminal 3 chạy. Khởi động lại 1 rồi 2 với map vừa lưu.

```bash
# Terminal 1
./amr-network.sh pi navigation
```

```bash
# Terminal 2
./amr-network.sh laptop navigation web_control:=true rviz:=false \
  map:="$HOME/dev_ws/maps/my_home_01.yaml"
```

Mở Dashboard bằng `./start-dashboard-ros.sh` ở Terminal 3. Để dùng map khác,
truyền đường dẫn YAML của map đó vào Terminal 2. Đặt **Initial Pose** gần đúng
vị trí và hướng robot, kiểm tra scan khớp map, rồi chờ **READY**. Chọn
**Destination**, **Heading** và chạy một Goal ngắn có người giám sát.

- **Recovering – mission retained** giữ Goal và tiến độ trong lúc Nav2 chờ
  feedback hoặc lập đường lại. Robot tự tiếp tục khi đã xác minh STOP,
  dữ liệu hợp lệ và vẫn cùng phiên Pi, ESP32 và nguồn điều khiển.
  Đường trước đó được vẽ nét đứt.
- Khi một Goal native đang thực thi, status Bridge đến Laptop trễ không tự
  tạo STOP nếu writer, phiên bridge và firmware boot ID đã được xác minh.
  Pi/ESP32 tiếp tục kiểm command 230 ms, watchdog, encoder và lỗi cục bộ.
  Goal mới hoặc tiếp tục sau hold vẫn cần status hiện tại trong biên 3,5 s;
  session mới hoặc fault thật vẫn cần xử lý/xác nhận theo trạng thái an toàn.
  Xem `bridge_status_age_ms`, `loop_interval_ms` và `loop_duration_ms` trong
  Diagnostics → Motion Analysis để đối chiếu telemetry ngoài robot.
- **Paused – operator confirmation required** giữ nhiệm vụ khi cần xác nhận.
  Sau khi xử lý nguyên nhân và thấy STOP đã xác minh, nhấn **Resume mission**.
  **Resume queued** cho biết đã nhận xác nhận và hiển thị điều kiện còn thiếu.
  Sau khi bật lại công tắc nguồn tổng hoặc khởi động lại bridge, kiểm
  tra ROS, scan, Initial Pose và STOP trước khi xác nhận. Công tắc
  tổng tắt nguồn động cơ, Pi và ESP32. Nếu khởi động lại tiến trình quản lý
  nhiệm vụ trên Laptop, gửi lại Goal.
- **Waiting for safe path** cho biết Nav2 chưa tìm được đường tiếp tục.
- **Request STOP** giữ nhiệm vụ ở trạng thái tạm dừng. **Cancel mission** kết
  thúc nhiệm vụ. **Replace goal**, **Run route** hoặc **Go Home** gửi đích mới
  từ phiên Operator đang giữ quyền. Dashboard kiểm tra đích và chờ STOP trước
  khi gửi nhiệm vụ thay thế.
- Tuyến đi theo thứ tự waypoint và tiếp tục từ điểm chưa được Nav2 xác nhận.
  Home và các waypoint đã lưu thuộc tài khoản và map hiện tại.
- Tải CSV tại **Diagnostics → Motion Analysis** trước khi tắt Dashboard nếu
  cần giữ dữ liệu của phiên.

Khi kiểm tra phần mềm với robot đứng yên, thêm `stationary_only:=true` vào cả
Terminal 1 và Terminal 2. [Kiểm tra và rollback Navigation](MASTER_ACCEPTANCE.md#tự-tiếp-tục-trên-robot-dùng-công-tắc-nguồn-tổng).

### Tốc độ Web

Trong **Settings → Motion Control & Speed Limits**, Operator chỉnh tốc độ
tiến và xoay của mode đang chạy khi verified STOP, không giữ Manual và
không có tác vụ đang hoạt động. Chọn **Apply speeds** và kiểm tra dòng
**Confirmed**. Navigation đọc lại cả hai tham số Nav2. **Restore defaults**
đặt Manual về 0,045 m/s và 0,25 rad/s, hoặc Navigation về 0,050 m/s và
0,25 rad/s. Các mức runtime hỗ trợ là 0,045/0,050 m/s và 0,20/0,25 rad/s.
Dashboard lưu cấu hình đã xác nhận trong `ros-speeds.json` cạnh file
`ROBOT_CONFIG_PATH` và áp dụng lại sau restart khi đủ điều kiện.

## RViz/Keyboard dự phòng và kiểm tra DDS

Để dùng RViz, bỏ `web_control:=true rviz:=false` ở Terminal 2. Với Mapping hoặc
Teleop, mở thêm Terminal cho bàn phím. Chỉ có một nguồn điều khiển đang giữ quyền.

```bash
./amr-network.sh ros -- python3 ~/amr_phase_v3_work/ESP32_AMR/tools/amr_manual_keyboard.py --speed 0.045
```

Nếu nghi ngờ discovery, dùng các lệnh đọc dưới đây từ Laptop. Có thể dùng
`--no-daemon` cho các lệnh hỗ trợ tùy chọn đó để xem graph mới của mạng hiện tại.

```bash
./amr-network.sh ros -- ros2 topic list --no-daemon
./amr-network.sh ros -- ros2 topic echo /scan --once --field range_max
./amr-network.sh ros -- ros2 topic echo /odom --once
./amr-network.sh ros -- ros2 topic echo /tf --once
./amr-network.sh ros -- ros2 topic echo /map --once --qos-durability transient_local --field info
./amr-network.sh ros -- ros2 topic info /amr/navigation_cmd_vel --verbose --no-daemon
./amr-network.sh ros -- ros2 daemon stop
./amr-network.sh ros -- ros2 action list -t
```

Chờ `/scan` từ Pi, `/odom`, `/tf`, `/map` và `/amr_bridge/status`. Kiểm tra hai
đầu `/amr/navigation_cmd_vel`. Trong Navigation kiểm tra `/navigate_to_pose`,
`/navigate_through_poses` và `/follow_waypoints`. Nếu SSH chạy nhưng DDS thiếu,
đối chiếu domain, interface và các địa chỉ do launcher in. Tenda cần cho
phép thiết bị trong cùng LAN trao đổi với nhau, gồm multicast DDS.

Xem [kết quả nghiệm thu và giới hạn](MASTER_ACCEPTANCE.md).
