# Soundboard

A list of sounds, each with a global hotkey. There's no play limit.

## Run (Windows)
1. Install Python 3 from python.org, and tick **"Add python.exe to PATH"** during setup.
2. Double-click **`run.bat`**. The first time, it installs the packages the app needs, then opens the app.

If you want a standalone `.exe` instead, double-click `build_exe.bat`. The exe ends up at `dist\Soundboard.exe`.

## Use
- Click **Add files** or **Add folder** to add sounds. Supported formats are wav, mp3, ogg and flac. To play m4a or aac files, install ffmpeg as well.
- Select a sound, click **Set hotkey**, then press a key combination such as `ctrl+1` or `f9`.
- Hotkeys work even when the window isn't focused. You can also double-click a sound to play it.
- **Stop-all hotkey** stops whatever is playing.
- Your settings are saved to `soundboard_config.json`, next to the app.

## Playing sounds into Discord or games (optional)
Install [VB-Audio Virtual Cable](https://vb-audio.com/Cable/). Then:
- Set **Play to** to `CABLE Input`, and set **Also play to** to your speakers so you hear the sounds too.
- In Discord or the game, set your input device to `CABLE Output`.
