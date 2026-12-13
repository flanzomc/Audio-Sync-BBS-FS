## Audio Sync 0.4.0-alpha.1

A new voice engine, built for animators who get different characters in every video.

- **Much more accurate:** modern speech detection and voice models. On a real one-minute, 3-character recording checked against hand-made colors, about 98.5% of speaking time got the right color.
- **You say how many characters there are:** click **A** and type the number, or 0 to estimate it.
- **No more teaching:** the T button and `speakers.json` profiles are removed. Characters change every video, so nothing needs training.
- **Lighter install:** no PyTorch. The setup is a few small packages and two voice models (about 120 MB to download, 340 MB on disk), with no account or login.
- **Longer audio:** up to 90 minutes in one run (was 20).
- **Review list:** after a run, the least sure sections are listed so you can check them first.
- **Pauses stay visible:** sections are no longer painted across silence.
- **Simpler fixes:** **P** recolors a character in the current file, **R** gives a selected section to another character, **U** undoes.
- BBS FS 2.7 support is kept.

**Upgrading:** run the setup script again after installing this version.

**Known limits:** same voice for several characters, overlapping speech, and speaker switches without a pause (timing can be off by 0.2-0.5 s). Tested on a single recording, so expect some rough edges in this alpha. CPU only.
