# 键位插件 —— 东方非想天则 / 东方绯想天

给 th123.exe / th105.exe 用的自定义键位工具。不用进游戏里那个日文设置界面，
打开窗口点一下、敲一下键就改好了，**立刻生效**。

## 怎么用

1. 先启动游戏（联机版 `th123.exe`）。
2. 双击 `启动键位插件.bat`。
   （这个 .bat 里的提示文字刻意用英文、并保存为 ASCII+CRLF，避免 Windows
   命令行用 GBK 解码 UTF-8 中文时出现乱码、把命令拆坏。插件窗口本身是中文的。）
3. 选 `1P` 或 `2P`，点列表中要改的那一行，再点「设置选中键位」，然后**直接敲你要的键**。
4. 游戏里立刻生效；点「写入机签(永久保存)」后，下次启动游戏也是这个键位。

「保持生效」默认开着：游戏每次读档把键位覆盖回去时，插件会自动写回。

> 注意：游戏重新启动后，战斗用的键位表会被重置为默认值。所以**每次重开游戏后，
> 需要在插件界面点一次「写入游戏(立即生效)」**，或者重开插件让它重新写入。

## 命令行

```bat
python keybind.py --dump              :: 查看当前键位（文件 + 游戏内存）
python keybind.py --bind 5=A          :: 把 1P 第 6 个键位改成 A
python keybind.py --watch             :: 后台保持生效（不开窗口）
```

### 每个键位的作用

游戏是 6 键格斗设计（8 方向 + 6 键），符卡相关用同时按键实现。
下表已写进图形界面的「说明」列，选中一行还会在窗口下方看到详细解释。
功能说明来源见文末。

| 槽号 | 作用 | 1P 默认键 | 2P 默认键 | 手柄对应 |
|------|------|-----------|-----------|----------|
| 0 | 备用槽 | 未绑定 | 未绑定 | — |
| 1 | ↑ 上：移动 / 跳跃（↓ 后 ↑ = 超级跳，上升时擦弹） | ↑ | ↑ | 方向 |
| 2 | ↓ 下：移动 / 蹲下 | ↓ | ↓ | 方向 |
| 3 | ← 左：移动 | ← | ← | 方向 |
| 4 | → 右：移动 | → | → | 方向 |
| 5 | **A 打撃**：近身攻击，配方向键出各种通常技 | Z | 小键盘 1 | A |
| 6 | **B 弱射撃**：轻弹幕，可连发、牵制 | X | 小键盘 2 | B |
| 7 | **C 強射撃**：重弹幕，威力大、效果因角色而异 | C | 小键盘 3 | C |
| 8 | **D 飛翔**：擦弹 / 冲刺，空中按方向自由飞行，消耗灵力 | A | 小键盘 4 | D |
| 9 | **A+B 切换符卡**：切换手牌里的符卡 | S | 小键盘 5 | A+B |
| 10 | **B+C 使用符卡**：发动系统 / 技能 / 符卡 | D | 小键盘 6 | B+C |
| 11 | 暂停 / 菜单 | Q | Q | — |
| 12 | 备用槽 | 未绑定 | 未绑定 | — |

键名可写 `Z` / `X` / `A` / `Up` / `Num1` / `0x2c`（DIK 扫描码）等。

## 改了哪些文件

- 键位保存在游戏目录 `th123\profile\` 里的机签文件中。**插件会自动读取
  `th123\config123.dat` 里设置的当前使用机签**（你的配置里 1P 是 `Ameame.pf`，
  2P 是 `profile2p.pf`），改键就是写到这些文件，游戏下次启动也能用。
  用 `--dump` 可以看到当前实际使用的文件名。
- 修改前会自动备份到 `KeyBind\backups\`，可随时手动还原。
- 插件自己的配置在 `KeyBind\keybind.json`。

## 原理（已实测核对）

游戏用 **DirectInput 扫描码 (DIK)** 存键位，13 个 dword 写在机签文件开头。
例如 `Profile1P.dat` 默认开头是：

```
FF  C8  D0  CB  CD  2C  2D  2E  1E  1F  20  10  00
未  上   下   左   右   Z   X   C   A   S   D   Q  未
```

进程里有**两份**键位表（该 exe 未启用 ASLR，地址固定）：

| 表 | 1P | 2P | 作用 |
|----|----|----|------|
| profile 表 | `0x885988` | `0x886174` | 键位设置界面显示 / 存档 |
| `CInputManagerEx` 运行时表 | `0x88568C` 等 | `0x886108` | **战斗输入真正轮询的地方** |

这是关键：**只改 profile 表，界面会变但游戏里不生效**。战斗时游戏读取的是
`CInputManagerEx` 对象（vtable `0x84744C`）里 `+4` 处的键位表。插件通过
`FUN_00409ca0`（`LEA EBX,[ECX+4]` 复制 13 个键位）定位到这些对象，改键时
**两份表同时写**，所以游戏内立即生效。每个玩家可能有多个输入对象（进入
不同场景会初始化不同的表），插件会遍历并全部写入。

## 注意

- 只支持当前这个版本（`th123.exe`，1.10 beta）。换版本后地址可能变，先用 `--dump` 核对。
- 如果你在游戏里手动切换了机签（换 profile），先用 `--dump` 确认插件显示的文件名和游戏一致。
- 如果游戏没运行，图形界面照样能改机签文件，下次启动游戏生效。

## 键位功能说明来源

游戏内 `config.dat` / 机签文件没有写每个槽位的文字说明，上面这张表是结合社区资料
与实际默认键位（1P 的 Z/X/C/A/S/D，2P 的小键盘 1~6）核对得出的：

- [Touhou Wiki — Touhou Hisoutensoku/Gameplay](https://touhou.fandom.com/wiki/Touhou_Hisoutensoku/Gameplay)：Z=A、X=B、C=C、A=D、S=A+B、D=B+C
- [Giant Bomb — Touhou 12.3 Hisoutensoku](https://giantbomb.com/wiki/Games/Touhou_12_3_Hisoutensoku)：punch(Z)、light bullet(X)、heavy bullet(C)、dash(A)、switch(S)/use(D) spellcard
- [百度百科 — 东方非想天则](https://baike.baidu.com/item/Touhou%20Hisoutensoku%20~%20Chasing%20the%20Mystery%20of%20the%20Super-Giant%20Doll/3497756)：輕弹幕(X)、重弹幕(C)、擦弹/冲刺(A)、符卡选择(S)、符卡发动(D)
- [poppypls — Touhou Hisoutensoku Controls](https://poppypls.wordpress.com/controls/)：melee(Z)、weak bullet(X)、strong bullet(C)、fly/dash/graze(A)、change cards(S)、use cards(D)
- [Touhou Hisoutensoku Wiki — Controls](https://hisouten.koumakan.jp/wiki/Controls)：A+B 切换符卡、B+C 使用符卡

> 其中「暂停 / 菜单」对应槽位 11（默认 Q），社区资料普遍把它列为额外功能键；
> 如果你的游戏里这一项含义不同，以游戏内键位设置界面显示为准。

---

**许可证**：本工具为个人使用而写，不涉及游戏本体修改，仅供本地键位配置。
