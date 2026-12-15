# Test media fixture

`crows.mp4` contains the first 2.5 seconds of the wildlife recording [Bois de Vincennes, Carrion crows vocalizing](https://commons.wikimedia.org/wiki/File:Bois_de_Vincennes,_Carrion_crows_vocalizing.webm) by Elfix, recorded on 3 February 2024. The author released the video with sound under [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/). The tests use the recorded calls for the soundtrack.

The [original WebM](https://upload.wikimedia.org/wikipedia/commons/c/cc/Bois_de_Vincennes%2C_Carrion_crows_vocalizing.webm) has SHA-256 `d317482fd387a3203cd096f7b5ff9d6565d1beadb91d16949848ee8452fdd6a8`. The excerpt was scaled and transcoded with FFmpeg 6.0 using the command below.

```sh
ffmpeg -i original.webm -t 2.5 -vf scale=356:384,setsar=1 -pix_fmt yuv420p -c:v libx264 -crf 21 -c:a aac -b:a 96k -movflags +faststart crows.mp4
```
