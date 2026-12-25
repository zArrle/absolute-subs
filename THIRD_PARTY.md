# What Absolute Subs is made with

| Part | What it does here | Licence |
|---|---|---|
| [stb_vorbis](https://github.com/nothings/stb) by Sean Barrett | decodes the voice files (`csrc/stb_vorbis.c`) | public domain |
| [vgmstream](https://github.com/vgmstream/vgmstream) | the codebooks of Wwise Vorbis (`csrc/codebooks.h`), and the knowledge of its formats (also of the "Platinum" ADPCM that `csrc/wem.c` decodes) | ISC, below |
| [ww2ogg](https://github.com/hcs64/ww2ogg) by Adam Gashlin | the way Wwise shortens Vorbis files (`csrc/wem.c` follows it) | BSD, below |
| [Python](https://www.python.org) and [Tcl/Tk](https://www.tcl.tk) | run the program and its windows | PSF, Tcl/Tk licence |
| [NumPy](https://numpy.org) | sound and pictures as numbers | BSD |
| [Pillow](https://python-pillow.org) | letters and pictures | MIT-CMU |
| [PyAudioWPatch](https://github.com/s0d3s/PyAudioWPatch) | sound on Windows versions that can't give that of a single program | Apache-2.0; PyAudio and PortAudio in it: MIT, below |
| [PyInstaller](https://pyinstaller.org), [Inno Setup](https://jrsoftware.org/isinfo.php) | make the program and its installer | GPL with an exception for the programs made; Inno Setup licence |

The texts of the voice lines and the names of their files belong to HoYoverse (COGNOSPHERE PTE. LTD.) and are read
from [AnimeGameData](https://github.com/DimbreathBot/AnimeGameData) (Genshin Impact) and
[TurnBasedGameData](https://github.com/DimbreathBot/TurnBasedGameData) (Honkai: Star Rail). Neither sound nor fonts nor pictures of the game
come with the program: it reads them from the player's own game folder.

The full licences of Python, NumPy and Pillow, and of what those bring along (OpenSSL, OpenBLAS, FreeType and others), come with
the program: in its folder `_internal`, under `licenses` and in the folders that end in `.dist-info`. PyAudioWPatch brings only a
notice; the Apache License 2.0 is there in full among NumPy's licences (`numpy/_core/src/highway/LICENSE`).

## vgmstream

```
Copyright (c) 2008-2025 Adam Gashlin, Fastelbja, Ronny Elfert, bnnm,
                        Christopher Snowhill, NicknineTheEagle, bxaimc,
                        Thealexbarney, CyberBotX, EdnessP, et al

Portions Copyright (c) 2004-2008, Marko Kreen
Portions Copyright 2001-2007  jagarl / Kazunori Ueno <jagarl@creator.club.ne.jp>
Portions Copyright (c) 1998, Justin Frankel/Nullsoft Inc.
Portions Copyright (C) 2006 Nullsoft, Inc.
Portions Copyright (c) 2005-2007 Paul Hsieh
Portions Copyright (C) 2000-2004 Leshade Entis, Entis-soft.
Portions Public Domain originating with Sun Microsystems

Permission to use, copy, modify, and distribute this software for any
purpose with or without fee is hereby granted, provided that the above
copyright notice and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES
WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR
ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN
ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF
OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.
```

## ww2ogg

```
Copyright (c) 2002, Xiph.org Foundation
Copyright (c) 2009-2016, Adam Gashlin

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions
are met:

- Redistributions of source code must retain the above copyright
notice, this list of conditions and the following disclaimer.

- Redistributions in binary form must reproduce the above copyright
notice, this list of conditions and the following disclaimer in the
documentation and/or other materials provided with the distribution.

- Neither the name of the Xiph.org Foundation nor the names of its
contributors may be used to endorse or promote products derived from
this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS
``AS IS'' AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT
LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR
A PARTICULAR PURPOSE ARE DISCLAIMED.  IN NO EVENT SHALL THE FOUNDATION
OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL,
SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT
LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE,
DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY
THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
(INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

## PyAudio and PortAudio (in PyAudioWPatch)

```
PyAudio: Copyright (c) 2006 Hubert Pham
PortAudio Portable Real-Time Audio Library: Copyright (c) 1999-2006 Ross Bencina and Phil Burk

Permission is hereby granted, free of charge, to any person obtaining
a copy of this software and associated documentation files
(the "Software"), to deal in the Software without restriction,
including without limitation the rights to use, copy, modify, merge,
publish, distribute, sublicense, and/or sell copies of the Software,
and to permit persons to whom the Software is furnished to do so,
subject to the following conditions:

The above copyright notice and this permission notice shall be
included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT.
IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR
ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF
CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION
WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
```
