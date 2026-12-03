# PBL4 AMR · Nghiệm thu cấu hình mạng và vận hành offline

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
