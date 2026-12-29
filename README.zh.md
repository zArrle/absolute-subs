<img src="docs/banner.png" alt="Absolute Subs">

# Absolute Subs

[English](README.md) · [Русский](README.ru.md) · 简体中文 · [日本語](README.ja.md) · [한국어](README.ko.md)

给**原神**和**崩坏：星穹铁道**里没有字幕的语音加上字幕：战斗中放技能时的台词、大世界跑图时的闲聊、编队时的语音。总想知道角色到底在说什么？那它就是给你做的。

**支持游戏的所有语言和全部四种配音**：日语、英语、中文、韩语。
**体积很小**：下载 35 MB，占用硬盘 80 MB，每个游戏另需最多 80 MB，不需要再装别的。

**听障玩家也能用**：战斗中和大世界里角色说了什么，都能看到文字。程序是靠听游戏本身的声音来工作的，所以请不要把游戏里的语音音量调到 0。

<p>
<img src="docs/genshin.jpg" width="49%" alt="Genshin Impact, with a subtitle: Anastasya: Bring me the blizzard.">
<img src="docs/starrail.jpg" width="49%" alt="Honkai: Star Rail, with a subtitle: Silver Wolf LV.999: No more messing around. This next round: real gaming!">
</p>

<img src="docs/settings.zh.png" width="460" alt="设置窗口，上方是一条示例字幕">

- 字幕用的是游戏自己的官方文本，语言跟随游戏设置：原神的 15 种语言、星铁的 13 种语言全都有。
- 有些台词在游戏里根本找不到文字：Boss 和敌人说的话、角色待机时说的话、星铁二倍速战斗里的短版台词。这些是对着录音听写下来、再借助 AI 翻译的。哪里读着不对？开个 [issue](https://github.com/zArrle/absolute-subs/issues) 告诉我们。
- 角色开口后大约 0.3 秒，字幕就会出现，说完就消失。
- 样子和游戏自己的字幕一样，两个游戏各有各的样式；游戏自己显示字幕时，它会自动让开。
- 日语、英语、中文、韩语四种配音都支持。（星穹铁道的中文和韩语配音还没有人试过，欢迎告诉我们效果如何。）

## 安装

1. 从[最新版本](https://github.com/zArrle/absolute-subs/releases/latest)页面下载 **Absolute-Subs-Setup.exe** 并运行。不用管理员权限，也不用再装别的：需要的东西都在这一个文件里。
2. Windows 可能会提示“Windows 已保护你的电脑”，因为这个程序没有签名（证书每年都要花钱）。点**更多信息**，再点**仍要运行**。想先确认一下？看[安全吗？](#安全吗)（如果你的 Windows 11 开着“智能应用控制”，它会拦下所有没有签名的程序，也不给“仍要运行”的选项，那这个程序就启动不了。）
3. 启动任意一个游戏，几秒后画面上会提示字幕已开启，这样就好了。

**开机自动启动**。装好以后，程序会随 Windows 一起启动，待在右下角的时钟旁边等你开游戏，平时不用管它。等着的时候占用大约 20 MB 内存，每两秒看一眼游戏有没有在运行。不想这样？安装时取消勾选“Start with Windows”，或者以后在设置里关掉“随 Windows 启动”：点时钟旁边的图标就能打开设置。

**什么都不想安装**？那就改用免安装版 **Absolute-Subs-Portable.zip**。**先解压**（右键点它，选“全部解压缩”），再运行文件夹里的“Absolute Subs.exe”：直接在压缩包里打开是用不了的。设置也保存在这个文件夹里，不会往别的地方写任何东西，文件夹一删就什么都不剩。唯一的区别：它不会自己启动，玩之前要先打开它。

需要 Windows 10 或 11（64 位）。

## 玩的时候

- **F8**：隐藏字幕，再按一次就回来。在星穹铁道里没反应？游戏可能是以管理员身份运行的，这时 Windows 不会把按键告诉普通程序。请退出 Absolute Subs，在开始菜单里右键点它，选“以管理员身份运行”。只有这个按键需要这样做，字幕不受影响。
- **设置**：点时钟旁边的图标（没看到？它在小箭头 **^** 里）。可以选字幕语言、字幕大小、要不要显示说话人的名字和普通敌人的台词、字幕深色背景，以及是否随 Windows 启动。点右上角的地球图标，可以更换这个窗口本身的语言。
- **彻底关掉**：右键点同一个图标，选“退出”。想再打开，从开始菜单启动“Absolute Subs”。

## 卸载

1. 打开 Windows 的“设置” → “应用” → “安装的应用”（Windows 10 是“应用和功能”）。
2. 找到“Absolute Subs”，选“卸载”（Windows 11 里在三个点的菜单中）。

程序会自己关闭，设置和日志也会一起删掉。游戏不需要修复：它什么都没有改过。

免安装版：右键点时钟旁边的图标，选“退出”，然后删掉文件夹。

## 会对游戏动手脚吗？

不会。它不改游戏文件，不读游戏内存，也不往游戏里注入任何东西。它只做三件事：

- 听游戏的声音，就像录屏软件录声音那样：只听游戏的，不听你的通话和音乐。（如果 Windows 没法把单个程序的声音分出来，它就会听电脑播放的所有声音，并在日志里写明。）声音不会保存，也不会发送；
- 读取游戏文件夹里的语音文件和字体，并在游戏设置（存在 Windows 注册表里）中查看选了哪些语言，好知道该听什么；
- 看屏幕上游戏显示字幕、打开菜单的那几个位置，免得挡住它们。这些同样不会保存。

字幕显示在它自己的透明窗口里，盖在游戏画面上面。

> [!WARNING]
> **使用 Mod 和其他第三方工具请谨慎。** Absolute Subs 不是 Mod，也不需要任何 Mod。但米哈游（HoYoverse）总体上不允许使用第三方程序，并且可能因此封禁账号。和游戏一起运行的任何程序，包括这一个，风险都由你自己承担。

## 安全吗？

不用光听我们说，你可以自己查：

- **将近 70 款杀毒软件都没有查出问题**。1.2.0 版的 VirusTotal 报告：[安装程序 0/69](https://www.virustotal.com/gui/file/1cb54960079f82636d412a902669619ab963287ab65720eb4c439035eb752d83)、[免安装版 0/66](https://www.virustotal.com/gui/file/b4838b3a680816ced64b453f9704d38a9badbb51454904175116c48e2a5f78af)。报告顶部那串长字符是文件的指纹（SHA-256），[发布页](https://github.com/zArrle/absolute-subs/releases/tag/v1.2.0)上文件旁边显示的也是同一串，说明查的就是你下载的那个文件。
- **源代码全都在这里**，安装程序是 GitHub 用这些代码构建的，不是在谁的电脑上做出来的。每次构建都能在 [Actions](https://github.com/zArrle/absolute-subs/actions) 里看到，每一步做了什么都有记录。
- **文件从哪来，有 GitHub 签名为证**。用 [GitHub CLI](https://cli.github.com) 可以验证你的文件是在这里构建的，而且之后没有被改动过：`gh attestation verify Absolute-Subs-Setup.exe -R zArrle/absolute-subs`
- **不需要管理员权限**，只待在你自己的两个文件夹里：`%LOCALAPPDATA%\Programs\Absolute Subs` 和 `%LOCALAPPDATA%\Absolute Subs`。卸载时两个都会删掉。
- **不会往外发送任何关于你的信息**。它联网只为更新：游戏更新后从这里下载新的文本，顺便看看程序有没有新版本。连不上 GitHub 时，文本会改从 jsDelivr 上的公开副本下载；程序本身还是要从 GitHub 下载。这些文本只是文字列表，里面没有任何能运行的东西。不想让它联网？新建文件 `%LOCALAPPDATA%\Absolute Subs\config.json`（免安装版是程序文件夹里的 `Settings\config.json`），里面写上 `{"update_texts": false}`。如果已经有这个文件，就在第一个 `{` 后面加上 `"update_texts": false,`。

杀毒软件偶尔还是可能报毒：打包 Python 程序的工具，有些恶意软件也在用。如果你遇到了，请开个 [issue](https://github.com/zArrle/absolute-subs/issues)，说一下是哪款杀毒软件。

## 游戏更新以后

什么都不用做。新语音直接从你的游戏文件夹读取，对应的文本从这里下载，一般更新当天就有。新敌人的台词会晚几天，因为得先有人听写下来。

程序本身出了新版本时，设置窗口里会有提示。运行新的安装程序，直接覆盖旧版就行，设置会保留。

## 遇到问题

- **提示“Failed to load Python DLL”**：程序是在压缩包里直接打开的。先解压。
- **没有字幕**：先把游戏切到窗口模式试试。如果这时有字幕，说明全屏时有东西把它盖住了。如果还是没有，右键点时钟旁边的图标，选“打开日志”，然后开个 [issue](https://github.com/zArrle/absolute-subs/issues) 把日志附上。日志里有听到过的台词和你硬盘上的路径（路径里可能带有你的 Windows 用户名）。每个游戏都有自己的日志，打开的是最后写入的那一份：如果两个游戏都开过，请确认没有拿错（开头写着是哪个游戏）。
- **想全部检查一遍**：按 Win+R，粘贴 `"%LOCALAPPDATA%\Programs\Absolute Subs\Absolute Subs.exe" --check`，按回车。屏幕上会出现一条示例字幕，十秒后 `%LOCALAPPDATA%\Absolute Subs` 里的 `check.txt` 会告诉你哪些功能正常。（免安装版：在它的文件夹里运行 `"Absolute Subs.exe" --check`，`check.txt` 会出现在那里的 Settings 文件夹里。）
- **新角色还没有字幕**：更新后一天之内，文本就会到位。
- **录屏里没有字幕**：打开“在录屏和直播中显示”。
- **更多设置**：都在 `%LOCALAPPDATA%\Absolute Subs\config.json`（免安装版是程序文件夹里的 `Settings\config.json`）里，能写什么见 [config.py](absolutesubs/config.py) 里的说明。

## 它怎么认出台词

角色每次说同一句台词，游戏播放的都是同一个文件。所以你玩的时候，不需要语音识别，也不需要翻译：程序每秒好几次把刚听到的声音和大约六千句台词的开头作对比，你队伍里角色的台词对比得更勤。认出是哪一句后，就跟着那个文件一直到结尾；台词要是中途被打断，大约半秒就能发现。你的电脑上不会运行任何 AI 模型。每个正在运行的游戏占用一个处理器核心的大约 10～15%（电脑较慢时会多一些）和大约 125 MB 内存，而且只在游戏运行时才会占用。任务管理器里显示的是其中的 50 MB 左右，其余是台词开头的文件和 Windows 自带的部分。这个文件只在游戏更新后生成一次，每个游戏 50～80 MB。

## 自己构建

在 Windows 上，需要 Python 3.12 或更高版本、MinGW-w64 和 Git Bash：

```
pip install -r installer/requirements.txt
sh build_native.sh
python "Absolute Subs.pyw"
python -m unittest discover -s tests
```

安装程序就是 GitHub 用这份源代码构建的：见 [windows.yml](.github/workflows/windows.yml)。

## 声明

这是玩家自制的项目，与米哈游（HoYoverse）无关。《原神》《崩坏：星穹铁道》及其语音文本归 COGNOSPHERE PTE. LTD. / HoYoverse 所有；`data/` 里放这些文本，只是为了让玩家能读到自己听到的话。如果你代表米哈游（HoYoverse），希望这里有所改动，请开 issue。

代码采用 [MIT 许可证](LICENSE)，但 `data/` 里的文本和 zArrle 自己画的插图不在许可范围内。代码由 AI（Claude Opus 5.6）在 zArrle 的指导下编写。用到了哪些东西，见 [THIRD_PARTY.md](THIRD_PARTY.md)。

本页是在 AI 的帮助下翻译的。哪里读着别扭，欢迎开 issue 告诉我们。
