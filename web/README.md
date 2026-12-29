# 2026-11-30

## R1-7a 控制台 1.1.0 · 现场"只有 J1/J2 能动"问题定位与交付

### 根因（已证实）
- **不是控制逻辑，是半双工 RS485 总线的报文间隔**。官方 `arm_motor_bus.cpp` 每发一帧只 `sleep_for(200µs)`，6 Mbaud 下一帧回包约 533 µs，从第 3 帧起就撞在上一帧回包上 → 电机收不到 → 只有排最前面的 J1/J2 进 FOC。
- **铁证**：把发送循环改成倒序（7→0），结果变成"只有 J7 能进 mode=1" —— 谁第一个发谁活。
- 扫参结论：`gap=600µs + rate=100Hz` → 臂 7/7 + 夹爪 1/1 + CRC 0；`gap=800µs` 也行；`gap≥1000µs` 夹爪进不去。默认取 800µs + 100Hz。

### 修法（已交付）
- 新增 `src/arm_motor_bus_local.cpp`（官方副本，唯一改动包间隔 200µs → 800µs，可用 `--bus-gap` / `R1_7A_BUS_GAP_US` 覆盖 200~20000）。
- `CMakeLists.txt` 改用它，不再链官方 `arm_motor_bus.cpp`。
- `--rate` 默认 200 → 100。
- 新增 `POST /api/diag`：逐关节 `mode/to/err/fb/q/qcmd/target`。**只接受 POST**，GET 返回 not found。
- `ProbeResult` 增 `focCount` + `gripMode`；连接/使能/清故障三条路径统一走 `enableBus()`（第一轮不 clear，第二轮 unlockBus=clear+250ms，第三轮 clear+700ms）。
- 修 bug：`actionConnect()` 里 `refreshFromBus()` 在 `grip.present` 判定之前调用，导致连接响应里夹爪 `foc` 恒为 0、前端误报"夹爪未使能"。改用 `pr.gripMode`。
- 退出（Ctrl-C/SIGTERM）先发 stop 再退出。

### 真机验证结论（2026-11-30）
| 项 | 官方 SDK `test_arm_lowlevel` | 控制台 1.1.0 |
|---|---|---|
| 8 路使能 | 先 `--clear` 再 `--zero-torque --rate 100` → 8/8 mode=1 to=0 | 点「连接真机」→ `/api/diag` 8/8 mode=1（夹爪 foc=1）|
| 关节运动 | 7 关节按 `--q` 目标移动 | 逐关节 jog +3° 均有响应 |
| 夹爪行程 | 0.005/0.044/0.020 m 精确 | open 0.0440 / close 0.0008 / 0.0300 / 0.0099 m 精确 |
| CRC | 0 | 0 |

- **J4(索引3) 与 J7(索引6) 顶到 2.5~2.8 N·m 仍差几度不到位**；官方 SDK 在同两关节顶到 4.9/4.1 N·m 也是同样表现 → **机械受阻**（顶台面/硬限位/负载），不是软件。已写入交付说明待现场确认。

### 排障经验（重要，下次别再踩）
- 读状态要取**运行中**的状态块，不要取 `--stop` 之后那段（那段恒为 `mode=0 to=0`，会误判成"TX 全失效"）。
- `wsl.exe -d Ubuntu-22.04 -- bash -lc 'for t in ...; do ...; done'` 变量不展开；脚本要写到 `C:\Users\user\AppData\Local\Temp\*.sh` 再用 `bash /mnt/c/...` 执行。
- Git Bash 会把 `/mnt/c/...` 参数改写成 `C:/Program Files/...`；整条放进 `-lc '...'` 单引号里才不被改写。
- 源码在 `unitree\...\Dex1-1\r1_7a_web_console-1.1.0`，不要在 `D:\robotics\r1_7a_web_console-1.1.0`（旧解压副本）里编译。
- WSL/Windows mtime 偏移会让 make 跳过重编，改完源码一律 `rm -rf build`。
- Windows 侧没有 `zip` 命令；用 Python `zipfile` 打包，且**必须设置 external_attr 的 0755**，否则解压后脚本没有执行权限。

### 交付物
- `D:\robotics\r1_7a_web_console-1.1.0.zip`（27 文件，含 `src/arm_motor_bus_local.cpp`，权限已保留）
- `D:\robotics\r1_7a_web_console_guide.html`（新增"2026-11-30 现场问题修复"红框 + 4 条新排障 + `--bus-gap` 参数）
- `D:\robotics\unitree\r1_7a_project\Dex1-1\` 下同步了 zip / guide.html / guide.md / README-交付说明.md
- 干净目录复验：`tools/selftest.sh` 30/30、真机 8/8、`rm -rf build && R1_7A_SDK_DIR=... ./build.sh` 重建通过

---

## 追加（同日）：夹爪「轻柔抓取后松不开」

**现象**：点「轻柔抓取」后，点「全开」夹爪纹丝不动；`/api/gripper` 却返回 `{ok:true}`。

**根因（两层）**
1. **接触只靠 `tau` 判据**：`|tau| >= tau_grip(0.4)`。但 Dex1-1 的 tau 反馈极小，夹住物体时只有 ~0.0005 N·m，**差三个数量级，永不触发** → 一路挤到电机过载报 `MError=0x200`。
2. **报错后电机自己掉使能**（`mode=0`），此后 `mode=1` 位置指令被直接丢弃；而 `/api/gripper` 只校验 `open/running/present`，没看夹爪自己的 `err/foc`，所以照样返回成功 → 页面无提示，夹爪不动。

**修法（4 处，都在 `src/web_console.cpp` + `web/index.html`）**
- `gripStep()` 加「推不动」判据：`|cmd-target|<1mm` 且 `|cmd-q|>8mm` 且 `|dq|<2mm/s`，连续 6 周期 → 切 Hold。另加 `q <= minM+1.2mm` → 空夹合到底也切 Hold（否则 UI 永远显示"合拢中"）。
- 新增 `gripperRecover(timeoutMs)`：`clearFaults()` → 220ms → 8 路连发 `mode=1`（臂保持当前 qcmd，夹爪零力矩）直到夹爪回 FOC。`running` 只停 40ms，臂不会掉使能。
- `/api/gripper` 动作前先判 `err/foc`，异常自动调用 `gripperRecover(1200)`。
- `refreshFromBus()` 开头 `g.faulted=false`（原来是**粘性**，夹爪恢复后页面还显示故障）。前端 `paintGrip` 直接显示 `电机报错 0x..，已断使能`。

**真机回归（同一台臂）**
| 场景 | 结果 |
|---|---|
| err=0x200 foc=0 时点全开 | 自动清错，16.5→44.0mm，faulted=false |
| 空夹轻柔抓取 | 44.0→0.9mm，1.2mm 处切 hold，全程 err=0 |
| 抓取后全开 | 0.9→44.0mm 正常 |
| 中途全开 | 15.0→44.0mm 正常 |
| 连做三轮 | 无报错 |

**结论/经验**
- **该夹爪调 `tau_grip` 没用**，要调夹持力改 `kp`（默认 5）。已在交付说明写明。
- 电机 `MError != 0` 时 `mode` 必为 0，**光看 `fault` 字符串或 feedback 查不出来**，必须看 `/api/diag` 的 `err`。
- 打包后校验二进制含新字符串：Windows 无 `strings`，用 `grep -a -c "文本"` 直接搜二进制。

**交付**：重新打包 `D:\robotics\r1_7a_web_console-1.1.0.zip`（27 文件，11:29），文档同步（README / 操作指南 md / web/README 补 `/api/gripper` 条目 / guide.html / README-交付说明）。

### 交付文档改为"最终状态"视角（同日）
用户要求：交付物只讲最终状态，不体现开发/修复过程。
清理范围：`README.md`、`docs/…操作指南.md`、`web/README.md`、`README-交付说明.md`、`guide.html`。
删掉的内容：版本对比（"v1.1.0 新增/保留 v1.0.0"）、现场问题红框、根因推导（200µs vs 533µs）、"本版已修/旧版"、倒序实验铁证、复现命令。
保留/改写为：参数表、总线时序（100Hz+800µs 作为既定配置）、夹爪两个停止条件（力矩 / 推不动）、报错自动恢复、排障表。
最终交付：`D:\robotics\r1_7a_web_console-1.1.0.zip`（27 文件，0755 保留）、`r1_7a_web_console_guide.html`、`r1_7a_web_console_guide.md`。
验证：干净目录解压 → selftest 30/30；包内三份文档"已修/根因/现场反馈"计数为 0；HTML 标签平衡（div 16/16）。

### 指南改为纯最终状态 + 大幅精简（同日）
用户要求：顶部更新时间/版本/出处说明全部去掉，h1 后直接进引言，引言只留一句；第 4 节（编译）起每节精简，保留核心。

改动：
- 删 `<div class="docbar">`、`<p class="meta">`、`<p class="srcnote">` 及对应 CSS；引言删掉"夹爪是 ID 7 / 与灵巧手互斥"整段（信息在系统要求表与安全设计表里仍有）。
- 图 2（夹爪连杆三视图，base64）删除，只保留图 1 界面截图。
- 第 4~10 节重写：编译 51→27 行、启动 138→55 行、界面 100→~85 行、流程 60→35 行、接口 31→25 行、常见问题 29→21 行（17 条，合并同类）。
- MD 534→372 行；HTML 951→680 行。
- HTML 重建方式：`C:\Users\user\AppData\Local\Temp\rebuild_guide.py` 正则提取图 1 的 `<figure>`，用占位符注入新正文，避免手工复制 base64。

交付：`D:\robotics\r1_7a_web_console_guide.{html,md}`、`r1_7a_web_console-1.1.0.zip`（27 文件，0755）；Dex1-1 目录与包内 `docs/…操作指南.md` 三处 md5 一致。
验证：HTML 标签全平衡、无 v1.x/本版/根因残留；解压后 selftest 30/30。

### 使能失败（0/7）根因与修复（同日 14:10）
现象：USB 重新 attach、或伺服环停 >1s 后，点「使能」仍报 `0/7 关节进入 FOC`，但点「清故障」却能到 7/7。
根因：`enableBus()` 只发 `clearFaults()`（清错误位），清不掉电机因总线静默 1s 以上锁存的 **timeout 标志**；
`/api/reset` 里有 `resetMotors()`（发 status=7 复位包），所以那条路能成功。
修复（`src/web_console.cpp`）：
1. `unlockBus()` 改为 `clearFaults() + resetMotors() + wait`，签名带 `waitMs`；`enableBus` 第 2/3 轮分别等 120 / 400 ms。
2. `/api/reset` 探测成功（7/7）后自动把伺服环接回去（`qcmd=target=q`、`running=true`），避免清完故障后总线静默又锁存。
验证：重启服务 → 自动连接 7/7 + 夹爪 foc=1 + 故障「无」；Edge 页面点「连接真机」同样 7/7。
注意：**已改源码但尚未重新打包**，`D:/robotics/r1_7a_web_console-1.1.0.zip` 里仍是旧二进制。

### 最终交付（同日 14:30）
- 第六章图 1 换为真机截图（1526x1726 → JPEG q90 1300px，内联 base64，图注改为「已连接真机，七轴全部使能」）。
- 删除第 9 章 HTTP 接口、第 10 章常见问题（HTML 与 MD 同步）；两处交叉引用改写：6.4 改为「用页面按钮与滑块调整」、6.7 日志改为就地说明 SERIAL_OPEN_FAILED 与 timeout 锁存。
- 重新打包：`D://robotics//r1_7a_web_console-1.1.0.zip`（27 文件，含 14:13 新二进制，已校验含 `resetMotors` / `--bus-gap`），包内 docs md5 与 `r1_7a_web_console_guide.md` 一致。
- 复验：干净目录解压 unzip 保 755、selftest PASS=30 FAIL=0、Edge 打开指南确认新图正常渲染且止于第 8 章。

### 整组目标下发 UI（同日 15:00）
需求：原来七路同时下发只能敲 `POST /api/target {q_deg:[7]}`，要在页面上输入并一次下发。
实现（纯前端，`web/index.html`，后端接口未改）：
- 新增「整组目标（度）」卡：7 个 number 输入框（7 列，窄屏 4 列）+「取当前位置」「下发整组」+「本次最大位移 X°（Jn）」。
- 连接后自动用实测角填一次；用户动过输入框后不再自动覆盖（`grpTouched`）。
- 软限位预检与后端同规则（限位内再让 0.5°）：修正量 ≤2° 视为自重贴边直接发，>2° 写回输入框要求二次确认；>45° 弹 confirm。
- 与单关节滑块共用同一目标，谁后发谁生效。
验证：真机 J2 贴边修正 -1.1→0.5 下发成功，日志两行；其余关节零位移；selftest 新增第 8 节（整组下发 + 页面含 grp-send）→ 33/33。
文档：指南 6.4 新增小节，原 6.4~6.7 顺延为 6.5~6.8；7.3 改为 UI 流程；图 1 换成含整组卡的真机截图；包内 README/docs 同步。
交付：r1_7a_web_console-1.1.0.zip（27 文件，md5 与工作副本一致）、guide.html（图 1 内联）、guide.md。

### 高速大角度运动终点振荡的定位与修复（同日 15:20）
现象：加速度(速度)调高后，J1 大角度运动到目标后过行程再回调，目视来回 1~2 次。
实测（旧二进制，90 °/s，J1 +25°）：峰值 59.06，目标 48.66 → 过冲 10.40°，随后 -9.6° 回摆，
周期约 0.42 s，2 s 后仍在收。
根因：`servoLoop()` 的轨迹生成只把速度限到 `min(vmax, err/dt)`。err/dt 意味着减速要到离目标
只剩一个周期行程（90 °/s 时 0.9°）才启动，而 6 rad/s² 从 90 °/s 刹停需要 11.8°，
指令点自己冲过目标再往回摆 → 机械臂照指令走，形成振荡。过冲量 ≈ v²/(2a) − v·dt，随速度线性放大。
修复：新增 `advanceToward()`，速度上限加 `sqrt(2*a*|err|)`（刹车距离感知），并做"最后一格不越过目标"兜底；
sim 与真机两条分支共用。`/api/speed` 的 accel 加 clamp(0.5~40 rad/s²)。
复测（新二进制，同一台真机）：90 °/s +40° 过冲 0.01°；90 °/s −40° 无下冲；20 °/s +20° 过冲 0.29°（不可见）；
运动中半路改目标（+60 → +10）减速反向后精确停在目标，无超调。selftest 33/33。
顺带修正 `web/README.md` 两处表述：补刹车距离；"关页面不会让臂继续跑"是错的，已改为"关页面仍会走完行程"。
交付：重新打包 r1_7a_web_console-1.1.0.zip（27 文件，新二进制 md5 663946490f，15:15 构建），
guide.html/md 安全表补一句刹车距离，包内 docs md5 一致。


### 点动幅度不准与关节读数越限的修复（2026-12-22）
现象 1：单次点动 1.5°，实测只走 1.2~1.4°，且每次不同。
根因：电机侧 kp=100 的纯 P 环对重力下垂（J2 当前位形约 1.5°，等效 2.6 N·m）与齿轮静摩擦（约 0.6° 等效死区）都太小；停点落在静摩擦带内，位置随机。积分补偿可补下垂，但积分在静摩擦带内累积到突破静摩擦后滑跳，实测过冲 0.17~0.34°；静态重力前馈因模型对 J4 的力矩偏高（模型 3.07 N·m，实测保持力矩约 0.1~0.6 N·m）导致 J4 积分打满，已整体回退。
修复（`src/web_console.cpp`）：
1. 100 Hz 伺服环叠加软件力矩前馈 `tau_ff = 450*(qcmd+trim-q) - 6*dq`（等效刚度 100+450=550 N·m/rad，限幅 12 N·m，一阶平滑系数 0.5），重力下垂降到约 0.25°，静摩擦死区同比例缩小；电机 kp/kd 仍为 100/8，不引入阶梯指令的嗡声。
2. 静差积分 `trim` 只在斜坡走完（qcmd 到位且速度指令为 0）后积分，Ki=1.5 /s、变化率上限 2°/s、限幅 2.5°、死区 0.02°；使能/复位/急停/断开清零。
现象 2：关节读数超出官方限位（如 J2 显示 −1.1°，限位 0~180°）。
根因：静止贴硬限位时模型读数越界约 −1°~−2.6°，且旧 `applyLimits()` 把朝下限的点动目标夹到 `lo+0.5°`，反而把 J2 反向抬起。
修复：
3. 会话零位归正 `zeroOff`：连接时对静止越界 ≤3° 的贴限位关节按边界归零（本次连接 J2 偏移 +0.98°），对外读数/目标/限位判断全用逻辑角，下发前扣回偏移，连接瞬间不产生力矩阶跃（J2 力矩由 1.51 N·m 降到 −0.06 N·m）。
4. `displayQDeg()`：读数在限位外但在 3° 容差内按边界显示。
5. `applyLimits()` 与前端 `grp-send` 同规则：先夹硬限位；与当前实测相差超过 3° 才推回内缩 0.5° 的软限位，贴边保持与 ≤3° 微调保留原值。
验证（真机 /dev/ttyUSB0，默认 20 °/s）：J2 +1.5 → 1.499（误差 −0.001°）；六步往返 J2−/J2+/J4+/J4−/J6+/J6− 末态误差 +0.016/−0.013/−0.016/+0.015/−0.004/+0.015°，全程无过冲，到位 ≤1.8 s，非目标关节最大变化 0.084°。连接后 J2 显示 0.000°。J4 峰值力矩 5.72 N·m（加速瞬态）。
自检：tools/selftest.sh PASS=41 FAIL=0（含 7b 点动与限位边界）。
