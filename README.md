# 屏幕遮罩 (Armada Screen Mask)

给 ArmadaOS 屏幕四周加一层**全局**黑色遮罩，并把内边缘做成可控圆角，用来掩盖因装配
误差导致的不等宽黑边。

遮罩由独立守护进程绘制：游戏模式使用 gamescope 的最终合成层，桌面模式自动回退到原生
Wayland 叠加层。Steam、游戏与顶层窗口都有效；只做视觉遮挡，不拦截触摸、鼠标或手柄输入。

[下载 0.7.3 通用安装包](https://github.com/JoennaCN/armada-screen-mask/releases/download/v0.7.3/armada-screen-mask-0.7.3-universal.zip)

## 旋转校正

在 Decky 面板打开「显示对齐参考线」，拖动「旋转校正」滑条。面向屏幕时正值为顺时针，
负值为逆时针。如果上沿需要向右下倾斜，请用正值。范围 ±2°，按钮支持 ±0.01° 和
±0.001°。先调四边边距，再用斜边对齐机身；最后按需加圆角、关闭参考线。升级后在面板
点击一次「重启叠加层」让运行中的旧服务载入新版。旧设置的角度默认为 0°。

开启「逐边调节」可分别调整上、下、左、右四条边。首次开启继承整体角度，此后两种模式分别保存。每个角度都有独立归零按钮。逐边模式允许相邻边的夹角偏离 90°。

整体模式以边距以内的区域为基准，四个直角三角形分别占据四角，四条斜边围成内接矩形。
角度增大时，可视区域会略微缩小，游戏内容和触控坐标保持原位。对于极窄的剩余开口，
角度在矩形短边消失前自动限幅。角度不随分辨率缩放。

## 特性

- 四条边独立调节，四个角独立圆角（±1 微调 / ±5 快速调整）。
- 单边也会形成"圆头"，圆弧始终与相邻遮罩内边相切。
- **跨设备自适应**：首次调节时记录实际 Wayland 画布；之后横向/纵向按各自比例缩放，
  圆角按较小比例缩放，适配不同尺寸、分辨率、横竖屏和屏幕比例，同时保持圆弧为正圆。
- 0.4.x 固定像素配置就地升级时保持原样，并自动记录该设备的实际画布；升级后的配置再带到
  其他分辨率设备时会按比例缩放，不假定旧配置来自某个特定机型。
- 开机自启开关、失败自动拉起（`Restart=always`）。
- gamescope 游戏模式使用最终画面着色器并强制合成，覆盖 Steam UI 和所有游戏；桌面模式固定使用
  `zwlr_layer_shell_v1` 的最高 `overlay` 层。两种路径都不会抢走触摸、鼠标或手柄事件。
- **自动检测屏幕参数**：守护进程通过 `wl_output` 读取分辨率、刷新率、缩放与旋转，
  自动按当前屏幕出图，分辨率/缩放变化后自动重绘，无需改配置。面板里会显示检测结果。
- 纯 Python 标准库实现，空闲 CPU 0%，RSS 约 20 MB。

## 架构

```
Decky 插件 (QAM 面板)          systemd --user: armada-screen-mask.service
  ├─ 设置持久化  ──写──▶ settings.json ──读──▶ overlay/overlay.py
  ├─ 开机自启开关 ──▶ systemctl --user          （zwlr_layer_shell_v1 客户端）
  └─ 屏幕/状态显示  ◀── $XDG_RUNTIME_DIR/armada-screen-mask-status.json
```

- **面板**（`src/`）：四边宽度、四角圆角、微调按钮、重置、开机自启动、检测到的屏幕信息。
- **守护进程**（`overlay/overlay.py`）：优先检测 gamescope 的 ReShade 最终合成接口，动态生成
  自适应遮罩着色器；不在 gamescope 时直接用 `ctypes` 调 `libwayland-client` 实现
  `zwlr_layer_shell_v1`。Fedora 44 的 wayland 不再导出
  `wl_display_get_registry`/`wl_registry_bind` 包装函数，所有请求用
  `wl_proxy_marshal_flags` 手动编组。
- **systemd 用户单元**：不依赖固定用户名或 UID，`Restart=always`、250ms 快速恢复、
  无启动次数上限，也不需要向 `/etc` 写文件。未设置固定内存上限，避免 4K/8K 等大画布
  因像素缓冲区变大而被错误终止。

## 自动检测屏幕参数

守护进程连接 compositor 后订阅 `wl_output` 事件，得到：

| 参数 | 来源 | 用途 |
| --- | --- | --- |
| 分辨率 | `wl_output.mode`（current） | 与 layer surface 的 configure 尺寸交叉校验 |
| 刷新率 | `wl_output.mode` | 面板显示 |
| 缩放 | `wl_output.scale` | 面板显示；坐标单位说明 |
| 旋转 | `wl_output.geometry.transform` | 面板显示 |
| 物理尺寸 | `wl_output.geometry`（mm） | 面板显示 |
| compositor | socket 名（`gamescope-0` / `wayland-N`） | 会话切换后自动重连 |

检测结果写入 `$XDG_RUNTIME_DIR/armada-screen-mask-status.json`，面板"叠加层状态"里显示为
`屏幕: 1920×1080 @120Hz (transform 0, scale 1) · gamescope-0`。

遮罩始终按 compositor 给出的 **visual surface** 尺寸绘制，而不是直接使用可能仍为竖屏的
面板原生 mode。首次保存时后端把该 visual surface 记为校准基准；分辨率或比例变化后，
左右边按宽度比例换算、上下边按高度比例换算，四角按两轴中的较小比例换算，从而避免圆角
被拉成椭圆。Pocket Ace 的横屏 `1620×1080`、Pocket DMG 的 `1240×1080` 以及任意其他
尺寸都走同一套逻辑，不使用机型硬编码。

会话切换（游戏模式 ↔ 桌面模式）时旧连接断开，守护进程退出、systemd 重启它，新进程按
socket 修改时间挑当前活跃的 compositor 重连。

## 遮罩几何

遮罩是"内缩的四边 + 圆角矩形"的**外部区域**：

- 四条边独立：上、下、左、右，各 0–240（surface 像素）。
- 四个角各自独立：左上、左下、右上、右下各 0–240，互不影响。
- 圆弧与相邻两条遮罩内边相切，是正圆；半径大于边宽也不会被切平。
- 圆弧按相邻边距偏移（圆心在 `(边距 + 半径)` 处），所以只设单边也会形成圆头。
- 半径超过内侧矩形一半时自动收敛，避免退化。

## 控制项

- 边距和圆角都有滑块和 `−5 / −1 / +1 / +5` 按钮。
- **自适应屏幕尺寸**：默认开启。关闭时回到固定 surface 像素模式，适合只在单一输出上使用。
- **显示对齐参考线**可在遮罩关闭时单独使用。四条洋红线默认从可视边界向内留出屏幕短边的约 0.74%，给机身开孔留出余量。每条线都可单独微调，调到 0 可贴着对应边界校准。1080 短边下线宽为 1 像素、默认间距为 8 像素，其他画布按短边缩放。参考线设置只影响洋红线。
- **开机自启动**：开 = `systemctl --user enable --now`，关 = `disable --now`。
- **重启叠加层**：手动重启守护进程。
- **重置全部**：四条边距、四个圆角和旋转角度全部归零。

## 安装

需要已安装 Decky Loader 的 ArmadaOS。下载通用安装包，解压后进入含有 `plugin.json` 的 `armada-screen-mask` 文件夹，再在掌机上执行下列命令。

```sh
sudo mkdir -p /var/home/$USER/homebrew/plugins/armada-screen-mask
sudo cp -a ./* /var/home/$USER/homebrew/plugins/armada-screen-mask/
sudo chown -R root:root /var/home/$USER/homebrew/plugins/armada-screen-mask
sudo chmod -R a+rX /var/home/$USER/homebrew/plugins/armada-screen-mask
sudo systemctl restart plugin_loader.service
```

打开面板后把「开机自启动」打开即可安装并启动 systemd 单元；也可以手动：

```sh
systemctl --user enable --now armada-screen-mask.service
```

## 卸载

```sh
systemctl --user disable --now armada-screen-mask.service
rm -f ~/.config/systemd/user/armada-screen-mask.service
systemctl --user daemon-reload
sudo rm -rf /var/home/$USER/homebrew/plugins/armada-screen-mask
sudo systemctl restart plugin_loader.service
```

## 调参建议

1. 先把四条边距调到刚好盖住漏光/亮边（常见 2–12）。
2. 再调四角圆角，让屏幕四角与机身开孔的内圆角对齐。
3. 打开「显示对齐参考线」可以精确对齐边界。

## 已知限制

- 不覆盖开机动画、ABL/GRUB 等 Steam 之前的阶段。
- 坐标单位是 surface 像素；hidpi 缩放下 1 单位可能对应多个物理像素（面板会显示 scale）。
- gamescope 最终合成着色器会关闭直接扫描输出，因此相比完全不启用遮罩会增加少量合成开销；
  遮罩归零或关闭，且参考线也关闭时会自动恢复直接扫描输出。

## 开发

```sh
pnpm install
pnpm test          # 配置归一化单测 (node --test)
pnpm test:overlay  # 遮罩光栅化单测 (python3 -m unittest)
pnpm typecheck
pnpm build         # 输出 dist/index.js
```

## 目录

```
main.py                  Decky 后端（设置、自启动、状态）
src/                     面板与设置（TypeScript / React）
overlay/overlay.py       原生 Wayland 叠加层守护进程
overlay/armada-screen-mask.service
dist/index.js            构建产物（安装必需）
tests/                   TS + Python 单测
docs/                    旋转校正示意图
```

## License

MIT
