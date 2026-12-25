<img src="docs/banner.png" alt="Absolute Subs">

# Absolute Subs

Subtitles for the voice lines that **Genshin Impact** and **Honkai: Star Rail** don't subtitle: battle skills, chatter while
you explore, team lines. If you play with Japanese voices and always wondered what they say, this is for you.

English · [Русский](README.ru.md) · [简体中文](README.zh.md) · [日本語](README.ja.md) · [한국어](README.ko.md)

<img src="docs/settings.png" width="460" alt="The settings window with a sample subtitle">

- The words are the game's own translation, in the language your game is set to: all 15 languages of Genshin, all 13 of
  Star Rail.
- Some lines are written nowhere in the games: what bosses and enemies say, what characters say while they stand idle, the
  shorter lines in Star Rail's battles at double speed. Those were written down from the recordings and translated with the
  help of AI. Something reads wrong? Tell us in an [issue](https://github.com/zArrle/absolute-subs/issues).
- They appear about a third of a second after the character starts talking, and go when they stop.
- They look like the game's own subtitles, in each game the way that game does it, and make way when the game shows some itself.
- Works with all four voice languages: Japanese, English, Chinese, Korean. (Nobody has tried Chinese and Korean in Star Rail yet:
  tell us how it goes.)

## Install

1. Download **Absolute-Subs-Setup.exe** from the [latest release](https://github.com/zArrle/absolute-subs/releases/latest) and
   run it. No administrator rights, nothing else to install: everything it needs is in this one file.
2. Windows may say that it protected your PC, because the program isn't signed (a certificate costs money every year).
   Click **More info**, then **Run anyway**. Rather check first? See [Is it safe?](#is-it-safe) (If *Smart App Control* is
   on in your Windows 11, it blocks every unsigned program and offers no *Run anyway*: this one won't start then.)
3. Start either game. After a few seconds you'll see *Voice line subtitles are on*. That's all.

**It starts with Windows.** The installed program starts together with Windows and waits for the game beside the clock, so
that you needn't think of it. There it takes about 50 MB of memory and looks every two seconds whether the game is running.
Rather not? Untick *Start with Windows* in the installer, or turn it off later in the settings: click the icon beside the
clock.

To remove it, use *Installed apps* in Windows, like any other program.

**Rather not install anything?** Take **Absolute-Subs-Portable.zip** instead. **Unpack it first** (right-click, *Extract All*),
then start *Absolute Subs.exe* in the folder: from inside the archive it can't work. It keeps its settings in that folder and
writes nothing anywhere else: delete the folder, and nothing of it is left. The only difference: it
never starts by itself, so open it before you play.

You need Windows 10 or 11 (64-bit).

## Does it touch the game?

No. It doesn't change the game's files, read its memory, or put anything into it. It does three things:

- listens to the game's sound, the same way a recording program does: only the game's, not your calls or music. (Where
  Windows can't separate one program from the rest, it listens to everything the PC plays, and the log says so.) The sound
  isn't stored or sent;
- reads the voice files and the font in the game's folder, and in the game's settings (they are in the Windows registry) which
  languages are chosen, to know what to listen for;
- looks at the places on the screen where the game writes its own subtitles and opens its menus, to keep out of their way.
  Nothing of that is stored either.

The subtitles are drawn in a see-through window of its own on top of the game. Still, HoYoverse doesn't approve
third-party programs in general, so using any of them is your own decision.

## Is it safe?

You don't have to take our word for it:

- **All of the source is here**, and the installer is built from it by GitHub, not on somebody's computer. Every build can
  be seen under [Actions](https://github.com/zArrle/absolute-subs/actions), with everything it did.
- **GitHub signs where the file comes from.** With the [GitHub CLI](https://cli.github.com) you can check that yours was
  built here and hasn't been changed since: `gh attestation verify Absolute-Subs-Setup.exe -R zArrle/absolute-subs`
- **It needs no administrator rights** and keeps its files in two folders of your own: `%LOCALAPPDATA%\Programs\Absolute Subs` and
  `%LOCALAPPDATA%\Absolute Subs`. Removing it removes both.
- **Nothing you do is sent anywhere.** It goes online for one thing: to download new texts from this page after a game update
  (from its public copy at jsDelivr where GitHub can't be reached), and to see whether there is a newer version. They are
  plain lists of words: nothing in them can run. Rather not? Create the file
  `%LOCALAPPDATA%\Absolute Subs\config.json` (without the installer: `Settings\config.json` in its folder) with
  `{"update_texts": false}` in it. If the file is there already, put `"update_texts": false,` right behind its first `{`.

An antivirus may still complain now and then: programs written in Python are packed with the same tool that some bad ones
use. If yours does, please open an [issue](https://github.com/zArrle/absolute-subs/issues) and say which one it is.

## After a game update

Nothing to do. New voices are read from your game folder, and their texts are fetched from here, usually on the day of the
update. What new enemies say comes some days later: somebody has to write it down first.

When there is a newer version of the program itself, the settings window says so: run the new installer over the old one,
your settings stay.

## If something is wrong

- **"Failed to load Python DLL".** The program was started from inside the archive. Unpack it first.
- **No subtitles.** Try the game in a window: if they are there, something covers them in full screen. If not, right-click the
  icon beside the clock, choose *Open the log*, and open an [issue](https://github.com/zArrle/absolute-subs/issues) with it. The
  log holds the lines that were heard and paths on your disk (they may contain your Windows user name). Each game has a log of its
  own, and this opens the one written last: if both games were open, check that it is the right one (the game is named at the top).
- **Checking everything at once.** Press Win+R, paste `"%LOCALAPPDATA%\Programs\Absolute Subs\Absolute Subs.exe" --check` and press
  Enter. A sample subtitle appears, and ten seconds later `check.txt` in `%LOCALAPPDATA%\Absolute Subs` tells what works.
  (Without the installer: `"Absolute Subs.exe" --check` in its folder, and `check.txt` is in *Settings* there.)
- **A new character has no subtitles yet.** Their texts arrive within a day of the update.
- **They are in the way right now.** *Ctrl+Alt+S* hides them and brings them back while you play.
- **They aren't in my recording.** Turn on *Show in recordings and streams*.
- **More settings.** `%LOCALAPPDATA%\Absolute Subs\config.json` (without the installer: `Settings\config.json` in its folder); what
  can be written there is explained in [config.py](absolutesubs/config.py).

## How it finds the lines

The game plays the very same file each time a character says a line. So nothing has to be recognised or translated while you play:
several times a second the program compares the last moments of the sound with the beginnings of about six thousand lines,
and more often with those of your party. Once it knows the line, it follows the file to its end, and notices in about half a
second if the line was cut off. No AI model runs on your computer. All this takes part of one processor core and about
100 MB of memory for each game that is running, and only while it is.

## Building it yourself

On Windows with Python 3.12 or newer, MinGW-w64 and Git Bash:

```
pip install -r installer/requirements.txt
sh build_native.sh
python "Absolute Subs.pyw"
python -m unittest discover -s tests
```

The installer is built by GitHub from exactly this source: see [windows.yml](.github/workflows/windows.yml).

## Fine print

This is a fan project, not affiliated with HoYoverse. Genshin Impact, Honkai: Star Rail and the texts of their voice lines belong to
COGNOSPHERE PTE. LTD. / HoYoverse; the texts are in `data/` only so that players can read what they hear.
If you represent HoYoverse and want something here changed, please open an issue.

The code is under the [MIT licence](LICENSE) and was written with the help of an AI, Claude. The licence doesn't cover the
texts in `data/`, nor the drawings, which are zArrle's own. What the program is made with: [THIRD_PARTY.md](THIRD_PARTY.md).
